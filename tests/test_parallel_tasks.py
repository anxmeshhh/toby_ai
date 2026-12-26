"""Tasks side by side on the main screen: the roster and the lanes (U6)."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import math

import pytest
from test_live_cards import planned
from test_overlay import drawn, hud_ov, ov, task  # noqa: F401  (hud_ov, ov: fixtures)

from toby import theme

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


@pytest.mark.parametrize("size", SIZES)
def test_a_card_has_a_bar_piece_for_each_step_and_real_buttons(hud_ov, monkeypatch, size):
    h = hud_ov.hud
    a, b, c = three(monkeypatch, hud_ov)
    a.plan.steps[0].what = LONG
    drawn(h, *size)
    places = {n: h.card_places(h._layout(*size), h.card_slots.values())[slot] for n, slot in h.card_slots.items()}

    def pieces(n):
        """Colors of the bar on that card, left to right."""
        x1, y1, x2, y2 = places[n]
        found = [i for i in h.c.find_enclosed(x1, y1, x2, y2) if h.c.type(i) == "rectangle" and h.c.bbox(i)[3] - h.c.bbox(i)[1] <= 7]
        return [h.c.itemcget(i, "fill") for i in sorted(found, key=lambda i: h.c.bbox(i)[0])]

    assert len(pieces(1)) == 3 and pieces(1)[0] == theme.MINT and pieces(1)[2] == theme.LINE
    assert pieces(2) == pieces(3) == []  # no plan: nobody knows how many steps there will be
    assert "#2 NEEDS YOU" in texts_in(h, places[2]) and "#3 WORKING 1 DONE" in texts_in(h, places[3])
    pause, stop, only = (h.c.bbox(f"card_{t}") for t in ("PAUSE:1", "STOP:1", "STOP:2"))
    assert pause[3] - pause[1] >= 24 and pause[2] < stop[0] and pause[2] - pause[0] == pytest.approx(stop[2] - stop[0], abs=2)
    assert only[2] - only[0] > 1.8 * (stop[2] - stop[0])  # by itself it's as wide as the card
    x1, _, x2, y2 = places[1]
    assert x1 < pause[0] and stop[2] < x2 and stop[3] < y2


@pytest.mark.parametrize("size", SIZES)
def test_every_card_is_tied_to_the_core_in_its_own_color(hud_ov, monkeypatch, size):
    h = hud_ov.hud
    three(monkeypatch, hud_ov)
    drawn(h, *size)
    L = h._layout(*size)
    for n, slot in h.card_slots.items():
        x1, y1, x2, y2 = h.card_places(L, h.card_slots.values())[slot]
        line = next(i for i in h.c.find_withtag(f"tie:{n}") if h.c.type(i) == "line")
        ax, ay, _, _, bx, by = h.c.coords(line)
        assert ax == (x1 if slot == 1 else x2) and y1 < ay < y2
        assert math.hypot(bx - L["cx"], by - L["cy"]) == pytest.approx(L["R"] * 1.22, abs=1)
        inks = {h.c.itemcget(i, "fill") for i in h.c.find_withtag(f"tie:{n}")}
        assert (theme.AMBER if n == 2 else theme.ACCENT) in inks


def test_the_numbers_circle_the_core(hud_ov, monkeypatch):
    h = hud_ov.hud
    three(monkeypatch, hud_ov, task(4, "tidy", "queued"))
    drawn(h)
    cx, cy, R = h.core_at

    def where(t):
        h.c.delete("live")
        h._live(1920, 1080, t, 0.0)
        out = {}
        for n in (1, 2, 3):
            item = next(i for i in h.c.find_withtag(f"mark:{n}") if h.c.type(i) == "text")
            assert h.c.itemcget(item, "text") == f"#{n}"
            x1, y1, x2, y2 = h.c.bbox(*h.c.find_withtag(f"mark:{n}"))
            assert abs(math.hypot((x1 + x2) / 2 - cx, (y1 + y2) / 2 - cy) - R * 1.04) < 20
            out[n] = x1, y1
        return out

    first = where(1.0)
    assert all(first[n] != there for n, there in where(4.0).items())
    assert not h.c.find_withtag("mark:4")  # it hasn't started


@pytest.mark.parametrize("size", SIZES)
def test_what_waits_is_in_line_and_the_rest_is_counted(hud_ov, monkeypatch, size):
    h = hud_ov.hud
    waiting = [task(n, f"job {n}", "queued") for n in range(4, 24)]
    for t in waiting:
        t.started = 0.0
    three(monkeypatch, hud_ov, *waiting)
    drawn(h, *size)
    L = h._layout(*size)
    rem, box = L["rem"], L["bottom"]
    third = (box[2] - box[0]) // 3
    lane = texts_in(h, (box[0] + third + 5, box[1] + 3 * rem, box[0] + 2 * third - 5, box[3] - 0.75 * rem - 45))
    for shown, total, right, bottom in ((lane, 20, box[0] + 2 * third + rem, box[3] - 0.75 * rem - 40),
                                        (texts_in(h, L["right"][1]), 23, L["right"][1][2], L["right"][1][3])):
        more = next(t for t in shown if t.startswith("and "))
        rows = [t for t in shown if t.startswith("job ")] if shown is lane else [t for t in shown if t.startswith("#")]
        assert len(rows) >= 2 and int(more.split()[1]) == total - len(rows)  # nobody is forgotten
        assert shown[more][2] < right and shown[more][3] <= bottom + 2
    assert {"1", "2", "job 4", "job 5", "NEXT"} <= lane.keys()
    assert h.c.tag_bind("more_IN QUEUE") and h.c.tag_bind("more_roster")


def test_nothing_more_when_everything_fits(hud_ov, monkeypatch):
    three(monkeypatch, hud_ov, task(4, "tidy", "queued"), task(5, "look up a train", "queued"))
    assert not [t for t in drawn(hud_ov.hud) if t.startswith("and ")]


def test_cards_are_in_place_at_once_on_another_screen_size(hud_ov, monkeypatch):
    h = hud_ov.hud
    three(monkeypatch, hud_ov)
    drawn(h, 1920, 1080)
    drawn(h, 1280, 720)
    places = h.card_places(h._layout(1280, 720), h.card_slots.values())
    there = {n: places[slot][1] for n, slot in h.card_slots.items()}
    assert h.card_y == there  # none slides across Ask Toby
    h.card_y[1] += 100
    h.card_time -= 1  # a slow frame: a second went by
    drawn(h, 1280, 720)
    assert h.card_y == pytest.approx(there, abs=1)
