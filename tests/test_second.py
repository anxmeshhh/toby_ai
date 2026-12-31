"""The second brain: a model on this PC, against a fake Ollama on this PC."""
import json
import re
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace as NS

import groq
import httpx
import pytest
from test_brain import FakeGroq, answer, limited, tool_call
from test_overlay import crowded, drawn, hud_ov, ov  # noqa: F401
from test_voices_page import click, page  # noqa: F401

from toby import brain, config, core, memory, second

REAL = second._ollama  # conftest takes it away from every test
GB = 10 ** 9
MODEL = {"name": "qwen3.5:4b", "size": 3 * GB, "here": True, "fits": True}


@pytest.fixture
def ollama(monkeypatch):
    """A fake Ollama. .models: what is here; .says: its answers to /api/chat, each a list of lines; .asked: what it got;
    .loaded: what /api/ps says is in the memory (None: every model that is here)."""
    fake = NS(models=[{"name": "qwen3.5:4b", "size": 3 * GB}], says=[], asked=[], loaded=None)

    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or "null")
            lists = {"/api/tags": fake.models, "/api/ps": fake.models if fake.loaded is None else fake.loaded}
            if self.path not in lists:
                fake.asked.append((self.command, self.path, body))
            lines = [{"models": lists[self.path]}] if self.path in lists else fake.says.pop(0)
            self.send_response(lines[0].get("code", 200) if isinstance(lines[0], dict) else 200)
            self.end_headers()
            for line in lines:
                self.wfile.write(json.dumps(line).encode() + b"\n")

        do_GET = do_POST = do_DELETE = answer

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    server.handle_error = lambda *a: None  # Toby hangs up on purpose when you stop something
    monkeypatch.setattr(second, "_ollama", REAL)
    monkeypatch.setattr(second, "PORT", server.server_port)
    monkeypatch.setattr(second, "FRESH", 0)
    yield fake
    server.shutdown()
    server.server_close()


def says(text="", *calls, why="stop"):
    """Ollama's lines for one answer: the words in pieces, the skill calls, and the end with what it read and wrote."""
    return [*({"message": {"content": w}} for w in re.findall(r"\S+ ?", text)),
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
    ([{"code": 400, "error": "registry/x does not support tools"}], "can't use my skills"),
    ([{"code": 404, "error": "model 'x' not found"}], "isn't on this PC any more"),
    ([{"message": {"content": "Half"}}, {"error": "GGML_ASSERT"}], "ran into a problem"),
    ([{"message": {"content": "Half"}}], "stopped halfway"), (["not an object"], "broken answer")])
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
    assert {"qwen3.5:4b", "3.0 GB · fits this PC · 24 of 43 test jobs right", "40.0 GB · too big for this PC", "IN USE"} <= {t.replace("\u2009", "") for t in shown}
    assert not crowded(page.hud, page.hud.pbox["brain"])


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080)])
def test_without_ollama_one_line_and_its_download_page(page, monkeypatch, pc, size):  # noqa: F811
    monkeypatch.setattr(second, "peek", lambda: None)
    shown = drawn(page.hud, *size)
    assert [t for t in shown if "free program" in t] and not crowded(page.hud, page.hud.pbox["brain"])
    click(page, "brain_ollama")
    assert pc.browser == [second.DOWNLOAD]


@pytest.fixture
def told(monkeypatch):
    """What Toby said about it, and no waiting for threads: they run at once."""
    said = []
    monkeypatch.setattr(second.buddy, "notify", lambda text, *a, **k: said.append(text))
    monkeypatch.setattr(second.threading, "Thread", lambda target, args=(), **k: NS(start=lambda: target(*args)))
    return said


def pulls(*percents, end=({"status": "success"},)):
    return [{"status": "pulling manifest"}, *({"status": "pulling", "digest": "a", "total": 100, "completed": p} for p in percents), *end]


def test_get_a_model_with_progress(ollama, told, monkeypatch):
    seen, real = [], second._parts

    def parts(got):
        for part in real(got):
            yield part
            seen.append(second.getting.get("percent"))

    monkeypatch.setattr(second, "_parts", parts)
    ollama.says = [pulls(0, 40, 100)]
    second.get("mistral:7b")
    assert ollama.asked == [("POST", "/api/pull", {"model": "mistral:7b"})] and seen == [0, 0, 40, 99, 99]
    assert told == ["mistral:7b is here. I can think on this PC now."] and second.getting == {}


