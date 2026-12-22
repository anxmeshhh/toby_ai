"""The direct Windows calls, against a fake user32 (conftest removes the real one)."""

import os
from types import SimpleNamespace

import pytest

from toby import winapi
from toby.winapi import (  # the real ones: conftest swaps them for fakes
    app_windows,
    front_window,
    idle_seconds,
    window_names,
)


def test_windows_skips_hidden_untitled_desktop_and_toby(monkeypatch):
    mine = os.getpid()
    #        hwnd: (visible, title, pid)
    fake = {1: (True, "Toby", mine), 2: (True, "Mail", 50), 3: (False, "Hidden", 50), 4: (True, "", 50),
            5: (True, "Program Manager", 60), 6: (True, "Gone", 70)}

    def text(hwnd, buf, size):
        buf.value = fake[hwnd][1]

    def pid(hwnd, ref):
        ref._obj.value = fake[hwnd][2]

    def process(pid):
        if pid == 70:
            raise winapi.psutil.NoSuchProcess(pid)
        return SimpleNamespace(name=lambda: "mail.exe")

    monkeypatch.setattr(winapi.psutil, "Process", process)
    monkeypatch.setattr(winapi, "user32", SimpleNamespace(
        EnumWindows=lambda each, _: all(each(h, 0) for h in fake), GetShellWindow=lambda: 5,
        IsWindowVisible=lambda h: fake[h][0], GetWindowTextW=text, GetWindowThreadProcessId=pid))
    assert winapi.windows() == [(2, "Mail", "mail.exe"), (6, "Gone", "")]


@pytest.mark.parametrize("side, x", [("left", -1000), ("right", -500)])
def test_snap_fills_half_of_its_own_screen(monkeypatch, side, x):
    calls = []

    def info(monitor, ref):
        ref._obj.rcWork = winapi.wintypes.RECT(-1000, 0, 0, 760)  # a second screen, left of the main one
        return True

    monkeypatch.setattr(winapi, "user32", SimpleNamespace(
        IsHungAppWindow=lambda h: False, MonitorFromWindow=lambda h, how: 9, GetMonitorInfoW=info,
        ShowWindow=lambda h, how: calls.append(how), SetWindowPos=lambda *a: calls.append(a) or True))
    winapi.snap(7, side)
    assert calls == [9, (7, None, x, 0, 500, 760, 0x10)]


@pytest.mark.parametrize("allowed", [True, False])
def test_focus_restores_and_always_leaves_the_other_input_queue(monkeypatch, allowed):
    calls = []
    monkeypatch.setattr(winapi, "kernel32", SimpleNamespace(GetCurrentThreadId=lambda: 1))
    monkeypatch.setattr(winapi, "user32", SimpleNamespace(
        IsIconic=lambda h: True, ShowWindowAsync=lambda h, how: calls.append(("show", how)) or True,
        GetForegroundWindow=lambda: 3, GetWindowThreadProcessId=lambda h, _: 2,
        AttachThreadInput=lambda a, b, on: calls.append(("join", on)) or True,
        SetForegroundWindow=lambda h: allowed))
    assert winapi.focus(7) is allowed
    assert calls == [("show", 9), ("join", True), ("join", False)]


def test_a_refused_close_is_an_error(monkeypatch):
    monkeypatch.setattr(winapi.ctypes, "get_last_error", lambda: 5)
    monkeypatch.setattr(winapi, "user32", SimpleNamespace(PostMessageW=lambda *a: False))
    with pytest.raises(PermissionError):
        winapi.close(7)


