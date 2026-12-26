"""The steps and progress inside a task's live card on the main screen."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import pytest
from test_overlay import drawn, hud_ov, ov, task  # noqa: F401  (hud_ov, ov: fixtures)

from toby import hud_pages, plans, steps

LONG = "copying the invoices from the last three months into one big sheet"


def planned(*statuses):
    t = task(1, "sum up my mail")
    t.plan = plans.Plan([plans.Step("x", {}, f"step {i}", [], s) for i, s in enumerate(statuses, 1)])
    return t


def test_steps_so_far_keep_the_one_that_failed(hud_ov):
    t = task(1, "tidy")
    t.steps = [["saving", False, "the disk is full"]] + [[f"move {n}", True, ""] for n in range(9)] + [["closing", None]]
    assert hud_pages.live_rows(t, 3) == [("failed", "saving", "the disk is full"), ("done", "move 8", ""), ("running", "closing", "")]
    t.steps = [["closing spotify", False, steps.SAID_NO]]
    assert hud_pages.live_rows(t, 3)[0][0] == "skipped"  # your no is not a problem


def test_a_plan_shows_the_steps_around_the_one_running():
    rows = hud_pages.live_rows(planned("done", "done", "done", "running", "next", "next"), 3)
    assert rows == [("done", "step 3", ""), ("running", "step 4", ""), ("next", "step 5", "")]
    t = planned("failed", "done", "done", "running", "next")
    t.steps = [["step 1", False, "no internet"]]
    rows = hud_pages.live_rows(t, 3)
    assert rows[0] == ("failed", "step 1", "no internet") and ("running", "step 4", "") in rows


@pytest.mark.parametrize("size", [(1280, 720), (1366, 768), (1920, 1080), (2560, 1440)])
def test_everything_stays_inside_the_card(hud_ov, monkeypatch, size):
    h, a, b, c = hud_ov.hud, planned("done", "failed", "running", "next", "next", "next"), task(2, LONG, "waiting"), task(3, "tidy")
    for s in a.plan.steps:
        s.what = LONG
    b.steps = [[LONG, False, "the disk is full"], ["send it", False, "no internet"]] + [[LONG, True, ""]] * 8 + [[LONG, None]]
    monkeypatch.setattr(hud_ov.runner, "tasks", [a, b, c])
    words = drawn(h, *size)
    assert {hud_pages.MARKS["running"], hud_pages.MARKS["failed"], "Thinking…"} <= words.keys()
    if size[0] >= 1920:  # smaller cards have two lines: what didn't work, and what's running
        assert hud_pages.MARKS["done"] in words and "no internet" in words
    for x1, y1, x2, y2 in h.card_places(h._layout(*size), h.card_slots.values()).values():
        inside = [h.c.bbox(i) for i in h.c.find_overlapping(x1 + 2, y1 + 2, x2 - 2, y2 - 2) if h.c.type(i) == "text"]
        assert len(inside) >= 4 and all(x1 < r[0] and r[2] < x2 and y1 < r[1] and r[3] < y2 for r in inside)
        foot = y2 - 30  # the buttons and the count share that line
        rows = sorted((r for r in inside if r[0] > x1 + 20 and r[1] < foot), key=lambda r: r[1])
        assert all(p[3] <= q[1] + 6 for p, q in zip(rows, rows[1:]) if q[1] > p[1])  # no line over another


def test_progress_never_makes_up_a_total(hud_ov, monkeypatch):
    a, b, c = planned("done", "done", "failed", "running", "next", "skipped"), task(2, "tidy"), planned("skipped")
    c.id = 3
    b.steps = [["x", True, ""], ["y", False, "no"], ["z", None]]
    assert hud_pages.progress(a) == (2, 5) and hud_pages.progress(b) == (1, 0)
    assert (hud_pages.at_step(a), hud_pages.at_step(b), hud_pages.at_step(c)) == ("4/5", "1 done", "")
    assert hud_pages.at_step(planned("next", "next")) == "" and hud_pages.at_step(planned("done", "done")) == "2/2"
    assert hud_pages.progress(c) == (0, 0)  # nothing left to do: no bar, and no crash
    monkeypatch.setattr(hud_ov.runner, "tasks", [a, b, c])
    assert {"#1 WORKING 4/5", "#2 WORKING 1 done"} <= drawn(hud_ov.hud).keys()


def test_a_finished_small_card_says_why(hud_ov, monkeypatch):
    t = task(1, LONG, "failed", finished=1)
    t.steps = [["open it", True, ""], ["send it", False, "offline"]]
    monkeypatch.setattr(hud_ov.runner, "tasks", [t])
    assert {"send it", "offline"} <= drawn(hud_ov.hud, 1280, 720).keys()


@pytest.mark.parametrize("size", [(1280, 720), (1366, 768), (1920, 1080)])
def test_pause_and_stop_on_the_card(hud_ov, monkeypatch, size):
    h, clicks = hud_ov.hud, {}
    a, b, c = planned("done", "running", "next"), task(2, LONG, "waiting"), task(3, LONG, "done", finished=1)
    a.text = LONG
    monkeypatch.setattr(hud_ov.runner, "tasks", [a, b, c])
    monkeypatch.setattr(h, "_bind_once", clicks.__setitem__)
    words = drawn(h, *size)
    assert {t for t in clicks if t.startswith("card_")} == {"card_PAUSE:1", "card_STOP:1", "card_STOP:2"}
    assert hud_pages.MARKS["running"] in words  # on the smallest card too
    x1, y1, x2, y2 = h.card_places(h._layout(*size), h.card_slots.values())[h.card_slots[1]]
    pause, stop = h.c.bbox("card_PAUSE:1"), h.c.bbox("card_STOP:1")
    assert x1 < pause[0] and pause[2] < stop[0] and stop[2] < x2 and stop[3] < y2
    clicks["card_PAUSE:1"]()
    assert not a.resume.is_set() and "PAUSING" in drawn(h, *size)
    clicks["card_RESUME:1"]()
    clicks["card_STOP:1"]()
    clicks["card_STOP:2"]()
    assert a.resume.is_set() and a.cancelled.is_set() and b.cancelled.is_set()
    assert "STOPPING" in drawn(h, *size) and not h.c.find_withtag("card_STOP:1")


def test_a_task_you_stopped_has_nothing_running(hud_ov, monkeypatch):
    t = task(1, "tidy", "cancelled", finished=1)
    t.steps = [["closing", None]]
    monkeypatch.setattr(hud_ov.runner, "tasks", [t])
    words = drawn(hud_ov.hud)
    assert "closing" in words and hud_pages.MARKS["running"] not in words