@pytest.mark.parametrize("end, words", [([{"error": "write: no space left on device"}], "free disk space"), ([], "stopped halfway"),
                                        ([{"error": "dial tcp: lookup registry.ollama.ai: no such host"}], "can't reach the internet")])
def test_a_download_that_fails_says_why(ollama, told, end, words):
    ollama.says = [pulls(10, end=end)]
    second.get("qwen3.5:4b")
    assert len(told) == 1 and words in told[0] and second.getting == {}


def test_stop_ends_the_download_quietly(ollama, told, monkeypatch):
    real = second._parts
    monkeypatch.setattr(second, "_parts", lambda got: _stopping(real(got)))
    ollama.says = [pulls(10, 20, 30)]
    second.get("qwen3.5:4b")
    assert told == [] and second.getting == {}


def _stopping(parts):
    for part in parts:
        if part.get("completed"):
            second.stop()
        yield part


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080)])
def test_the_page_gets_uses_and_removes_models(page, ollama, told, monkeypatch, size):  # noqa: F811
    monkeypatch.setattr(second, "graphics", lambda: (6 * GB, 0))
    ollama.models = [{"name": "qwen3.5:4b", "size": 3 * GB}, {"name": "mistral:7b", "size": 4 * GB}, {"name": "huge:70b", "size": 40 * GB}]
    second.look()
    h, box = page.hud, lambda: page.hud.pbox["brain"]
    monkeypatch.setattr(second, "peek", lambda: second._seen[1])

    drawn(h, *size)

    def shown():  # the next frame
        h.c.delete("live")
        h._live(*size, 1.0, 0.0)
        texts = {h.c.itemcget(i, "text").replace("\u200a", "") for i in h.c.find_all() if h.c.type(i) == "text"}
        assert not crowded(h, box())
        return texts

    assert {"GET", "USE", "REMOVE", "IN USE"} <= shown() and not h.c.find_withtag("brain_USE_huge:70b")
    click(page, "brain_USE_mistral:7b")
    assert config.load()["second_model"] == "mistral:7b" and second.chosen(page.cfg, second.look()) == "mistral:7b"
    click(page, "brain_REMOVE_qwen3.5:4b")
    assert ollama.asked == [] and "Remove it from this PC?" in shown()  # it asks first
    click(page, "brain_KEEP_qwen3.5:4b")
    assert "Remove it from this PC?" not in shown()
    click(page, "brain_REMOVE_qwen3.5:4b")
    shown()
    ollama.says = [[{}]]
    click(page, "brain_REMOVE IT_qwen3.5:4b")
    assert ollama.asked == [("DELETE", "/api/delete", {"model": "qwen3.5:4b"})]
    second.getting.update(name="granite4.1:3b", percent=43)
    now = shown()
    assert {"STOP", "getting it, 43%"} <= now and "GET" not in now  # one at a time
    click(page, "brain_STOP_granite4.1:3b")
    assert second.getting["stop"]


def _timeout(cls):
    return cls(request=httpx.Request("POST", "https://api.groq.com/x"))


@pytest.mark.parametrize("gone", [[limited("600")] * 3, [_timeout(groq.APIConnectionError)] * 2, [_timeout(groq.APITimeoutError)]])
def test_auto_goes_on_where_the_job_was(make, ollama, monkeypatch, gone):
    monkeypatch.setattr(brain.time, "sleep", lambda s: None)
    ollama.says = [says("", ("set_timer", {"minutes": 5})), says("Both done")]
    b = make(answer(calls=[tool_call("open_app", '{"name": "Spotify"}')]), *gone)
    assert b.ask("open spotify and set a 5 minute timer") == "Both done"
    assert b.ran == [("open_app", {"name": "Spotify"}), ("set_timer", {"minutes": 5})]  # nothing twice, nothing left out
    sent = ollama.asked[0][2]["messages"]  # what Groq did already is there for it to read
    assert sent[-2]["tool_calls"][0]["function"]["name"] == "open_app" and "open_app ok" in sent[-1]["content"]
    assert [m["role"] for m in b.history] == ["user", "assistant", "tool", "assistant", "tool", "assistant"]


