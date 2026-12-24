"""Toby's own cursor: where it is, and what it looks like. No window is ever shown."""

from types import SimpleNamespace

import pytest
from test_hands import CHAT, NOTES, desk  # noqa: F401  (the pretend desktop)
from test_overlay import ov  # noqa: F401

from toby import cursor, driving, tasks, theme, tools, uia, widgets, winapi

BOX = (10, 20, 110, 40)
show = cursor.Cursors.show  # the real one: conftest swaps it


@pytest.fixture
def screen(ov, monkeypatch):  # noqa: F811
    """screen.show() is one turn of the bar's clock; screen.later(s) moves time. Windows only say they'd be shown."""
    class Hidden(widgets.tk.Toplevel):
        def deiconify(self):
            screen.shown.append(self)

        def geometry(self, new=None):
            self.asked = new

        def attributes(self, *args):
            if args[0] == "-alpha":
                self.alpha = args[1]

    screen = SimpleNamespace(now=1000.0, shown=[], through=[], cursors=ov.cursors)
    monkeypatch.setattr(widgets.tk, "Toplevel", Hidden)
    monkeypatch.setattr(winapi, "click_through", screen.through.append)
    monkeypatch.setattr(cursor, "time", SimpleNamespace(time=lambda: screen.now))
    screen.show = lambda: show(ov.cursors)

    def later(seconds):
        screen.now += seconds
        screen.show()

    screen.later = later
    screen.one = lambda: next(iter(ov.cursors.all.values()))
    return screen


def words(c):
    return [c.canvas.itemcget(i, "text") for i in c.canvas.find_all() if c.canvas.type(i) == "text"]


def test_it_glides_there_and_fades_when_the_job_is_over(screen):
    with driving.hands("typing") as drive:
        screen.show()
        assert not screen.shown  # nowhere yet
        drive.at = (-100, 50)  # on a screen to the left
        screen.show()
        c = screen.one()
        assert c.win.asked == "+-101+49" and c.win.alpha == 0 and words(c) == ["Toby"]
        screen.later(1)
        assert c.win.alpha == 1
        drive.at = (100, 250)
        screen.show()
        screen.later(cursor.GLIDE / 2)
        x, y = c.where(screen.now)
        assert 0 < x < 100 and 150 < y < 250  # more than halfway already
        screen.later(cursor.GLIDE)
        assert c.win.asked == "+99+249"
    assert cursor.GLIDE < driving.POINT  # it's there before Toby presses
    screen.show()
    screen.later(cursor.LINGER - 0.1)
    assert c.win.alpha == 1
    screen.later(0.3)
    assert 0 < c.win.alpha < 1
    screen.later(1)
    assert not screen.cursors.all and not c.win.winfo_exists()
    assert len(screen.shown) == len(screen.through) == 1 and all(screen.through)  # clicks go through it


def test_the_next_step_of_a_task_goes_on_with_the_same_cursor(screen):
    tasks._local.task = tasks.Task(1, "x")
    try:
        for spot in ((10, 10), (500, 500)):
            with driving.hands("clicking") as drive:
                drive.at = spot
                screen.show()
            screen.later(1)
    finally:
        tasks._local.task = None
    assert len(screen.shown) == 1 and screen.one().win.asked == "+499+499"


def test_it_fits_in_its_window_and_wears_your_color(screen):
    with driving.hands("typing") as drive:
        drive.at = (0, 0)
        screen.show()
        c = screen.one()
        x1, y1, x2, y2 = c.canvas.bbox("all")
        assert x1 >= -1 and y1 >= -1 and x2 <= int(c.canvas["width"]) + 1 and y2 <= int(c.canvas["height"]) + 1
        theme.use_palette("amber")
        screen.show()
        assert c.canvas.itemcget(1, "fill") != theme.ACCENT  # the old arrow is gone
        assert theme.ACCENT in [c.canvas.itemcget(i, "fill") for i in c.canvas.find_all()]


def test_your_own_mouse_is_never_moved():
    for name in ("cursor", "driving", "widgets", "winapi", "tools"):
        with open(f"{cursor.__file__[:-9]}{name}.py", encoding="utf-8") as f:
            assert "SetCursorPos" not in f.read()


def test_first_the_window_then_the_box(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(winapi, "place", lambda hwnd: {NOTES: (0, 0, 800, 600), CHAT: (800, 0, 1000, 600)}[hwnd])
    monkeypatch.setattr(uia, "cursor", lambda: uia.Field("Text editor", None, False, False, rect=BOX))
    spots, win = [], tools.find_window("notepad")
    desk.on_type = lambda: spots.append(driving.now().at)
    with driving.hands("typing") as drive:
        tools.bring_to_front(win)
        assert drive.at == (400, 300)
        tools.type_text(win, "hi")
        assert spots == [(60, 30)]  # also with "show me first" off
        tools.bring_to_front(win)
        assert drive.at == (60, 30)  # the same window: it stays where it was
        tools.bring_to_front(tools.find_window("whatsapp"))
        assert drive.at == (900, 300)
        driving.point((5, 5, 5, 5), "nothing to point at")
        assert drive.at == (900, 300)
