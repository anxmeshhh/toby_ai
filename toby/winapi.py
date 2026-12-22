"""Direct Windows calls for the window and clipboard tools, kept apart so tests can fake them.

These have their own copy of user32, so the argument types set here can't affect the
calls other modules make.
"""

from __future__ import annotations

import ctypes
import os
import time
from ctypes import wintypes
from typing import NamedTuple

import psutil

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


class MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


class Placement(ctypes.Structure):
    _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT), ("showCmd", wintypes.UINT),
                ("ptMinPosition", wintypes.POINT), ("ptMaxPosition", wintypes.POINT),
                ("rcNormalPosition", wintypes.RECT)]


class LastInput(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
# Handles are 64-bit: without these types ctypes would cut them to 32 bits.
for _lib, _name, _result, _args in (
    (user32, "EnumWindows", wintypes.BOOL, [ENUM_PROC, wintypes.LPARAM]),
    (user32, "IsWindowVisible", wintypes.BOOL, [wintypes.HWND]),
    (user32, "IsIconic", wintypes.BOOL, [wintypes.HWND]),
    (user32, "IsHungAppWindow", wintypes.BOOL, [wintypes.HWND]),
    (user32, "GetShellWindow", wintypes.HWND, []),
    (user32, "GetForegroundWindow", wintypes.HWND, []),
    (user32, "SetForegroundWindow", wintypes.BOOL, [wintypes.HWND]),
    (user32, "GetWindowTextW", ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
    (user32, "GetWindowThreadProcessId", wintypes.DWORD, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]),
    (user32, "AttachThreadInput", wintypes.BOOL, [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]),
    (user32, "ShowWindow", wintypes.BOOL, [wintypes.HWND, ctypes.c_int]),
    (user32, "ShowWindowAsync", wintypes.BOOL, [wintypes.HWND, ctypes.c_int]),
    (user32, "PostMessageW", wintypes.BOOL, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
    (user32, "MonitorFromWindow", wintypes.HMONITOR, [wintypes.HWND, wintypes.DWORD]),
    (user32, "GetMonitorInfoW", wintypes.BOOL, [wintypes.HMONITOR, ctypes.POINTER(MonitorInfo)]),
    (user32, "SetWindowPos", wintypes.BOOL, [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]),
    (user32, "GetWindowPlacement", wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(Placement)]),
    (user32, "SetWindowPlacement", wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(Placement)]),
    (user32, "GetClassNameW", ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
    (user32, "GetWindowRect", wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]),
    (user32, "GetWindowLongW", wintypes.LONG, [wintypes.HWND, ctypes.c_int]),
    (user32, "GetLastInputInfo", wintypes.BOOL, [ctypes.POINTER(LastInput)]),
    (user32, "OpenClipboard", wintypes.BOOL, [wintypes.HWND]),
    (user32, "CloseClipboard", wintypes.BOOL, []),
    (user32, "EmptyClipboard", wintypes.BOOL, []),
    (user32, "GetClipboardData", wintypes.HANDLE, [wintypes.UINT]),
    (user32, "SetClipboardData", wintypes.HANDLE, [wintypes.UINT, wintypes.HANDLE]),
    (user32, "CreateWindowExW", wintypes.HWND, [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                                *[ctypes.c_int] * 4, wintypes.HWND, wintypes.HMENU,
                                                wintypes.HINSTANCE, wintypes.LPVOID]),
    (user32, "DestroyWindow", wintypes.BOOL, [wintypes.HWND]),
    (kernel32, "GetCurrentThreadId", wintypes.DWORD, []),
    (kernel32, "GetTickCount", wintypes.DWORD, []),
    (kernel32, "GlobalAlloc", wintypes.HGLOBAL, [wintypes.UINT, ctypes.c_size_t]),
    (kernel32, "GlobalFree", wintypes.HGLOBAL, [wintypes.HGLOBAL]),
    (kernel32, "GlobalSize", ctypes.c_size_t, [wintypes.HGLOBAL]),
    (kernel32, "GlobalLock", wintypes.LPVOID, [wintypes.HGLOBAL]),
    (kernel32, "GlobalUnlock", wintypes.BOOL, [wintypes.HGLOBAL]),
):
    getattr(_lib, _name).restype, getattr(_lib, _name).argtypes = _result, _args


def _check(ok) -> None:
    if not ok:  # e.g. PermissionError for a window running as admin
        raise ctypes.WinError(ctypes.get_last_error())


# ---- windows ------------------------------------------------------------------------

class Window(NamedTuple):
    hwnd: int
    title: str
    exe: str


def windows() -> list[Window]:
    """Open windows with a title, most recently used first, without Toby's own.
    shortcut: a suspended Store app can leave an invisible window in this list; telling
    them apart needs dwmapi (DWMWA_CLOAKED)."""
    found = []

    @ENUM_PROC
    def each(hwnd, _):  # Windows goes from the front window to the back one
        if user32.IsWindowVisible(hwnd) and hwnd != user32.GetShellWindow():  # the shell window is the desktop
            buf, pid = ctypes.create_unicode_buffer(300), wintypes.DWORD()
            user32.GetWindowTextW(hwnd, buf, 300)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if buf.value and pid.value != os.getpid():
                try:
                    exe = psutil.Process(pid.value).name()
                except psutil.Error:
                    exe = ""
                found.append(Window(hwnd, buf.value, exe))
        return True

    _check(user32.EnumWindows(each, 0))
    return found


