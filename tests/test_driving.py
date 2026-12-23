"""Who has the keyboard, and stopping it at once. No real key or window is touched."""

import threading
import time

import pytest
from test_hands import CHAT, NOTES, desk, toby  # noqa: F401  (the pretend desktop)

from toby import driving, overlay, tasks, tools, winapi


@pytest.fixture
def task():
    tasks._local.task = tasks.Task(1, "x")
    yield tasks._local.task
    tasks._local.task = None


def test_knows_who_has_the_keyboard():
    assert driving.now() is None and not driving.stop()
    with driving.hands("typing") as outer:
        assert driving.now() is outer
        with driving.hands("something inside it") as inner:
            assert inner is outer
        assert driving.now().what == "typing"
    assert driving.now() is None


def test_stop_ends_the_typing_and_the_task(toby, desk, task):  # noqa: F811
    desk.on_type = driving.stop
    out = toby.run_tool("type_into", {"window": "whatsapp", "text": "a" * 60, "press_enter": True})
    assert out == "error: you stopped me; I stopped typing part-way"
    assert desk.got[CHAT] == "a" * 20 and task.cancelled.is_set()
    assert "cancelled" in toby.run_tool("type_into", {"window": "notepad", "text": "hi"})  # no second try
    assert not desk.got[NOTES] and driving.now() is None


def test_stop_also_reaches_the_job_that_waits_for_its_turn():
    said, waiting = [], threading.Event()

    def second():
        waiting.set()
        try:
            with driving.hands("second"):
                said.append("typed")
        except tools.ToolError as exc:
            said.append(str(exc))

    with driving.hands("first"):
        other = threading.Thread(target=second, daemon=True)
        other.start()
        assert waiting.wait(5)
        while len(driving._drives) < 2:
            pass
        assert driving.now().what == "first"
        assert driving.stop()
    other.join(5)
    assert said == ["you stopped me; I did nothing"] and driving.now() is None


def test_esc_in_any_app_stops_it_but_not_one_from_before(monkeypatch):
    taps = [True, False, False, True]  # the first was before Toby started
    monkeypatch.setattr(winapi, "escape_pressed", lambda: bool(taps) and taps.pop(0))
    with driving.hands("typing") as drive:
        assert drive.stopped.wait(5) and not taps
        with pytest.raises(tools.ToolError, match="you stopped me; I typed nothing"):
            driving.check("typed nothing")


def test_the_esc_watcher_ends_with_the_job():
    with driving.hands("typing"):
        assert any(t.name == "toby-escape" for t in threading.enumerate())
    end = time.time() + 5
    while any(t.name == "toby-escape" for t in threading.enumerate()):
        assert time.time() < end


def test_the_hotkey_only_stops_it(monkeypatch):
    did = []
    bar = type("Bar", (), {"hush": lambda self: False, "cfg": {"voice_input": False}, "_post": lambda self, m: did.append(m)})()
    with driving.hands("typing") as drive:
        overlay.Overlay._hotkey_pressed(bar)
        assert drive.stopped.is_set() and not did
    overlay.Overlay._hotkey_pressed(bar)
    assert did == ["toggle"]