class FakeClipboard:
    """user32 and kernel32 in one: real memory, but a pretend clipboard."""

    def __init__(self, busy=0, refuse=False):
        self.busy, self.refuse = busy, refuse
        self.blocks, self.data, self.is_open, self.log = {}, None, False, []

    def GlobalAlloc(self, flags, size):
        buf = winapi.ctypes.create_string_buffer(size + 8)  # Windows may give a bigger block than asked
        address = winapi.ctypes.addressof(buf)
        self.blocks[address] = buf
        return address

    def GlobalSize(self, handle):
        return len(self.blocks[handle])

    def GlobalLock(self, handle):
        return handle

    def GlobalUnlock(self, handle):
        return True

    def GlobalFree(self, handle):
        self.log.append("free")

    def CreateWindowExW(self, *a):
        return 77

    def DestroyWindow(self, hwnd):
        self.log.append("destroy")

    def OpenClipboard(self, owner):
        self.busy -= 1
        self.is_open = self.busy < 0
        return self.is_open

    def CloseClipboard(self):
        self.is_open = False

    def EmptyClipboard(self):
        self.data = None
        return True

    def GetClipboardData(self, kind):
        return self.data

    def SetClipboardData(self, kind, handle):
        if self.refuse:
            return None
        self.data = handle
        return handle


@pytest.fixture
def clip(monkeypatch):
    def install(**kw):
        fake = FakeClipboard(**kw)
        monkeypatch.setattr(winapi, "user32", fake)
        monkeypatch.setattr(winapi, "kernel32", fake)
        monkeypatch.setattr(winapi.time, "sleep", lambda s: None)
        return fake
    return install


def test_clipboard_round_trip(clip):
    fake = clip(busy=3)  # busy at first: it tries again
    winapi.set_clipboard("héllo 🦊\nline two\r\nthree\n")
    assert winapi.get_clipboard() == "héllo 🦊\r\nline two\r\nthree\r\n"
    assert not fake.is_open and fake.log == ["destroy"]  # the memory belongs to Windows now


def test_clipboard_without_text(clip):
    fake = clip()
    assert winapi.get_clipboard() == "" and not fake.is_open


def test_busy_clipboard_keeps_what_was_copied(clip):
    fake = clip()
    winapi.set_clipboard("precious")
    fake.busy = 99
    with pytest.raises(TimeoutError):
        winapi.set_clipboard("new")
    assert fake.log == ["destroy", "free", "destroy"]  # nothing leaks
    fake.busy = 0
    assert winapi.get_clipboard() == "precious"


def test_refused_clipboard_is_closed_and_freed(clip):
    fake = clip(refuse=True)
    with pytest.raises(OSError):
        winapi.set_clipboard("x")
    assert not fake.is_open and fake.log == ["free", "destroy"]


@pytest.mark.parametrize("rect, style, cls, pid, expected", [
    ((0, 0, 1920, 1080), 0, "Game", 50, True),
    ((-8, -8, 1928, 1088), winapi.WS_CAPTION, "Notepad", 50, False),  # maximized, with the taskbar hidden
    ((0, 0, 1920, 1040), 0, "Chrome", 50, False),
    ((0, 0, 1920, 1080), 0, "WorkerW", 50, None),  # the desktop
    ((0, 0, 1920, 1080), 0, "Tk", os.getpid(), None)])  # Toby's own control room
def test_front_window_knows_full_screen(monkeypatch, rect, style, cls, pid, expected):
    def info(monitor, ref):
        ref._obj.rcMonitor = winapi.wintypes.RECT(0, 0, 1920, 1080)
        return True

    def window_rect(hwnd, ref):
        ref._obj.left, ref._obj.top, ref._obj.right, ref._obj.bottom = rect
        return True

    monkeypatch.setattr(winapi.psutil, "Process", lambda p: SimpleNamespace(name=lambda: "app.exe"))
    monkeypatch.setattr(winapi, "user32", SimpleNamespace(
        GetForegroundWindow=lambda: 7, GetWindowTextW=lambda h, buf, n: 0,
        GetClassNameW=lambda h, buf, n: setattr(buf, "value", cls),
        GetWindowThreadProcessId=lambda h, ref: setattr(ref._obj, "value", pid),
        GetWindowRect=window_rect, MonitorFromWindow=lambda h, how: 1, GetMonitorInfoW=info,
        GetWindowLongW=lambda h, what: style))
    front = front_window()
    assert front == (None if expected is None else (7, "app.exe", expected))


def test_idle_seconds_survives_the_counter_wrapping(monkeypatch):
    def last(ref):
        ref._obj.dwTime = 0xFFFFFFFF - 999
        return True

    monkeypatch.setattr(winapi, "user32", SimpleNamespace(GetLastInputInfo=last))
    monkeypatch.setattr(winapi, "kernel32", SimpleNamespace(GetTickCount=lambda: 2000))
    assert idle_seconds() == 3.0


