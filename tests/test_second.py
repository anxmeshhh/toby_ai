"""The second brain: a model on this PC, against a fake Ollama on this PC."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace as NS

import pytest
from test_brain import FakeGroq, answer, limited, tool_call
from test_overlay import crowded, drawn, hud_ov, ov  # noqa: F401
from test_voices_page import click, page  # noqa: F401

from toby import brain, config, second

REAL = second._ollama  # conftest takes it away from every test
GB = 10 ** 9
MODEL = {"name": "qwen3.5:4b", "size": 3 * GB, "here": True, "fits": True}


@pytest.fixture
def ollama(monkeypatch):
    """A fake Ollama. .models: what is here; .says: its answers to /api/chat, each a list of lines; .asked: what it got."""
    fake = NS(models=[{"name": "qwen3.5:4b", "size": 3 * GB}], says=[], asked=[])

    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "null")
            if self.path != "/api/tags":
                fake.asked.append((self.command, self.path, body))
            lines = [{"models": fake.models}] if self.path == "/api/tags" else fake.says.pop(0)
            self.send_response(lines[0].get("status", 200))
            self.end_headers()
            for line in lines:
                self.wfile.write(json.dumps(line).encode() + b"\n")

        do_GET = do_POST = do_DELETE = answer

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    monkeypatch.setattr(second, "_ollama", REAL)
    monkeypatch.setattr(second, "PORT", server.server_port)
    monkeypatch.setattr(second, "FRESH", 0)
    yield fake
    server.shutdown()
    server.server_close()


def says(text="", *calls, why="stop"):
    """Ollama's lines for one answer: the words in pieces, the skill calls, and the end with what it read and wrote."""
    return [*({"message": {"content": w}} for w in text.split(" ") if w),
            {"message": {"content": "", "tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in calls]}},
            {"message": {"content": ""}, "done": True, "done_reason": why, "prompt_eval_count": 90, "eval_count": 10}]


@pytest.fixture
def make(cfg, events):
    def _make(*script, mode="auto"):
        cfg["brain"], ran = mode, []
        events.notice = lambda text: events.log.append(("notice", text))
        b = brain.Brain(cfg, lambda name, args: ran.append((name, args)) or f"{name} ok", events)
        b.client, b.ran = FakeGroq(*script), ran
        return b

    return _make


def test_unlimited_does_the_job_on_this_pc(make, ollama):
    ollama.says = [says("", ("open_app", {"name": "Spotify"})), says("Opened")]
    b = make(mode="unlimited")
    assert b.ask("open spotify") == "Opened" and b.ran == [("open_app", {"name": "Spotify"})]
    assert b.client.requests == [] and b.last_model == "qwen3.5:4b"
    first, then = (body for _, _, body in ollama.asked)
    assert first["options"]["num_ctx"] == second.CONTEXT and first["think"] is False and "extra_body" not in first
    assert {"open_app", "more_skills"} <= {t["function"]["name"] for t in first["tools"]}
    called, result = then["messages"][-2:]
    assert called["tool_calls"] == [{"function": {"name": "open_app", "arguments": {"name": "Spotify"}}}]
    assert result["role"] == "tool" and result["tool_name"] == "open_app" and "open_app ok" in result["content"]
    assert config.usage_today()["tokens"] == 0  # it's free: only Groq's count for today


def test_smart_never_uses_this_pc(make, ollama):
    b = make(answer("hi"), mode="smart")
    assert b.ask("x") == "hi"
    config.add_usage(b.cfg["daily_token_budget"])
    with pytest.raises(brain.BrainError, match="budget"):
        b.ask("x")
    assert ollama.asked == []


def test_auto_uses_this_pc_only_while_groqs_limit_is_reached(make, ollama, monkeypatch):
    ollama.says = [says("here"), says("again")]
    b = make(answer("groq"), *[limited("600")] * 3, answer("back"))
    assert b.ask("a") == "groq" and ollama.asked == []
    assert b.ask("b") == "here" and len(b.client.requests) == 4  # all three Groq models are used up
    assert b.ask("c") == "again" and len(b.client.requests) == 4  # Groq isn't asked again and again
    later = brain.time.time() + 700
    monkeypatch.setattr(brain.time, "time", lambda: later)
    assert b.ask("d") == "back"


def test_auto_goes_on_when_todays_budget_is_used(make, ollama):
    ollama.says = [says("here")]
    b = make()
    config.add_usage(b.cfg["daily_token_budget"])
    assert b.ask("a") == "here"


@pytest.mark.parametrize("models", [None, [], [{"name": "qwen3.5:cloud", "size": 1}], [{"name": "qwen3.5:4b", "size": 1, "remote_host": "https://ollama.com"}]])
def test_auto_without_a_model_here_is_as_before(make, ollama, monkeypatch, models):
    if models is None:
        monkeypatch.setattr(second, "PORT", 9)  # nothing answers there
    ollama.models = models
    b = make(*[limited("600")] * 3)
    with pytest.raises(brain.BrainError, match="rate limit"):
        b.ask("x")
    assert ollama.asked == []  # a cloud model isn't on this PC


def test_no_groq_key_is_no_problem_with_a_brain_here(make, ollama):
    ollama.says = [says("one"), says("two")]
    b = make()
    b.client = None
    assert b.ask("x") == "one" and b.aside("s", {}, 10).message.content == "two"


@pytest.mark.parametrize("said, words", [
    ([{"status": 400, "error": "registry/x does not support tools"}], "can't use my skills"),
    ([{"status": 404, "error": "model 'x' not found"}], "isn't on this PC any more"),
    ([{"message": {"content": "Half"}}, {"error": "GGML_ASSERT"}], "ran into a problem"),
    ([{"message": {"content": "Half"}}], "stopped halfway")])
def test_its_problems_in_plain_words(make, ollama, said, words):
    ollama.says = [said]
    b = make(mode="unlimited")
    with pytest.raises(brain.BrainError, match=words):
        b.ask("x")
    assert b.history == []


def test_your_own_model_comes_first(cfg):
    here = [{"name": n, "here": True} for n in ("mistral:7b", "qwen3:4b-instruct")]
    assert second.chosen(cfg, here) == "qwen3:4b-instruct"
    cfg["second_model"] = "mistral:7b"
    assert second.chosen(cfg, here) == "mistral:7b" and second.chosen(cfg, here[1:]) == "qwen3:4b-instruct"
    assert second.chosen(cfg, None) == second.chosen(cfg, []) == ""


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080)])
def test_the_config_page_picks_the_brain(page, size):  # noqa: F811
    drawn(page.hud, *size)
    for mode in ("unlimited", "smart", "auto"):
        click(page, f"brain_{mode}")
        assert page.cfg["brain"] == config.load()["brain"] == page.assistant.brain.cfg["brain"] == mode
        drawn(page.hud, *size)
        assert not [t for box in page.hud.pbox.values() for t in crowded(page.hud, box)]


