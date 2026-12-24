"""The mini buddy (M): the beetle in the HUD's corner view. No real window is shown."""

import time

import pytest
from test_overlay import hud_ov, ov  # noqa: F401  (fixtures)

from toby import bug, driving, tasks, voice


@pytest.fixture
def late(monkeypatch):
    """late(True): it's in your quiet hours."""
    def use(on):
        monkeypatch.setattr(voice, "late", lambda cfg: on)

    use(False)
    return use


def put(o, *tasks_):
    """The task list: (status, seconds since it ended)."""
    o.runner.tasks[:] = [tasks.Task(n, f"job {n}", status=s, started=1.0, finished=time.time() - ago if ago is not None else 0.0)
                         for n, (s, ago) in enumerate(tasks_)]


@pytest.mark.parametrize("listed, mood, move", [
    ([], "idle", "idle"), ([], "listening", "listening"), ([("done", 1)], "talking", "talking"),
    ([("running", None)], "working", "working"), ([("running", None)], "thinking", "thinking"),
    ([("paused", None)], "idle", "idle"), ([("done", 1)], "idle", "done"), ([("done", 60)], "idle", "idle"),
    ([("failed", 1)], "idle", "worried"), ([("failed", 60)], "idle", "idle"), ([], "error", "worried"),
    ([("failed", 1), ("running", None)], "working", "worried"), ([("done", 1), ("running", None)], "working", "working")])
def test_the_beetle_does_what_fits_the_moment(hud_ov, late, listed, mood, move):  # noqa: F811
    hud_ov.bug_state = mood
    put(hud_ov, *listed)
    assert hud_ov.hud.buddy_move == move and move in bug.STATES


def test_it_dozes_only_at_night_with_nothing_to_do(hud_ov, late):  # noqa: F811
    hud_ov.bug_state = "idle"
    late(True)
    assert hud_ov.hud.buddy_move == "dozing"
    put(hud_ov, ("running", None))
    assert hud_ov.hud.buddy_move == "working"


def test_it_watches_the_typing_and_asks_for_you(hud_ov, late):  # noqa: F811
    put(hud_ov, ("running", None))
    with driving.hands("typing into Notepad") as drive:
        assert hud_ov.hud.buddy_move == "watching"
        drive.handed = True  # a login: your turn
        assert hud_ov.hud.buddy_move == "asking"
    hud_ov.pending_confirm = (None, {}, None)
    assert hud_ov.hud.buddy_move == "asking"
    hud_ov.pending_confirm = None
