"""The assistant: local quick commands and running tools safely."""

import pytest

from toby import core, tools


@pytest.fixture
def assistant(cfg, events):
    a = core.Assistant(cfg, events)

    def no_ai(text):
        raise AssertionError(f"AI should not be called for: {text}")

    a.brain.ask = no_ai
    return a


@pytest.mark.parametrize("text", ["what time is it", "Hey Toby, what's the time?", "time"])
def test_time_is_local(assistant, text):
    reply, ok = assistant.handle(text)
    assert ok and reply.startswith("It's ")


def test_date_is_local(assistant):
    assert assistant.handle("what's the date")[0].startswith("Today is ")


def test_lock_is_local(assistant, pc):
    assert assistant.handle("lock my pc") == ("Locked.", True)
    assert pc.locked == 1


@pytest.mark.parametrize("text, url", [
    ("open youtube", "https://www.youtube.com"),
    ("please open github.com", "https://github.com"),
])
def test_open_site_is_local(assistant, pc, text, url):
    assert assistant.handle(text)[1]
    assert pc.browser == [url]


def test_open_app_is_local(assistant, pc, events):
    assert assistant.handle("open spotify") == ("Opening Spotify.", True)
    assert pc.launched and ("end", True, "") in events.log


def test_open_folder_is_local(assistant, pc):
    assistant.handle("open downloads")
    assert pc.opened and pc.opened[0].lower().endswith("downloads")


def test_unsure_app_goes_to_the_ai(cfg, events):
    a = core.Assistant(cfg, events)
    a.brain.ask = lambda text: "from the AI"
    assert a.handle("open that thing I used yesterday") == ("from the AI", True)


def test_brain_errors_become_replies(cfg, events):
    a = core.Assistant(cfg, events)

    def fail(text):
        raise core.BrainError("I can't reach Groq.")

    a.brain.ask = fail
    assert a.handle("tell me a joke") == ("I can't reach Groq.", False)


def test_risky_tool_declined(cfg, pc):
    from conftest import FakeEvents

    ev = FakeEvents(allow=False)
    a = core.Assistant(cfg, ev)
    result = a.run_tool("power", {"action": "shutdown"})
    assert result.startswith("error: the user declined")
    assert pc.popen == [] and "start" not in ev.kinds()


def test_risky_tool_allowed(cfg, pc, events):
    a = core.Assistant(cfg, events)
    assert "started" in a.run_tool("power", {"action": "shutdown"})
    assert events.kinds() == ["confirm", "start", "end"]


def test_tool_error_is_reported_not_raised(cfg, events):
    a = core.Assistant(cfg, events)
    assert a.run_tool("open_app", {"name": "xyzzy"}).startswith("error:")
    assert events.log[-1][:2] == ("end", False)


def test_crashing_tool_does_not_kill_toby(cfg, events, monkeypatch):
    def boom():
        raise RuntimeError("kaboom")

    monkeypatch.setitem(tools.TOOLS["system_status"], "fn", boom)
    a = core.Assistant(cfg, events)
    assert a.run_tool("system_status", {}) == "error: kaboom"
    assert events.log[-1] == ("end", False, "kaboom")


def test_unknown_tool(cfg, events):
    assert core.Assistant(cfg, events).run_tool("teleport", {}).startswith("error")


def test_greeting_uses_name(cfg):
    assert "Tester" in core.greeting(cfg)


@pytest.mark.parametrize("exc, words", [
    (PermissionError("denied"), "admin rights"),
    (FileNotFoundError(2, "nope", "C:/x.txt"), "couldn't find C:/x.txt"),
    (TimeoutError(), "took too long"),
    (OSError(22, "x", None, 1155), "no app is set up"),
    (OSError(22, "x", None, 1223), "cancelled"),
    (RuntimeError("plain"), "plain"),
])
def test_friendly_errors(exc, words):
    assert words in core.friendly(exc)
