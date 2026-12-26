"""Toby's own cursor: where it is, and what it looks like. No window is ever shown."""

from types import SimpleNamespace

import pytest
from test_hands import CHAT, NOTES, desk  # noqa: F401  (the pretend desktop)
from test_overlay import ov  # noqa: F401

from toby import buddy, cursor, driving, shield, tasks, theme, tools, uia, widgets, winapi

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
    screen.mouse = None  # where your mouse is; None: Windows didn't say
    monkeypatch.setattr(winapi, "mouse_at", lambda: screen.mouse)
    screen.show = lambda: show(ov.cursors)
    monkeypatch.setattr(driving, "show_first", True)  # off until you want it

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


def test_no_cursor_until_you_turn_it_on(screen, side_by_side, monkeypatch):
    side_by_side[0].at = (100, 100)
    monkeypatch.setattr(driving, "show_first", False)
    screen.show()
    assert not screen.cursors.all and not screen.shown
    monkeypatch.setattr(driving, "show_first", True)
    screen.show()
    assert len(screen.cursors.all) == 2
    monkeypatch.setattr(driving, "show_first", False)  # turned off in the middle of a job: it fades
    screen.show()
    screen.later(cursor.LINGER + 1)
    assert not screen.cursors.all


def test_it_comes_from_your_mouse_and_asks_for_quick_frames_on_the_way(screen):
    screen.mouse = (0, 0)
    with driving.hands("clicking") as drive:
        drive.at = (400, 300)
        assert show(screen.cursors) is True  # on its way: the bar draws the next frame sooner
        c = screen.one()
        assert c.win.asked == "+-1+-1"  # starts at your mouse, not at the button
        screen.later(cursor.GLIDE / 2)
        x, y = c.where(screen.now)
        assert 200 < x < 400 and 150 < y < 300
        screen.now += cursor.GLIDE
        assert show(screen.cursors) is False and c.win.asked == "+399+299"


def test_the_bar_draws_faster_only_while_a_cursor_glides(ov, monkeypatch):  # noqa: F811
    waits = []
    monkeypatch.setattr(ov.root, "after", lambda ms, fn: waits.append(ms))
    for gliding in (True, False):
        monkeypatch.setattr(cursor.Cursors, "show", lambda self, private, now=gliding: now)
        ov._tick()
    assert waits == [16, 40]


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


@pytest.fixture
def side_by_side():
    """Two tasks that both have a job on the screen: the first has the keyboard."""
    jobs = [driving.Drive("typing", tasks.Task(i, text), since=since) for i, text, since in (
        (1, "write the report in Word and save it as a file", 1.0), (2, "message Mom", 0.0))]
    driving._drives.extend(jobs)
    yield jobs
    for job in jobs:
        if job in driving._drives:
            driving._drives.remove(job)


def colors(c):
    return {c.canvas.itemcget(i, "fill") for i in c.canvas.find_all()} - {theme.BG}


def test_each_task_has_its_own_name_and_color(screen, side_by_side):
    for job, spot in zip(side_by_side, ((10, 10), (300, 300))):
        job.since, job.at = 1.0, spot
    screen.show()
    one, two = screen.cursors.all[1], screen.cursors.all[2]
    assert words(one) == ["write the report in Word and…"] and words(two) == ["message Mom"]
    assert colors(one) == {theme.ACCENT} and colors(two) == {theme.TASKS[0]}


def arrows(c):
    return sum(c.canvas.type(i) == "polygon" and len(c.canvas.coords(i)) == 14 for i in c.canvas.find_all())


def test_the_others_wait_in_line_under_the_one_that_types(screen, side_by_side):
    first, second = side_by_side
    third = driving.Drive("clicking", tasks.Task(3, "export the slides"))
    driving._drives.append(third)
    side_by_side.append(third)
    screen.show()
    assert not screen.cursors.all  # nothing to line up under yet
    first.at = (100, 100)
    screen.show()
    screen.later(1)
    one, two, three = (screen.cursors.all[i] for i in (1, 2, 3))
    assert words(two) == ["message Mom · waiting"] and words(three) == ["export the slides · waiting"]
    assert [arrows(c) for c in (one, two, three)] == [1, 0, 0]
    tops = [c.where(screen.now)[1] for c in (one, two, three)]
    assert tops == [100, 100 + two.row, 100 + 2 * two.row]

    driving._drives.remove(first)  # it's done: the second one's turn
    second.since, second.at = 2.0, (500, 500)
    screen.show()
    screen.later(1)
    assert words(two) == ["message Mom"] and arrows(two) == 1 and two.where(screen.now) == (500, 500)
    assert three.where(screen.now) == (500, 500 + three.row)
    assert len(screen.shown) == 3  # the same cursors all along


def test_your_turn_shows_while_another_task_goes_on(screen, side_by_side):
    first, second = side_by_side
    first.at, first.yours, first.handed = (100, 100), "it asks for your password", True
    second.since, second.at = 2.0, (500, 500)
    screen.show()
    assert words(screen.cursors.all[1])[0].endswith(" · your turn") and words(screen.cursors.all[2]) == ["message Mom"]


def test_no_names_while_you_share_your_screen(screen, side_by_side):
    side_by_side[0].at = (100, 100)
    show(screen.cursors, True)
    assert [words(c) for c in screen.cursors.all.values()] == [["Task 1"], ["Task 2 · waiting"]]
    show(screen.cursors, False)
    assert words(screen.cursors.all[2]) == ["message Mom · waiting"]


def test_the_bar_moves_the_cursors_and_knows_when_you_share(ov, monkeypatch):  # noqa: F811
    seen = []
    monkeypatch.setattr(cursor.Cursors, "show", lambda self, private: seen.append(private))
    monkeypatch.setattr(ov.root, "after", lambda *a: None)
    for sharing in (False, True):
        shield.reset()
        monkeypatch.setattr(buddy, "sharing_screen", lambda now=sharing: now)
        ov._tick()
    assert seen == [False, True]


def test_task_colors_differ_and_go_round():
    first = [theme.task_color(n) for n in range(1, 7)]
    assert len(set(first)) == 6 and first[0] == theme.ACCENT and theme.task_color(7) == first[0]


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
        theme.use_palette("cyan")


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
        assert spots == [(60, 30)] * 2  # both letters, also with "show me first" off
        tools.bring_to_front(win)
        assert drive.at == (60, 30)  # the same window: it stays where it was
        tools.bring_to_front(tools.find_window("whatsapp"))
        assert drive.at == (900, 300)
        driving.point((5, 5, 5, 5), "nothing to point at")
        assert drive.at == (900, 300)