def test_he_says_it_once_and_goes_back_by_himself(make, ollama, events, monkeypatch):
    ollama.says = [says("one"), says("two"), says("three")]
    b = make(*[limited("600")] * 3, answer("groq"), *[limited("600")] * 3)
    b.aside("s", {}, 10)  # a small job of his own: nothing you asked for, so not a word
    notices = lambda: [e[1] for e in events.log if e[0] == "notice" and "this PC" in e[1]]  # noqa: E731
    assert notices() == [] and b.ask("a") == "two" and len(notices()) == 1
    b.away_until = 0.0  # ten minutes later
    b.backup_until = 0.0
    assert b.ask("b") == "groq" and len(notices()) == 1
    assert b.ask("c") == "three" and len(notices()) == 2


@pytest.mark.parametrize("mode", ["auto", "unlimited"])
def test_the_web_and_pictures_need_groq_and_he_says_so(make, ollama, mode):
    b = make(answer("3.14"), *[limited("600")] * 4, mode=mode)
    assert b.look_up("latest python?").content == "3.14"  # Groq still does these two
    with pytest.raises(brain.BrainError, match="I need Groq to search the web. Groq's rate limit"):
        b.look_up("latest python?")
    with pytest.raises(brain.BrainError, match="I need Groq to look at a window. Groq's rate limit"):
        b.see(b"jpeg", "what's wrong?")
    assert ollama.asked == []


@pytest.mark.parametrize("mode, asks", [("smart", False), ("unlimited", True)])
def test_until_it_is_proven_it_asks_before_it_deletes(assistant, events, ollama, mode, asks):
    a = assistant
    del a.brain.ask  # the real one
    a.cfg.update(brain=mode, write_actions="auto")
    memory.remember("the gate code is 1234")
    a.brain.client = FakeGroq(answer(calls=[tool_call("memory", '{"action": "forget", "fact": "the gate code"}')]), answer("Gone."))
    ollama.says = [says("", ("memory", {"action": "forget", "fact": "the gate code"})), says("Gone.")]
    events.allow = False
    a.handle("that code for the gate is old, get rid of it")
    questions = [e[1] for e in events.log if e[0] == "confirm"]
    assert len(questions) == asks and all("brain on this PC" in q for q in questions)
    assert bool(memory.facts()) == asks  # you said no


def test_what_it_did_is_no_recipe_yet(assistant, ollama, monkeypatch):
    learned = []
    monkeypatch.setattr(core.recipes, "learn", lambda *a: learned.append(a))
    del assistant.brain.ask
    for mode in ("unlimited", "smart"):
        assistant.cfg["brain"] = mode
        assistant.brain.client = FakeGroq(answer("Done"))
        ollama.says = [says("Done")]
        assistant.handle(f"do the {mode} thing for me")
    assert [text for text, *_ in learned] == ["do the smart thing for me"]


def memory_free(monkeypatch, card, ram):
    monkeypatch.setattr(second, "graphics", lambda: (6 * GB, card * GB))
    monkeypatch.setattr(second.psutil, "virtual_memory", lambda: NS(total=16 * GB, available=ram * GB))


def test_it_leaves_the_memory_after_a_few_quiet_minutes(make, ollama):
    ollama.says = [says("ok")]
    make(mode="unlimited").ask("x")
    assert ollama.asked[0][2]["keep_alive"] == 300  # Ollama counts the seconds, so it also leaves when Toby is gone


@pytest.mark.parametrize("card, ram, loaded, fine", [
    (5, 1, [], True),  # all of it fits on the graphics card
    (0, 8, [], True), (0, 7, [], False), (2, 5, [], False),  # a 3 GB model, and 3 GB stay free for the rest
    (0, 1, [{"name": "qwen3.5:4b", "size": 3 * GB}], True),  # it's there already
    (0, 1, [{"name": "other:4b", "size": 5 * GB, "size_vram": 5 * GB}], True)])  # Ollama takes that one out first
def test_with_too_little_memory_he_says_so(make, ollama, monkeypatch, card, ram, loaded, fine):
    memory_free(monkeypatch, card, ram)
    ollama.loaded, ollama.says = loaded, [says("ok")]
    b = make(mode="unlimited")
    if fine:
        assert b.ask("x") == "ok"
    else:
        with pytest.raises(brain.BrainError, match="too little memory free"):
            b.ask("x")
        assert ollama.asked == [] and b.history == []


def test_when_neither_brain_can_he_says_both(make, ollama, events, monkeypatch):
    memory_free(monkeypatch, 0, 2)
    ollama.loaded = []
    b = make(*[limited("600")] * 3, answer("groq"))
    with pytest.raises(brain.BrainError, match="Groq can't answer right now. There's too little memory"):
        b.ask("x")
    assert not [e for e in events.log if e[0] == "notice" and "this PC goes on" in e[1]]  # it didn't
    b.backup_until = 0.0
    assert b.ask("x") == "groq"  # Groq is asked again right away


