"""Windows' "Animation effects" are off: everything shows, and nothing moves by itself. The setting is pretend."""

import ctypes
import time

import pytest
from test_cursor import screen  # noqa: F401  (a fixture)
from test_hands import desk  # noqa: F401
from test_overlay import hud_ov, ov, stub_window_manager  # noqa: F401  (ov, hud_ov: fixtures)

from toby import bug, driving, tasks, ui, winapi

ASK = winapi.less_motion  # conftest.py replaces it

MOODS = ["idle", "thinking", "working", "talking", "happy", "done", "error", "listening", "sleeping", "watching", "asking", "worried", "dozing"]


@pytest.fixture
def less(monkeypatch):
    monkeypatch.setattr(winapi, "less_motion", lambda: True)


@pytest.mark.parametrize("works, on, wanted", [(1, 0, True), (1, 1, False), (0, 0, False)])
def test_it_asks_windows(monkeypatch, works, on, wanted):
    class User32:
        def SystemParametersInfoW(self, what, _, answer, __):  # noqa: N802
            assert what == 0x1042
            ctypes.cast(answer, ctypes.POINTER(ctypes.c_int))[0] = on
            return works

    monkeypatch.setattr(winapi, "user32", User32())
    assert ASK() is wanted


def test_each_mood_has_its_own_picture():
    pictures = {mood: tuple(bug.still(mood)) for mood in MOODS}
    assert len(set(pictures.values())) == len(MOODS)
    assert bug.still("listening", 0.5) != bug.still("listening", 0.2)  # still says that he hears you
    assert bug.still("listening", 0.5) == bug.still("listening", 1.0)  # without hopping


def shapes(h):
    """All that is drawn, without the words: a clock may go on."""
    h.whole = 0.0  # a whole frame, not only the core
    h._frame()
    return [(h.c.type(i), h.c.coords(i), h.c.itemcget(i, "fill")) for i in h.c.find_all() if h.c.type(i) not in ("text", "window")]


@pytest.mark.parametrize("moves", [True, False])
def test_the_main_screen(hud_ov, monkeypatch, moves):  # noqa: F811
    monkeypatch.setattr(winapi, "less_motion", lambda: not moves)
    h = hud_ov.hud
    h.data.update(bat=80.0, plugged=True)
    h.opened -= 5
    task = tasks.Task(1, "write a report", status="running", started=time.time() - 5)
    hud_ov.runner.tasks.append(task)
    h.shown = {key: h.data[key] for key in h.shown}
    first = shapes(h)
    time.sleep(0.3)
    assert (shapes(h) != first) is moves
    h.close()
    h._frame()
    assert h.alive is moves  # no fading out
    task.status = "done"


def test_the_bar(ov, less):  # noqa: F811
    ov._say("Here is a long answer, all of it at once.", speak=False)
    assert ov.typing is None
    ov._fade(0.5)
    assert float(ov.root.attributes("-alpha")) == pytest.approx(0.5, abs=0.01)
    ov._fade(0.0)
    assert float(ov.root.attributes("-alpha")) == 0


def test_his_cursor_is_there_at_once_and_gone_at_once(screen, less):  # noqa: F811
    screen.mouse = (500, 500)
    with driving.hands("typing") as drive:
        drive.at = (100, 50)
        screen.show()
        c = screen.one()
        assert c.where(screen.now) == (100, 50) and c.win.alpha == 1 and not c.moving(screen.now)
    screen.later(1)
    assert c.win.alpha == 1  # it stays for the next step, as always
    screen.later(3.1)
    assert not screen.cursors.all


def test_the_terminal(less, monkeypatch):
    scene = ui.Scene("thinking")
    scene.rows.append({"label": "settings", "status": None, "detail": ""})

    def drawn():
        with ui.console.capture() as said:
            ui.console.print(scene)
        return said.get()

    first = drawn()
    scene.since -= 0.7
    assert drawn() == first and "settings" in first