SHOW = {"minimize": 6, "maximize": 3, "restore": 9}


def show(hwnd: int, how: str) -> None:
    _check(user32.ShowWindowAsync(hwnd, SHOW[how]))


def focus(hwnd: int) -> bool:
    """Bring a window to the front. False if Windows refused."""
    if user32.IsIconic(hwnd):
        show(hwnd, "restore")
    # Windows only lets the active program change the front window, so join its input queue briefly.
    front = user32.GetForegroundWindow()
    me, other = kernel32.GetCurrentThreadId(), user32.GetWindowThreadProcessId(front, None) if front else 0
    joined = other and other != me and user32.AttachThreadInput(me, other, True)
    try:
        return bool(user32.SetForegroundWindow(hwnd))
    finally:
        if joined:
            user32.AttachThreadInput(me, other, False)


def snap(hwnd: int, side: str) -> None:
    """Fill the left or right half of the window's screen (without the taskbar)."""
    if user32.IsHungAppWindow(hwnd):  # moving it would make Toby hang too
        raise TimeoutError("that window isn't responding")
    info = MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
    _check(user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info)))  # 2 = nearest screen
    area = info.rcWork
    half = (area.right - area.left) // 2
    user32.ShowWindow(hwnd, SHOW["restore"])  # a maximized window can't be moved
    left = area.left if side == "left" else area.left + half
    _check(user32.SetWindowPos(hwnd, None, left, area.top, half, area.bottom - area.top, 0x10))  # don't activate


def placement(hwnd: int) -> Placement:
    """Where a window is, and whether it's minimized or maximized, for put_back()."""
    where = Placement(length=ctypes.sizeof(Placement))
    _check(user32.GetWindowPlacement(hwnd, ctypes.byref(where)))
    return where


def put_back(hwnd: int, where: Placement) -> None:
    if user32.IsHungAppWindow(hwnd):
        raise TimeoutError("that window isn't responding")
    _check(user32.SetWindowPlacement(hwnd, ctypes.byref(where)))


def close(hwnd: int) -> None:
    """Ask a window to close, like clicking its X (it may ask to save)."""
    _check(user32.PostMessageW(hwnd, 0x10, 0, 0))  # WM_CLOSE


# ---- what you're doing right now (buddy.py) -------------------------------------------

class Front(NamedTuple):
    hwnd: int
    exe: str
    full_screen: bool


WS_CAPTION = 0x00C00000


def _names(hwnd: int) -> tuple[str, str]:
    """(title, class)."""
    title, cls = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(256)
    user32.GetWindowTextW(hwnd, title, 300)
    user32.GetClassNameW(hwnd, cls, 256)
    return title.value, cls.value


def front_window() -> Front | None:
    """The window you're in, or None for the desktop, nothing, or Toby itself."""
    hwnd, pid = user32.GetForegroundWindow(), wintypes.DWORD()
    if not hwnd or _names(hwnd)[1] in ("Progman", "WorkerW"):  # the desktop also fills the screen
        return None
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if pid.value == os.getpid():
        return None
    try:
        exe = psutil.Process(pid.value).name()
    except psutil.Error:
        exe = ""
    rect, info = wintypes.RECT(), MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
    known = user32.GetWindowRect(hwnd, ctypes.byref(rect)) and user32.GetMonitorInfoW(
        user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info))
    screen = info.rcMonitor
    fills = known and (rect.left <= screen.left and rect.top <= screen.top
                       and rect.right >= screen.right and rect.bottom >= screen.bottom)
    # a maximized window fills the screen too when the taskbar hides itself, but it still has a title bar
    title_bar = user32.GetWindowLongW(hwnd, -16) & WS_CAPTION == WS_CAPTION  # -16 = style
    return Front(hwnd, exe, bool(fills and not title_bar))


def idle_seconds() -> float:
    """Seconds since the last key press or mouse move, in any app."""
    last = LastInput(cbSize=ctypes.sizeof(LastInput))
    _check(user32.GetLastInputInfo(ctypes.byref(last)))
    return ((kernel32.GetTickCount() - last.dwTime) & 0xFFFFFFFF) / 1000  # the counter wraps every 49 days


def window_names() -> list[tuple[str, str]]:
    """(title, class) of every visible window."""
    found = []

    @ENUM_PROC
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            found.append(_names(hwnd))
        return True

    _check(user32.EnumWindows(each, 0))
    return found


# ---- clipboard ----------------------------------------------------------------------

CF_UNICODETEXT = 13


def _open_clipboard(owner=None) -> None:
    for _ in range(10):  # another app may be using it for a moment
        if user32.OpenClipboard(owner):
            return
        time.sleep(0.05)
    raise TimeoutError("another app is using the clipboard")