def test_the_config_page_says_who_thinks_and_what_is_left(page, monkeypatch):  # noqa: F811
    h, b = page.hud, page.assistant.brain
    monkeypatch.setattr(second, "peek", lambda: [MODEL])
    h.usage = {"tokens": 50_000}
    assert {"GROQ", "gpt-oss-120b", "100.0K of 150.0K tokens"} <= drawn(h).keys()  # until Groq said it, what Toby counted
    h.usage = {"tokens": 1, "models": {"openai/gpt-oss-120b": {"left": 12, "limit": 100}}}
    assert "12 of 100 requests" in drawn(h)
    b.away_until = brain.time.time() + 60  # Auto, and Groq's limit is reached
    assert {"THIS PC", "qwen3.5:4b"} <= drawn(h).keys()
    page.cfg["brain"] = "smart"
    assert {"GROQ", "gpt-oss-120b"} <= drawn(h).keys()
    page.cfg["brain"] = "unlimited"
    monkeypatch.setattr(second, "peek", lambda: [])
    assert "nobody: no model here yet" in drawn(h)


def test_the_choice_counts_at_once_even_halfway_a_job(make, ollama):
    ollama.says = [says("Done")]
    b = make(answer(calls=[tool_call("open_app", '{"name": "Spotify"}')]), answer("Groq again"), mode="smart")
    run = b.run_tool
    b.run_tool = lambda name, args: b.cfg.update(brain="unlimited") or run(name, args)  # you click it while he works
    assert b.ask("open spotify") == "Done" and len(b.ran) == 1
    b.cfg["brain"] = "smart"
    assert b.ask("x") == "Groq again"


@pytest.mark.parametrize("card, fits", [(0, ["granite4.1:3b"]), (2, ["qwen3.5:4b", "qwen3:4b-instruct", "granite4.1:3b"]),
                                        (6, list(second.SUGGESTED))])
def test_what_fits_this_pc(ollama, monkeypatch, card, fits):
    monkeypatch.setattr(second, "graphics", lambda: (card * GB, 0))
    monkeypatch.setattr(second.psutil, "virtual_memory", lambda: NS(total=15 * GB))
    ollama.models = [{"name": "huge:70b", "size": 40 * GB}]
    found = second.look()
    assert found[0] == {"name": "huge:70b", "size": 40 * GB, "here": True, "fits": False}
    assert [m["name"] for m in found if m["fits"]] == fits and not any(m["here"] for m in found[1:])


@pytest.mark.parametrize("said, memory", [(b"6141, 3880\r\n", (6141 * 2 ** 20, 3880 * 2 ** 20)), (b"", (0, 0)), (b"No devices were found", (0, 0))])
def test_the_graphics_card(monkeypatch, said, memory):
    monkeypatch.setattr(second.subprocess, "run", lambda *a, **k: NS(stdout=said))
    assert second.graphics() == memory


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080)])
def test_the_page_lists_the_models(page, monkeypatch, size):  # noqa: F811
    models = [MODEL, {"name": "huge-model-with-a-long-name-from-somebody:70b-instruct-q4", "size": 40 * GB, "here": True, "fits": False}]
    monkeypatch.setattr(second, "peek", lambda: models)
    shown = drawn(page.hud, *size)
    assert {"qwen3.5:4b", "3.0 GB · fits this PC", "40.0 GB · too big for this PC", "IN USE"} <= {t.replace("\u2009", "") for t in shown}
    assert not crowded(page.hud, page.hud.pbox["brain"])


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080)])
def test_without_ollama_one_line_and_its_download_page(page, monkeypatch, pc, size):  # noqa: F811
    monkeypatch.setattr(second, "peek", lambda: None)
    shown = drawn(page.hud, *size)
    assert [t for t in shown if "free program" in t] and not crowded(page.hud, page.hud.pbox["brain"])
    click(page, "brain_ollama")
    assert pc.browser == [second.DOWNLOAD]
