"""When Toby may speak up unasked. The windows and the keyboard are fakes (see conftest)."""

import pytest
from test_overlay import ov, texts  # noqa: F401  (ov is a fixture)

from toby import buddy, winapi


@pytest.fixture
def desk(monkeypatch):
    """A pretend desktop: set what's in front, how long you've been idle, and which windows are open."""
    class Desk:
        front, idle, names = None, 999.0, []

        def use(self, exe, idle=0.0, full_screen=False, hwnd=1):
            self.front, self.idle = winapi.Front(hwnd, exe, full_screen), idle

    d = Desk()
    monkeypatch.setattr(winapi, "front_window", lambda: d.front)
    monkeypatch.setattr(winapi, "idle_seconds", lambda: d.idle)
    monkeypatch.setattr(winapi, "window_names", lambda: d.names)
    return d


@pytest.fixture
def shown():
    out = []
    buddy.start(lambda m: out.append(m.text))
    return out


def test_busy_while_typing_or_in_full_screen(desk):
    assert not buddy.is_busy()
    desk.use("WINWORD.EXE")
    assert buddy.is_busy()
    desk.idle = 10
    assert not buddy.is_busy()  # you paused
    desk.use("explorer.exe")
    assert not buddy.is_busy()  # not an app you write in
    desk.use("game.exe", idle=600, full_screen=True)
    assert buddy.is_busy()  # a film or a game needs no typing


@pytest.mark.parametrize("name, sharing", [
    (("meet.google.com is sharing your screen.", "Chrome_WidgetWin_1"), True),
    (("Google Chrome is sharing a window.", "Chrome_WidgetWin_1"), True),
    (("Sharing control bar | Microsoft Teams", "TeamsWebView"), True),
    (("", "ZPToolBarParentWndClass"), True),
    (("Zoom Meeting", "ConfMultiTabContentWndClass"), False),
    (("Sharing photos - Google Chrome", "Chrome_WidgetWin_1"), False)])
def test_sharing_screen(desk, name, sharing):
    desk.names = [("Mail", "x"), name]
    assert buddy.sharing_screen() is sharing and buddy.is_busy() is sharing


def test_shown_at_once_when_free_and_held_until_you_pause(desk, shown):
    assert buddy.notify("free now", "a") and shown == ["free now"]
    desk.use("notepad.exe")
    assert not buddy.notify("later", "a")
    buddy.pump()
    assert shown == ["free now"]
    desk.idle = 5
    buddy.pump()
    buddy.pump()
    assert shown == ["free now", "later"]


def test_switching_apps_is_a_natural_break(desk, shown):
    desk.use("notepad.exe")
    buddy.notify("hello", "a")
    buddy.pump()
    desk.use("winword.exe", hwnd=2)
    buddy.pump()
    assert shown == ["hello"]


def test_a_finished_task_is_a_break_but_never_while_sharing_or_full_screen(desk, shown):
    desk.use("notepad.exe")
    desk.names = [("meet.google.com is sharing your screen.", "")]
    buddy.notify("private", "a", asked=True)
    buddy.pump(natural_break=True)
    assert shown == [] and buddy.goodbye() == []
    buddy.notify("private", "a", asked=True)
    desk.names = []
    desk.front = desk.front._replace(full_screen=True)
    buddy.pump(natural_break=True)
    assert shown == []
    desk.front = desk.front._replace(full_screen=False)
    buddy.pump(natural_break=True)
    assert shown == ["private"]


def test_held_messages_you_asked_for_all_arrive_but_suggestions_come_one_at_a_time(desk, shown):
    desk.use("notepad.exe")
    for text, kind, asked in (("old tip", "tip", False), ("new tip", "tip", False), ("disk", "disk", False),
                              ("mail 1", "mail", True), ("mail 2", "mail", True)):
        buddy.notify(text, kind, asked=asked)
    desk.idle = 9
    buddy.pump()
    assert shown == ["mail 1", "mail 2", "new tip"]
    buddy.pump()
    assert shown[-1] == "disk" and "old tip" not in shown


def test_urgent_never_waits(desk, shown):
    desk.use("game.exe", full_screen=True)
    assert buddy.notify("tea is ready", "timer", asked=True, urgent=True) and shown == ["tea is ready"]


def test_nothing_is_lost_before_the_bar_is_up(desk):
    assert not buddy.notify("early", "a", asked=True)
    assert buddy.goodbye() == ["early"]


def test_the_bar_shows_it_without_taking_the_keyboard(ov, monkeypatch):  # noqa: F811
    calls = []
    monkeypatch.setattr(ov, "show", lambda focus=True: calls.append(focus))
    ov.visible = False
    ov._on_buddy(buddy.Message("Ann replied", "mail", True))
    ov._on_buddy(buddy.Message("By the way", "tip", False))
    assert "Ann replied" in texts(ov) and "By the way" in texts(ov)
    assert calls == [False, False] and ov.spoken == ["Ann replied"]  # suggestions are never spoken


def test_goodbye_shows_what_was_waiting(ov, desk):  # noqa: F811
    desk.use("notepad.exe")
    buddy.notify("Ann replied", "mail", asked=True)
    ov.quit("test")
    assert "Ann replied" in texts(ov)
