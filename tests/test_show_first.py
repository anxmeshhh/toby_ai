"""Show me first (E9): what Toby is about to use is outlined, and there's time to say stop."""

import pytest
from test_driving import quiet_bar  # noqa: F401
from test_hands import CHAT, NOTES, desk, toby  # noqa: F401  (the pretend desktop)
from test_overlay import ov, texts  # noqa: F401

from toby import config, driving, tools, uia, widgets, winapi

BOX, EXPORT = (10, 20, 110, 40), uia.Control("Export", "Button", (5, 5, 50, 20), None)


@pytest.fixture
def pointed(monkeypatch):
    """What was outlined, in order. pointed.then() runs while the outline is up."""
    class Pointed(list):
        then = staticmethod(lambda: None)

    seen = Pointed()

    def wait(self, seconds):
        seen.append(driving.now().aim)
        seen.then()

    monkeypatch.setattr(driving, "show_first", True)
    monkeypatch.setattr(driving, "Drive", lambda what, task, real=driving.Drive: real(what, task, stopped=Stopped(wait)))
    return seen


class Stopped:
    """An Event whose wait() is the test's."""

    def __init__(self, wait):
        self.on, self._wait = False, wait

    def set(self):
        self.on = True

    def is_set(self):
        return self.on

    def wait(self, seconds):
        self._wait(self, seconds)


@pytest.fixture
def box(monkeypatch):
    now = {"box": uia.Field("Text editor", None, False, False, rect=BOX)}
    monkeypatch.setattr(uia, "cursor", lambda: now["box"])
    return now


def test_the_box_is_outlined_before_typing(desk, pointed, box):  # noqa: F811
    pointed.then = lambda: pointed.append(desk.got[NOTES])
    tools.type_text(tools.find_window("notepad"), "hi")
    assert pointed == [BOX, ""] and desk.got[NOTES] == "hi"


@pytest.mark.parametrize("meanwhile, says", [
    (lambda d, box: driving.stop(), "you stopped me; I typed nothing"),
    (lambda d, box: setattr(d, "front", CHAT), "isn't the window in front"),
    (lambda d, box: box.update(box=uia.Field("Search", "", False, False, rect=BOX)), "cursor moved"),
    (lambda d, box: box.update(box=uia.Field("Text editor", None, True, False, rect=BOX)), "password box")])
def test_nothing_is_typed_if_you_step_in(desk, pointed, box, meanwhile, says):  # noqa: F811
    pointed.then = lambda: meanwhile(desk, box)
    with pytest.raises(tools.ToolError, match=says):
        tools.type_text(tools.find_window("notepad"), "hi")
    assert not any(desk.got.values())


@pytest.mark.parametrize("meanwhile, says", [
    (lambda d: None, ""), (lambda d: driving.stop(), "you stopped me; I didn't press “Export”"),
    (lambda d: setattr(d, "front", CHAT), "so I didn't press “Export”")])
def test_a_button_is_outlined_before_it_is_pressed(desk, pointed, monkeypatch, meanwhile, says):  # noqa: F811
    pressed = []
    monkeypatch.setattr(uia, "press", lambda control: pressed.append(control.name) or "pressed")
    monkeypatch.setattr(winapi, "family", lambda hwnd: [hwnd])
    desk.front, pointed.then = NOTES, lambda: meanwhile(desk)
    win = tools.find_window("notepad")
    with driving.hands("clicking"):
        if says:
            with pytest.raises(tools.ToolError, match=says):
                tools.press_button(win, EXPORT)
        else:
            tools.press_button(win, EXPORT)
    assert pointed == [EXPORT.rect] and pressed == ([] if says else ["Export"])


def test_no_wait_when_there_is_nothing_to_show(pointed, monkeypatch):
    assert not driving.point(BOX, "typing")  # nobody is driving
    with driving.hands("typing"):
        assert not driving.point(None, "typing") and not driving.point((5, 5, 5, 5), "typing")
        monkeypatch.setattr(driving, "show_first", False)  # no bar to draw it
        assert not driving.point(BOX, "typing")
    assert not pointed