def test_window_names_includes_untitled_windows(monkeypatch):
    monkeypatch.setattr(winapi, "user32", SimpleNamespace(
        EnumWindows=lambda each, _: all(each(h, 0) for h in (1, 2)), IsWindowVisible=lambda h: h == 1,
        GetWindowTextW=lambda h, buf, n: 0, GetClassNameW=lambda h, buf, n: setattr(buf, "value", "Bar")))
    assert window_names() == [("", "Bar")]


def test_a_window_goes_back_where_it_was(monkeypatch):
    put = []

    def get(hwnd, ref):
        ref._obj.showCmd, ref._obj.rcNormalPosition.left = 3, 40
        return True

    fake = SimpleNamespace(GetWindowPlacement=get, IsHungAppWindow=lambda h: False,
                           SetWindowPlacement=lambda h, ref: put.append((h, ref._obj.showCmd,
                                                                         ref._obj.rcNormalPosition.left)) or True)
    monkeypatch.setattr(winapi, "user32", fake)
    where = winapi.placement(7)
    assert where.length == 44  # what Windows expects
    winapi.put_back(7, where)
    assert put == [(7, 3, 40)]
    fake.IsHungAppWindow = lambda h: True
    with pytest.raises(TimeoutError):
        winapi.put_back(7, where)


def test_only_real_app_windows(monkeypatch):
    #        hwnd: (cloaked, extended style, owner)
    fake = {1: (0, 0, 0), 2: (2, 0, 0), 3: (0, 0x80, 0), 4: (0, 0, 1)}
    monkeypatch.setattr(winapi, "windows", lambda: [winapi.Window(h, f"w{h}", "a.exe") for h in fake])

    def cloaked(hwnd, what, ref, size):
        ref._obj.value = fake[hwnd][0]

    monkeypatch.setattr(winapi, "dwmapi", SimpleNamespace(DwmGetWindowAttribute=cloaked))
    monkeypatch.setattr(winapi, "user32", SimpleNamespace(
        GetWindowLongW=lambda h, i: fake[h][1], GetWindow=lambda h, i: fake[h][2],
        GetWindowThreadProcessId=lambda h, ref: 0))
    monkeypatch.setattr(winapi.psutil, "Process", lambda pid: SimpleNamespace(exe=lambda: "C:/a.exe"))
    assert app_windows() == [(1, "w1", "a.exe", "C:/a.exe")]


@pytest.mark.parametrize("shown, state, rect", [
    (1, "normal", [0, 0, 960, 1000]),  # snapped: where it is now, measured from the work area (taskbar on top: 40)
    (3, "maximized", [5, 5, 50, 50]), (2, "minimized", [5, 5, 50, 50])])
def test_a_layout_goes_out_and_back(monkeypatch, shown, state, rect):
    put = []

    def get(hwnd, ref):
        ref._obj.showCmd, ref._obj.rcNormalPosition = shown, winapi.wintypes.RECT(5, 5, 50, 50)
        return True

    def where(hwnd, ref):
        r = ref._obj
        r.left, r.top, r.right, r.bottom = 0, 40, 960, 1040
        return True

    def monitor(handle, ref):
        ref._obj.rcMonitor = winapi.wintypes.RECT(0, 0, 1920, 1080)
        ref._obj.rcWork = winapi.wintypes.RECT(0, 40, 1920, 1080)
        return True

    monkeypatch.setattr(winapi, "user32", SimpleNamespace(
        GetWindowPlacement=get, GetWindowRect=where, MonitorFromWindow=lambda h, f: 1, GetMonitorInfoW=monitor,
        IsHungAppWindow=lambda h: False, SetWindowPlacement=lambda h, ref: put.append(ref._obj) or True))
    assert winapi.layout(7) == (state, rect)
    winapi.arrange(7, state, rect)
    r = put[0].rcNormalPosition
    assert put[0].showCmd == winapi.STATES[state] and [r.left, r.top, r.right, r.bottom] == rect
