"""Tasks side by side on the main screen: the roster and the lanes (U6)."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import pytest
from test_live_cards import planned
from test_overlay import drawn, hud_ov, ov, task  # noqa: F401  (hud_ov, ov: fixtures)

SIZES = [(1280, 720), (1366, 768), (1920, 1080), (2560, 1440)]
LONG = "find every invoice from the last three months and put the totals in one sheet"


def texts_in(h, box):
    x1, y1, x2, y2 = box
    return {h.c.itemcget(i, "text").replace("\u200a", ""): h.c.bbox(i) for i in h.c.find_overlapping(x1, y1, x2, y2)
            if h.c.type(i) == "text"}


def three(monkeypatch, o, *more):
    """Three at once: one with a plan, one that asks you something, one without a plan."""
    a, b, c = planned("done", "running", "next"), task(2, LONG, "waiting"), task(3, LONG)
    c.steps = [["x", True, ""], ["y", None]]
    monkeypatch.setattr(o.runner, "tasks", [a, b, c, *more])
    return a, b, c


@pytest.mark.parametrize("size", SIZES)
def test_the_roster_has_an_even_row_for_every_task(hud_ov, monkeypatch, size):
    h = hud_ov.hud
    three(monkeypatch, hud_ov, task(4, LONG, "queued"))
    drawn(h, *size)
    box = h._layout(*size)["right"][1]
    shown = texts_in(h, box)
    rows = [shown[f"#{n}"] for n in (1, 2, 3, 4)]
    gaps = [b[1] - a[1] for a, b in zip(rows, rows[1:])]
    assert max(gaps) - min(gaps) <= 1 and all(a[3] <= b[1] for a, b in zip(rows, rows[1:]))  # none over another
    assert {"WORKING", "NEEDS YOU", "QUEUED"} <= shown.keys() and shown["#4"][3] < box[3]
    for state, row in (("NEEDS YOU", rows[1]), ("QUEUED", rows[3])):
        name = next(r for t, r in texts_in(h, (box[0], row[1] + 8, box[2], row[3] - 8)).items() if t.startswith("find"))
        assert row[2] < name[0] and name[2] < shown[state][0]


@pytest.mark.parametrize("size", SIZES)
def test_every_running_task_is_in_the_lane_with_its_state(hud_ov, monkeypatch, size):
    h = hud_ov.hud
    three(monkeypatch, hud_ov)
    drawn(h, *size)
    box = h._layout(*size)["bottom"]
    rem = -h.px(1)
    lane = texts_in(h, (box[0], box[1], box[0] + (box[2] - box[0]) // 3, box[3] - 0.75 * rem - 40))
    assert {"EXECUTING", "3", "2/3", "NEEDS YOU", "1 done"} <= lane.keys()  # no plan: no total
    rows = sorted(lane[t][1] for t in ("2/3", "NEEDS YOU", "1 done"))
    assert abs((rows[1] - rows[0]) - (rows[2] - rows[1])) <= 1
    assert max(lane[t][3] for t in ("2/3", "NEEDS YOU", "1 done")) <= box[3] - 0.75 * rem - 40  # above the input


def test_the_row_under_the_mouse_can_be_stopped(hud_ov, monkeypatch):
    h = hud_ov.hud
    three(monkeypatch, hud_ov, task(4, "tidy", "queued"), task(5, "old", "done", finished=2))
    h.mouse = (-1, -1)
    assert "×" not in drawn(h) and not h.c.find_withtag("x_task:4")
    for n, there in ((4, True), (5, False)):  # one that's done has nothing to stop
        x, y = texts_in(h, h._layout(1920, 1080)["right"][1])[f"#{n}"][:2]
        h.mouse = (x + 5, y + 5)
        drawn(h)
        assert bool(h.c.find_withtag(f"x_task:{n}")) == there
