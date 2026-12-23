"""Who has the keyboard, and stopping it at once. No real key or window is touched."""

import threading

import pytest
from test_hands import CHAT, NOTES, desk, toby  # noqa: F401  (the pretend desktop)

from toby import driving, tasks, tools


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
