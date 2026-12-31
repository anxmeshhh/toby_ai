"""The "What's this?" key: he explains the window you're in, and you can go on asking. The AI and the windows are fakes."""

import json
from types import SimpleNamespace

from test_brain import answer, make, tool_call  # noqa: F401  (make: a fixture)
from test_overlay import ov, texts  # noqa: F401  (ov: a fixture)

from toby import config, core, driving, overlay, winapi

ERROR = "Window: PS C:\\work\nModuleNotFoundError: No module named 'requests'"


def press(ov, monkeypatch):  # noqa: F811
    """Ctrl+Alt+W, as the hotkey's thread gets it from Windows. Returns what Toby is asked to do."""
    asked = []
    monkeypatch.setattr(ov, "_post", lambda kind: getattr(ov, f"_on_{kind}")())
    monkeypatch.setattr(ov.runner, "submit", lambda text, *a, **k: asked.append((text, winapi.last_window)))
    ov._explain_pressed()
    return asked


def test_the_key_asks_about_the_window_you_are_in(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(winapi, "note_front", lambda: monkeypatch.setattr(winapi, "last_window", 7))
    monkeypatch.setattr(winapi, "window", lambda hwnd: winapi.Window(hwnd, "PS C:\\work", "powershell.exe") if hwnd else None)
    assert press(ov, monkeypatch) == [(overlay.WHATS_THIS, 7)]
    monkeypatch.setattr(ov.recorder, "_stream", object())  # you're talking to him
    assert press(ov, monkeypatch) == []


def test_the_key_does_nothing_without_a_window(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(winapi, "window", lambda hwnd: None)
    assert press(ov, monkeypatch) == []


def test_while_he_types_the_key_only_stops_him(ov, monkeypatch):  # noqa: F811
    with driving.hands("typing") as drive:
        assert press(ov, monkeypatch) == [] and drive.stopped.is_set()


def test_the_key_can_be_switched_off_and_another_app_may_have_it(ov, monkeypatch):  # noqa: F811
    keys = []
    free = {1, 2}
    monkeypatch.setattr(overlay, "user32", SimpleNamespace(
        UnregisterHotKey=lambda w, n: None, PostThreadMessageW=lambda *a: None,
        RegisterHotKey=lambda w, n, mods, vk: keys.append((n, vk)) or n in free))
    monkeypatch.setattr(ov, "_post", lambda *a: None)
    ov._register_hotkey()
    assert (2, 0x57) in keys and not ov.explain_taken
    free.remove(2)
    ov._register_hotkey()
    ov._show_settings()
    assert ov.explain_taken and "another app uses Ctrl+Alt+W" in texts(ov)
    ov._toggle_explain()
    keys.clear()
    ov._register_hotkey()
    assert config.load()["explain_key"] is False and [n for n, _ in keys] == [1] and not ov.explain_taken


def test_he_explains_an_error_and_you_go_on_asking(make):  # noqa: F811
    b = make(answer(calls=[tool_call("read_window")]), answer("Python can't find requests. Run: pip install requests."),
             answer("pip is Python's installer."), answer("Yes."), run_tool=lambda name, args: ERROR)
    assert "pip install" in b.ask(overlay.WHATS_THIS)
    offered = [t["function"]["name"] for t in b.client.requests[0]["tools"]]
    assert "read_window" in offered
    b.ask("what is pip?")
    b.ask("is it safe?")
    second, third = (json.dumps(r["messages"]) for r in b.client.requests[-2:])
    assert "No module named" in second  # still what the window said
    assert "pip install requests" in third and "read_window" in json.dumps(b.client.requests[-1]["tools"])  # he can look again


def test_no_shortcut_takes_the_sentence(cfg, events):
    assert core.Assistant(cfg, events).quick_intent(overlay.WHATS_THIS) is None