def test_the_bar_draws_it_only_while_it_matters(ov, quiet_bar, monkeypatch):  # noqa: F811
    drawn = []
    monkeypatch.setattr(ov.outline, "show", drawn.append)
    with driving.hands("typing") as drive:
        drive.aim = BOX
        ov._show_driving()
        drive.aim = None
        ov._show_driving()
    ov._show_driving()
    assert drawn == [BOX, None, None]


def test_the_outline_lets_clicks_through(ov, monkeypatch):  # noqa: F811
    through, shown = [], []

    class Hidden(widgets.tk.Toplevel):  # never on the real screen
        def deiconify(self):
            shown.append(self.geometry())

        def geometry(self, new=None):
            if new:
                self.asked = new
            return self.asked

    monkeypatch.setattr(widgets.tk, "Toplevel", Hidden)
    monkeypatch.setattr(winapi, "click_through", through.append)
    ov.outline.show(None)
    ov.outline.show((-100, 20, 0, 40))  # on a screen to the left
    ov.outline.show((-100, 20, 0, 40))
    assert shown == ["114x34+-107+13"] and len(through) == 1 and through[0]
    ov.outline.show(None)
    assert ov.outline.win.state() == "withdrawn"


def test_the_bar_says_what_is_next(ov, quiet_bar, monkeypatch):  # noqa: F811
    monkeypatch.setattr(driving, "POINT", 0)
    monkeypatch.setattr(ov.outline, "show", lambda rect: None)
    with driving.hands("clicking in Notepad"):
        ov._show_driving()
        assert ov.drive_step.cget("text") == "clicking in Notepad"
        driving.point(BOX, "pressing “Export”")
        ov._show_driving()
        assert ov.drive_step.cget("text") == "pressing “Export”"


def test_it_is_off_until_you_turn_it_on(ov, monkeypatch):  # noqa: F811
    saved = []
    monkeypatch.setattr(ov, "_save_settings", lambda: saved.append(ov.cfg["show_first"]))
    assert not driving.show_first and not config.DEFAULTS["show_first"]
    ov._show_settings()
    assert "Show me first" in texts(ov) and "no cursor, no outline" in texts(ov)
    ov._toggle_show_first()
    assert saved == [True] and driving.show_first
    ov._show_settings()
    assert "Toby's cursor and an outline" in texts(ov)
    ov._toggle_show_first()
    assert saved == [True, False] and not driving.show_first


# ---- turned off, there's still a moment before something is sent (MN2.8) ------------------

@pytest.fixture
def paused(monkeypatch):
    """How often Toby gave you a last moment. paused.then() runs during it."""
    class Paused(list):
        then = staticmethod(lambda: None)

    seen = Paused()
    monkeypatch.setattr(driving, "last_moment", lambda: seen.append("a moment") or seen.then())
    return seen


@pytest.mark.parametrize("name, moments", [("Export", 0), ("Send", 1), ("Delete", 1), ("भेजें", 1)])
def test_a_moment_before_a_button_that_is_final(desk, paused, monkeypatch, name, moments):  # noqa: F811
    pressed = []
    monkeypatch.setattr(uia, "press", lambda control: pressed.append(control.name) or "pressed")
    desk.front = NOTES
    with driving.hands("clicking"):
        tools.press_button(tools.find_window("notepad"), EXPORT._replace(name=name))
    assert len(paused) == moments and pressed == [name]


@pytest.mark.parametrize("window", ["whatsapp", "notepad"])
def test_stop_in_the_last_moment_sends_nothing(desk, toby, paused, window):  # noqa: F811
    paused.then = driving.stop
    assert "stopped" in toby.run_tool("type_into", {"window": window, "text": "hi", "press_enter": True})
    assert len(paused) == 1 and "<enter>" not in "".join(desk.got.values()) and "hi" in desk.got.values()


def test_no_moment_before_typing_that_sends_nothing(desk, toby, paused):  # noqa: F811
    toby.run_tool("type_into", {"window": "notepad", "text": "hi"})
    assert not paused and desk.got[NOTES] == "hi"
