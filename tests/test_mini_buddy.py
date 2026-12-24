"""The mini buddy (M): the beetle in the HUD's corner view. No real window is shown."""

import time

import pytest
from test_overlay import hud_ov, ov  # noqa: F401  (fixtures)

from toby import bug, driving, hud, tasks, theme, voice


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


# ---- the corner view (M1.3) ------------------------------------------------------------

@pytest.fixture
def mini(hud_ov, late):  # noqa: F811
    """The corner view, drawn once. mini.draw(): draw it again; returns its texts."""
    h = hud_ov.hud
    hud_ov.bug_state, h.mini = "idle", True

    def draw():
        h._frame()
        return [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]

    h.draw = draw
    draw()
    return h


def colors(h, tag):
    kinds = {"rectangle": "fill", "arc": "outline"}
    return {h.c.itemcget(i, kinds[h.c.type(i)]) for i in h.c.find_withtag(tag) if h.c.type(i) in kinds}


def test_the_beetle_sits_inside_the_ring(mini, monkeypatch):
    arcs = [i for i in mini.c.find_withtag("live") if mini.c.type(i) == "arc"]
    x1, y1, x2, y2 = mini.c.bbox("beetle")
    rx1, ry1, rx2, ry2 = mini.c.bbox(*arcs)
    assert len(arcs) == 12 and rx1 < x1 and ry1 < y1 and x2 < rx2 and y2 < ry2 and ry2 <= hud.PLATE
    assert bug.PALETTE["C"] in colors(mini, "beetle") and theme.ACCENT in colors(mini, "live")
    items = mini.c.find_withtag("beetle")
    monkeypatch.setattr(bug, "frame", lambda *a, same=list(mini.beetle): same)
    mini.draw()
    assert mini.c.find_withtag("beetle") == items  # the same picture isn't drawn again


def test_amber_when_it_needs_you(mini):
    assert theme.AMBER not in colors(mini, "live")
    put(mini.ov, ("failed", 1))
    mini.draw()
    assert theme.AMBER in colors(mini, "live") and bug.PALETTE["B"] in colors(mini, "beetle")


def test_it_comes_back_after_the_full_screen(mini):
    mini.mini = False
    mini.draw()
    assert not mini.c.find_withtag("beetle")
    mini.mini = True
    mini.draw()
    assert mini.c.find_withtag("beetle")
