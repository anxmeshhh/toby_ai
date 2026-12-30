"""The canvas that only touches what changed (U6.7): it must show exactly what a fresh drawing shows."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import datetime
import random
import time

import pytest
from test_live_cards import planned
from test_overlay import hud_ov, ov, task  # noqa: F401  (hud_ov, ov: fixtures)

from toby import hud
from toby.canvas import LiveCanvas

NOW = 1_800_000_000.0


def everything(c):
    """All there is on the canvas, from the lowest to the highest: kind, place and every option. The menu and the
    beetle, which are drawn apart from the rest and overlap nothing, come first."""
    found = [(c.type(i), c.coords(i), {k: v[-1] for k, v in c.itemconfigure(i).items()}) for i in c.find_all()]
    return sorted(found, key=lambda item: "live" in item[2]["tags"].split())


def moments():
    """Tasks that start, ask, fail, end and wait in line, and where the mouse is."""
    def asks():
        a = planned("done", "running", "next")
        a.status = "waiting"
        return a

    def queue(n):
        return [task(i, f"job {i}", "queued") for i in range(20, 20 + n)]

    yield [], (-1, -1)
    yield [planned("running", "next")], (-1, -1)
    yield [planned("done", "running", "next"), task(2, "tidy the downloads folder"), task(3, "sort the photos")], (1500, 480)
    yield [asks(), task(2, "tidy the downloads folder", "paused"), *queue(2)], (600, 430)
    yield [planned("done", "failed", "next"), task(2, "tidy the downloads folder", "done", finished=3), *queue(30)], (960, 463)
    yield [task(2, "tidy the downloads folder", "failed", finished=3)], (1500, 480)
    yield [], (-1, -1)


@pytest.mark.parametrize("page", hud.PAGE_KEYS + ["mini"])
def test_it_shows_the_same_as_a_fresh_drawing(hud_ov, monkeypatch, page):
    h = hud_ov.hud
    clock = [NOW]
    monkeypatch.setattr(time, "time", lambda: clock[0])
    monkeypatch.setattr(random, "choice", lambda letters: letters[0])

    class Clock(datetime.datetime):  # else the clock on screen may turn a minute between the two drawings
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(clock[0], tz)

    monkeypatch.setattr(datetime, "datetime", Clock)
    monkeypatch.setattr(h.win, "after", lambda *a: None)
    h.data = {**h.data, "at": NOW} if "at" in h.data else h.data

    story = list(moments())

    def film(fresh):
        h.mini, h.page = page == "mini", "overview" if page == "mini" else page
        w, high = (hud.MINI_W, h._mini_height()) if h.mini else (1920, 1080)
        h.size, h.phase, h.card_y, h.card_slots, h.scrambles, h.row_y = (w, high, h.mini, h.page), 1.0, {}, {}, {}, {}
        h.card_screen, h.card_time, h.beetle = (0, 0), 0.0, None
        h.c.delete("all")
        h._static_mini(w, high) if h.mini else h._static(w, high)
        shots = []
        for n, (tasks, mouse) in enumerate(story):
            hud_ov.runner.tasks, h.mouse = tasks, mouse
            for step in range(2):
                clock[0] = NOW + n + step / 10
                for t in tasks:  # made a moment ago, on this clock
                    t.created = t.started and clock[0] - 60
                    t.started, t.finished = t.started and clock[0] - 60, t.finished and clock[0] - 3
                if fresh:
                    h.c.delete("live")
                else:
                    h.c.begin()
                (h._live_mini if h.mini else h._live)(w, high, n + step / 10, 0.1)
                if not fresh:
                    h.c.end()
                shots.append(everything(h.c))
        return shots

    kept, drawn_new = film(fresh=False), film(fresh=True)
    for n, (a, b) in enumerate(zip(kept, drawn_new)):
        assert len(a) == len(b), n
        for x, y in zip(a, b):
            assert x == y, n


def test_a_quiet_screen_draws_only_the_core_until_something_happens(hud_ov, monkeypatch):
    h, clock, whole = hud_ov.hud, [NOW], []
    monkeypatch.setattr(time, "time", lambda: clock[0])
    monkeypatch.setattr(h.win, "after", lambda *a: None)
    real = h._live
    monkeypatch.setattr(h, "_live", lambda *a: (whole.append(clock[0]), real(*a)))
    h.opened, h.mouse, h.moved, h.cards, hud_ov.runner.tasks = NOW - 60, (-1, -1), ((-1, -1), 0.0), {}, []

    def drawn_whole(after):
        whole.clear()
        clock[0] += after
        h._draw()
        return bool(whole)

    drawn_whole(1)
    assert not drawn_whole(0.05) and drawn_whole(0.3)  # four times a second, for the clock and the readings
    assert not drawn_whole(0.05)
    h.cards["x"] = hud.Card("x", "alert", "You're offline", ["No internet"], born=clock[0])
    assert drawn_whole(0.05)  # it doesn't have to wait
    h.cards.clear()
    drawn_whole(0.3)
    hud_ov.runner.tasks = [task(1, "tidy the downloads folder", "queued")]
    assert drawn_whole(0.05)
    hud_ov.runner.tasks = []
    drawn_whole(0.3)
    entry = {"asked": NOW, "question": "Delete it?", "tool": "", "args": {}, "task": "", "shown": True, "of": None}
    monkeypatch.setattr(hud_ov, "confirm_waiting", [entry])
    hud_ov.pending_confirm = (None, {}, None)
    asked = drawn_whole(0.05)
    hud_ov.pending_confirm = None
    assert asked


def test_after_a_failed_frame_the_next_one_is_drawn_as_a_whole(hud_ov, monkeypatch):
    h = hud_ov.hud
    monkeypatch.setattr(h.win, "after", lambda *a: None)
    monkeypatch.setattr(h, "_lively", lambda now: False)  # nothing happens: then most frames draw only the core
    h._draw()
    real = h._live
    monkeypatch.setattr(h, "_live", lambda *a: (h.c.create_text(0, 0, text="half", tags="live"), 1 / 0))
    h.whole = 0.0
    with pytest.raises(ZeroDivisionError):
        h._frame()
    monkeypatch.setattr(h, "_live", real)
    h._frame()
    words = [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    assert h.c.at is None and "half" not in words and h.whole


@pytest.fixture
def c(ov):
    canvas = LiveCanvas(ov.root)
    yield canvas
    canvas.destroy()


def frame(c, *items):
    """Draw these lines of text; returns their ids."""
    c.begin()
    ids = [c.create_text(10, 20 * n, text=text, tags=("live", "words")) if text != "box" else
           c.create_rectangle(0, 0, 9, 9, tags="live") for n, text in enumerate(items)]
    c.end()
    return ids


def test_what_stays_the_same_is_not_touched(c, monkeypatch):
    first = frame(c, "a", "b", "c")
    calls = []
    for name in ("coords", "itemconfigure", "delete"):
        monkeypatch.setattr(hud.tk.Canvas, name, lambda self, *a, name=name, **kw: calls.append((name, a[0])))
    assert frame(c, "a", "b", "c") == first and calls == []
    assert frame(c, "a", "B", "c") == first and calls == [("itemconfigure", first[1])]


def test_another_kind_of_item_keeps_its_place_in_the_pile(c):
    frame(c, "a", "b", "c")
    frame(c, "a", "box", "c")
    assert [c.type(i) for i in c.find_all()] == ["text", "rectangle", "text"]
    frame(c, "a")
    assert len(c.find_all()) == 1


def test_items_keep_their_order_when_words_with_a_box_under_them_go(c):
    c.begin()
    c.create_line(0, 0, 9, 9, tags="live")
    words = c.create_text(0, 0, text="a", tags="live")
    c.tag_lower(c.create_rectangle(0, 0, 9, 9, tags="live"), words)
    c.end()
    c.begin()
    made = [c.create_oval(n, 0, 9, 9, tags="live") for n in range(4)]
    c.end()
    assert list(c.find_all()) == made


def test_a_box_under_its_words_comes_back_up_when_it_is_something_else(c):
    def draw(under, color):
        c.begin()
        words = c.create_text(0, 0, text="a", tags="live")
        box = c.create_rectangle(0, 0, 9, 9, fill=color, tags="live")
        if under:
            c.tag_lower(box, words)
        c.end()
        return [c.type(i) for i in c.find_all()]

    assert draw(True, "red") == draw(True, "red") == draw(True, "blue") == ["rectangle", "text"]
    assert draw(False, "green") == ["text", "rectangle"]


def test_a_changed_width_does_not_stay_on_other_words(c):
    a, = frame(c, "a long line")
    c.itemconfigure(a, width=50)
    c.bbox(a)
    frame(c, "other")
    assert c.itemcget(a, "width") == "0" and c.bbox(a) == hud.tk.Canvas.bbox(c, a)


def test_one_part_can_be_drawn_alone(c):
    def words(*texts):
        return lambda: [c.create_text(0, 0, text=t, tags="live") for t in texts]

    c.begin()
    words("before")()
    c.alone(words("core", "ring"))
    words("after")()
    c.end()

    def shown():
        return [c.itemcget(i, "text") for i in c.find_all()]

    assert c.again(words("CORE", "RING")) and shown() == ["before", "CORE", "RING", "after"]
    assert not c.again(words("core"))  # it has fewer items now: a whole frame must follow
    c.delete("all")
    assert not c.again(words("core", "ring")) and shown() == []