def test_a_game_gets_the_graphics_card(make, ollama, monkeypatch):
    monkeypatch.setattr(second.threading, "Thread", lambda target, **k: NS(start=target))
    front = [None]
    monkeypatch.setattr(second.winapi, "front_window", lambda: front[0])
    second.tick()
    ollama.says = [says("ok"), [{"done": True}]]
    b = make(mode="unlimited")
    b.ask("x")
    second.tick()
    assert len(ollama.asked) == 1
    front[0] = NS(full_screen=True)
    second.tick()  # you start a game: it goes at once
    second.tick()
    assert [a[2].get("keep_alive") for a in ollama.asked] == [300, 0] and ollama.asked[1][2]["messages"] == []
    with pytest.raises(brain.BrainError, match="full screen"):
        b.ask("x")
    assert len(ollama.asked) == 2  # and it isn't loaded while you play


def test_cancel_stops_it_halfway(make, ollama, monkeypatch):
    task = core.tasks.Task(1, "x", status="running")
    task.cancelled.set()
    monkeypatch.setattr(core.tasks._local, "task", task, raising=False)
    ollama.says = [says("a long text")]
    with pytest.raises(brain.BrainError, match="Cancelled"):
        make(mode="unlimited").ask("x")


def test_the_boot_check_knows_the_brain_on_this_pc(cfg, ollama, monkeypatch):
    def offline(**k):
        raise _timeout(groq.APIConnectionError)

    monkeypatch.setattr(brain.groq, "Groq", offline)
    assert brain.check_connection(cfg) == ("ok", "offline, so this PC · qwen3.5:4b")
    cfg["brain"] = "unlimited"
    assert brain.check_connection(cfg) == ("ok", "this PC · qwen3.5:4b")
    cfg["brain"] = "smart"
    assert brain.check_connection(cfg)[0] == "warn"


def test_setup_tests_a_key_at_groq_and_nowhere_else(cfg, monkeypatch):
    from toby import onboarding

    asked = []
    monkeypatch.setattr(brain, "check_connection", lambda c: asked.append((c["groq_api_key"], c["brain"])) or ("ok", ""))
    monkeypatch.setattr(onboarding, "_ask", lambda *a, **k: "new-key")
    monkeypatch.setattr(onboarding, "_continue", lambda: None)
    onboarding.step_brain(cfg)  # a model on this PC says nothing about the key
    assert asked == [("new-key", "smart")] and (cfg["groq_api_key"], cfg["brain"]) == ("new-key", "auto")


def test_a_small_job_never_takes_groq_away_from_you(make, ollama):
    ollama.says = [says("small")]
    b = make(limited("600"), limited("600"), answer("groq"))  # the two small models are used up, the big one isn't
    assert b.aside("s", {}, 10, small=True).message.content == "small"
    assert b.ask("x") == "groq" and b.client.requests[-1]["model"] == "openai/gpt-oss-120b"


@pytest.mark.parametrize("mode", ["auto", "smart", "unlimited"])
def test_the_web_and_pictures_stop_at_todays_budget_too(make, ollama, mode):
    b = make(mode=mode)
    config.add_usage(b.cfg["daily_token_budget"])
    for ask in (lambda: b.look_up("latest python?"), lambda: b.see(b"jpeg", "what's wrong?")):
        with pytest.raises(brain.BrainError, match="I need Groq to .*today's AI token budget"):
            ask()
    assert b.client.requests == ollama.asked == []


def test_a_job_it_only_helped_with_is_no_recipe_either(assistant, ollama, monkeypatch):
    learned = []
    monkeypatch.setattr(core.recipes, "learn", lambda text, *_: learned.append(text))
    a = assistant
    del a.brain.ask
    ollama.says = [says("", ("system_status", {}))]
    a.brain.client = FakeGroq(*[limited("600")] * 3, answer("Done"), answer("Done"))
    run = a.brain.run_tool
    a.brain.run_tool = lambda name, args: a.cfg.update(brain="smart") or run(name, args)  # Groq is back for the last answer
    a.brain.backup_until = 0.0
    a.handle("do the first thing for me")
    a.handle("do the other thing for me")
    assert learned == ["do the other thing for me"]