def get_clipboard() -> str:
    """The copied text, or "" when there is none (empty, or an image or files)."""
    _open_clipboard()
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        address = kernel32.GlobalLock(handle) if handle else None
        if not address:
            return ""
        try:
            raw = ctypes.string_at(address, kernel32.GlobalSize(handle))
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()
    return raw.decode("utf-16-le", "replace").split("\0")[0]


def set_clipboard(text: str) -> None:
    # Prepared first: if anything here fails, what was copied before is still there.
    raw = (text.replace("\0", "").replace("\r\n", "\n").replace("\n", "\r\n") + "\0").encode("utf-16-le", "replace")
    handle = kernel32.GlobalAlloc(2, len(raw))  # 2 = movable, which the clipboard requires
    _check(handle)
    owner = None
    try:
        address = kernel32.GlobalLock(handle)
        _check(address)
        ctypes.memmove(address, raw, len(raw))
        kernel32.GlobalUnlock(handle)
        owner = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
        _check(owner)  # Windows only takes data from a clipboard owner, which must be a window
        _open_clipboard(owner)
        try:
            _check(user32.EmptyClipboard())
            _check(user32.SetClipboardData(CF_UNICODETEXT, handle))
            handle = None  # Windows owns that memory now
        finally:
            user32.CloseClipboard()
    finally:
        if handle:
            kernel32.GlobalFree(handle)
        if owner:
            user32.DestroyWindow(owner)


# ---- save my setup (setups.py) --------------------------------------------------------

dwmapi = ctypes.WinDLL("dwmapi")
dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD]
user32.GetWindow.restype, user32.GetWindow.argtypes = wintypes.HWND, [wintypes.HWND, wintypes.UINT]
STATES = {"normal": 4, "maximized": 3, "minimized": 7}  # how to show it; 4 and 7 leave your window in front


class AppWindow(NamedTuple):
    hwnd: int
    title: str
    exe: str
    path: str


def app_windows() -> list[AppWindow]:
    """The windows you'd see on the taskbar of this desktop, front to back: no dialogs, no little
    tool windows, and not the invisible ones of suspended Store apps."""
    found = []
    for w in windows():
        hidden, pid = wintypes.DWORD(), wintypes.DWORD()
        dwmapi.DwmGetWindowAttribute(w.hwnd, 14, ctypes.byref(hidden), 4)  # 14 = cloaked
        tool = user32.GetWindowLongW(w.hwnd, -20) & 0x80  # -20 = extended style, 0x80 = tool window
        if hidden.value or tool or user32.GetWindow(w.hwnd, 4):  # 4 = its owner: a dialog has one
            continue
        user32.GetWindowThreadProcessId(w.hwnd, ctypes.byref(pid))
        try:
            path = psutil.Process(pid.value).exe()
        except (psutil.Error, OSError):
            path = ""
        found.append(AppWindow(*w, path))
    return found


def layout(hwnd: int) -> tuple[str, list[int]]:
    """("normal" / "maximized" / "minimized", [left, top, right, bottom]) for arrange()."""
    where = placement(hwnd)
    state = {2: "minimized", 3: "maximized"}.get(where.showCmd, "normal")
    rect = where.rcNormalPosition
    if state == "normal":  # a snapped window's placement still says where it was before snapping
        rect, info = wintypes.RECT(), MonitorInfo(cbSize=ctypes.sizeof(MonitorInfo))
        _check(user32.GetWindowRect(hwnd, ctypes.byref(rect)))
        _check(user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info)))
        # placements are measured from the corner of the work area, not of the screen
        dx, dy = info.rcWork.left - info.rcMonitor.left, info.rcWork.top - info.rcMonitor.top
        rect = wintypes.RECT(rect.left - dx, rect.top - dy, rect.right - dx, rect.bottom - dy)
    return state, [rect.left, rect.top, rect.right, rect.bottom]


def arrange(hwnd: int, state: str, rect: list[int]) -> None:
    """Put a window at a place from layout(). If that screen is gone, Windows moves it onto one that's there."""
    where = placement(hwnd)
    where.showCmd, where.rcNormalPosition = STATES[state], wintypes.RECT(*rect)
    put_back(hwnd, where)


def explorer_folders() -> dict[int, list[str]]:
    """{window: the folder of each of its tabs} for the open File Explorer windows."""
    import comtypes
    from comtypes.client import CreateObject

    found: dict[int, list[str]] = {}
    comtypes.CoInitialize()
    try:
        shown = CreateObject("Shell.Application", dynamic=True).Windows()
        for i in range(shown.Count):
            try:
                w = shown.Item(i)
                found.setdefault(int(w.HWND), []).append(str(w.Document.Folder.Self.Path))
            except (OSError, AttributeError, comtypes.COMError):
                continue  # it's just opening or closing
        del shown
    except (OSError, comtypes.COMError):
        pass  # Explorer isn't answering: its windows are then saved without a folder
    finally:
        comtypes.CoUninitialize()
    return found