def test_stop_just_after_the_end_blocks_no_later_download(ollama, told):
    second.stop()
    assert second.getting == {}
    ollama.says = [pulls(100)]
    second.get("qwen3.5:4b")
    assert told == ["qwen3.5:4b is here. I can think on this PC now."]


def test_cancel_does_not_wait_until_the_model_is_loaded(monkeypatch):
    slow = socket.create_server(("127.0.0.1", 0))  # takes the request, and says nothing
    monkeypatch.setattr(second, "_ollama", REAL)
    monkeypatch.setattr(second, "PORT", slow.getsockname()[1])
    task = core.tasks.Task(1, "x", status="running")
    monkeypatch.setattr(core.tasks._local, "task", task, raising=False)
    threading.Timer(0.3, task.cancelled.set).start()
    start = second.time.time()
    with slow, pytest.raises(second.Refused, match="Cancelled"):
        second.create("x", [{"role": "user", "content": "hi"}], 100)
    assert second.time.time() - start < 5


def sizes(body):
    return second._size(body["messages"]) + second._size(body["tools"]) + body["options"]["num_predict"]


def test_a_long_job_fits_and_keeps_your_request(make, ollama):
    window = "the first line " + "x " * 2000 + " the last line"
    ollama.says = [says("ok"), says("", ("read_window", {})), says("", ("clipboard", {"action": "read"})), says("It says no")]
    b = make(mode="unlimited")
    b.run_tool = lambda name, args: window * (1 + (name == "clipboard"))
    b.ask("an old question " + "y " * 3000)
    assert b.ask("what does this window say about my order?") == "It says no"
    for _, _, body in ollama.asked:
        assert sizes(body) <= second.CONTEXT and body["options"]["num_predict"] >= second.ANSWER
        assert body["messages"][0]["role"] == "system" and body["messages"][0]["content"].startswith("You are Toby")
    last = ollama.asked[-1][2]["messages"]
    assert last[1] == {"role": "user", "content": "what does this window say about my order?"}  # the old exchange went first
    assert "the first line" in last[3]["content"] and "the last line" in last[3]["content"] and last[-1]["role"] == "tool"
    assert "y y y" in b.history[0]["content"]  # only what is sent is shorter


@pytest.mark.parametrize("text", ["word " * 6000, "नमस्ते " * 1200], ids=["long", "hindi"])
def test_a_request_that_does_not_fit_is_never_cut(make, ollama, text):
    with pytest.raises(brain.BrainError, match="too much for the brain on this PC"):
        make(mode="unlimited").ask(text)
    assert ollama.asked == []


@pytest.mark.parametrize("mode, asks", [("smart", 0), ("unlimited", 1)])
def test_it_asks_before_it_presses_enter(assistant, events, ollama, monkeypatch, mode, asks):
    a, typed = assistant, []
    del a.brain.ask
    a.cfg.update(brain=mode, write_actions="auto")
    monkeypatch.setitem(core.tools.TOOLS["type_into"], "prepare", lambda args: {**args, "win": NS(title="Spotify", exe="Spotify.exe", hwnd=1), "search": "Search"})
    monkeypatch.setitem(core.tools.TOOLS["type_into"], "confirm", False)
    monkeypatch.setitem(core.tools.TOOLS["type_into"], "fn", lambda window, text, press_enter=False, win=None, search="": typed.append(text) or "Searched")
    call = {"window": "spotify", "text": "lofi", "press_enter": True}
    a.brain.client = FakeGroq(answer(calls=[tool_call("type_into", json.dumps(call))]), answer("Okay."))
    ollama.says = [says("", ("type_into", call)), says("Okay.")]
    events.allow = False
    a.handle("look up lofi in there for me")
    questions = [e[1] for e in events.log if e[0] == "confirm"]
    assert len(questions) == asks and all("brain on this PC" in q for q in questions) and typed == ["lofi"] * (not asks)


def test_cancelling_an_answer_from_here_does_not_send_the_next_one_to_groq(make, ollama, monkeypatch):
    task = core.tasks.Task(1, "x", status="running")
    monkeypatch.setattr(core.tasks._local, "task", task, raising=False)
    ollama.says = [says("a long text"), says("here")]
    b = make()
    b.away_until = brain.time.time() + 600
    task.cancelled.set()
    with pytest.raises(brain.BrainError, match="Cancelled"):
        b.ask("x")
    task.cancelled.clear()
    assert b.ask("y") == "here" and b.client.requests == []
