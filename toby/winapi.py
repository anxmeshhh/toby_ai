"""Direct Windows calls for the window, typing and clipboard tools, kept apart so tests can fake them.

These have their own copy of user32, so the argument types set here can't affect the
calls other modules make.
"""

from __future__ import annotations

import ctypes
import os
import struct
import time
from ctypes import wintypes
from typing import NamedTuple

import psutil

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
wtsapi32 = ctypes.WinDLL("wtsapi32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32")


class MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD)]


class KeyInput(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MouseInput(ctypes.Structure):  # never sent; Windows checks the size, and this is the biggest kind
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _InputUnion(ctypes.Union):
    _fields_ = [("ki", KeyInput), ("mi", MouseInput)]


class Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _InputUnion)]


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
    (user32, "EnumChildWindows", wintypes.BOOL, [wintypes.HWND, ENUM_PROC, wintypes.LPARAM]),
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
    (user32, "GetClipboardSequenceNumber", wintypes.DWORD, []),
    (user32, "EnumClipboardFormats", wintypes.UINT, [wintypes.UINT]),
    (user32, "GetClassNameW", ctypes.c_int, [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]),
    (user32, "RegisterWindowMessageW", wintypes.UINT, [wintypes.LPCWSTR]),
    (user32, "GetAsyncKeyState", ctypes.c_short, [ctypes.c_int]),
    (user32, "GetCursorPos", wintypes.BOOL, [ctypes.POINTER(wintypes.POINT)]),
    (user32, "SendInput", wintypes.UINT, [wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int]),
    (user32, "GetWindowPlacement", wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(Placement)]),
    (user32, "SetWindowPlacement", wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(Placement)]),
    (user32, "GetWindowRect", wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]),
    (user32, "GetWindowLongW", wintypes.LONG, [wintypes.HWND, ctypes.c_int]),
    (user32, "SetWindowLongW", wintypes.LONG, [wintypes.HWND, ctypes.c_int, wintypes.LONG]),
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
    (user32, "GetWindowDisplayAffinity", wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]),
    (user32, "PrintWindow", wintypes.BOOL, [wintypes.HWND, wintypes.HDC, wintypes.UINT]),
    (user32, "GetDC", wintypes.HDC, [wintypes.HWND]),
    (user32, "ReleaseDC", ctypes.c_int, [wintypes.HWND, wintypes.HDC]),
    (gdi32, "CreateCompatibleDC", wintypes.HDC, [wintypes.HDC]),
    (gdi32, "CreateCompatibleBitmap", wintypes.HBITMAP, [wintypes.HDC, ctypes.c_int, ctypes.c_int]),
    (gdi32, "SelectObject", wintypes.HGDIOBJ, [wintypes.HDC, wintypes.HGDIOBJ]),
    (gdi32, "GetDIBits", ctypes.c_int, [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, wintypes.LPVOID,
                                        wintypes.LPVOID, wintypes.UINT]),
    (gdi32, "DeleteObject", wintypes.BOOL, [wintypes.HGDIOBJ]),
    (gdi32, "DeleteDC", wintypes.BOOL, [wintypes.HDC]),
    (user32, "RegisterClipboardFormatW", wintypes.UINT, [wintypes.LPCWSTR]),
    (user32, "IsClipboardFormatAvailable", wintypes.BOOL, [wintypes.UINT]),
    (user32, "GetClipboardOwner", wintypes.HWND, []),
    (user32, "SystemParametersInfoW", wintypes.BOOL, [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]),
    (user32, "SendMessageTimeoutW", ctypes.c_ssize_t, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPCWSTR,
                                                       wintypes.UINT, wintypes.UINT, ctypes.c_void_p]),
    (wtsapi32, "WTSQuerySessionInformationW", wintypes.BOOL, [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int, ctypes.c_void_p,
                                                              ctypes.POINTER(wintypes.DWORD)]),
    (wtsapi32, "WTSFreeMemory", None, [ctypes.c_void_p]),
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


def title(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(hwnd, buf, 300)
    return buf.value


def window_class(hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def front() -> int:
    """The window that gets what's typed right now (0 when there is none)."""
    return user32.GetForegroundWindow() or 0


def window(hwnd: int) -> Window | None:
    """Title and app of an open window. None if it's gone, untitled, the desktop, or Toby's own."""
    if not hwnd or not user32.IsWindowVisible(hwnd) or hwnd == user32.GetShellWindow():
        return None
    name, pid = title(hwnd), wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not name or pid.value == os.getpid():
        return None
    try:
        return Window(hwnd, name, psutil.Process(pid.value).name())
    except psutil.Error:
        return Window(hwnd, name, "")


last_window = 0  # the window you were in before Toby's own came to the front


def note_front() -> None:
    """Remember where you are. Only the window's number is kept, and only the latest."""
    global last_window
    hwnd = front()
    if hwnd != last_window and window(hwnd):
        last_window = hwnd


def windows() -> list[Window]:
    """Open windows with a title, most recently used first, without Toby's own.
    shortcut: a suspended Store app can leave an invisible window in this list; telling
    them apart needs dwmapi (DWMWA_CLOAKED)."""
    found = []

    @ENUM_PROC
    def each(hwnd, _):  # Windows goes from the front window to the back one
        found.append(window(hwnd))
        return True

    _check(user32.EnumWindows(each, 0))
    return [w for w in found if w]


SHOW = {"minimize": 6, "maximize": 3, "restore": 9}


def show(hwnd: int, how: str) -> None:
    _check(user32.ShowWindowAsync(hwnd, SHOW[how]))


def minimized(hwnd: int) -> bool:
    return bool(user32.IsIconic(hwnd))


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


# ---- keyboard -----------------------------------------------------------------------

VK = {"enter": 0x0D, "shift": 0x10, "ctrl": 0x11, "space": 0x20, "end": 0x23, "backspace": 0x08, "browser_back": 0xA6}
KEY_UP, UNICODE = 2, 4
last_sent = 0.0  # when Toby last pressed a key itself; Windows counts that as input too
before_keys = lambda: None  # noqa: E731  driving.py puts the last look there: it raises when you stopped Toby


def _send(keys: list[tuple[int, int, int]]) -> None:
    """Send (virtual key, character, flags) events to whatever window is in front."""
    global last_sent
    events = (Input * len(keys))(*[Input(1, _InputUnion(ki=KeyInput(*k))) for k in keys])  # 1 = keyboard
    before_keys()
    sent = user32.SendInput(len(keys), events, ctypes.sizeof(Input))
    last_sent = time.time()
    _check(sent == len(keys))


def type_chars(text: str) -> None:
    """Type characters of any language. An emoji is two UTF-16 halves, sent one after the other."""
    raw = text.encode("utf-16-le")
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    _send([(0, u, UNICODE | up) for u in units for up in (0, KEY_UP)])


def press(*keys: str) -> None:
    """Press keys together, like press("ctrl", "c")."""
    codes = [VK.get(k) or ord(k.upper()) for k in keys]
    _send([(c, 0, 0) for c in codes] + [(c, 0, KEY_UP) for c in reversed(codes)])


def modifier_held() -> bool:
    """Whether Shift, Ctrl, Alt or a Windows key is down: typing then would trigger shortcuts."""
    return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x10, 0x11, 0x12, 0x5B, 0x5C))


def escape_pressed() -> bool:
    """Whether Esc is down, or was tapped since the last look, in any app."""
    return bool(user32.GetAsyncKeyState(0x1B) & 0x8001)


def click_through(hwnd: int) -> None:
    """Make one of Toby's own windows only something to look at: clicks go to what's under it, and it
    never gets the keyboard."""
    look_only = 0x20 | 0x80 | 0x80000 | 0x08000000  # WS_EX_TRANSPARENT, TOOLWINDOW, LAYERED, NOACTIVATE
    user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | look_only)  # -20 = GWL_EXSTYLE


def leave_keyboard(hwnd: int, on: bool = True) -> None:
    """Clicks on this window of Toby's own work, but the app you're in keeps the keyboard. on=False: a normal window."""
    style = user32.GetWindowLongW(hwnd, -20)  # -20 = GWL_EXSTYLE
    user32.SetWindowLongW(hwnd, -20, style | 0x08000000 if on else style & ~0x08000000)  # WS_EX_NOACTIVATE


def place(hwnd: int) -> tuple[int, int, int, int] | None:
    """Where a window is on the screen: left, top, right, bottom. None: Windows doesn't say."""
    r = wintypes.RECT()
    return (r.left, r.top, r.right, r.bottom) if user32.GetWindowRect(hwnd, ctypes.byref(r)) else None


def mouse_down() -> tuple[int, int] | None:
    """Where the mouse is while its main button is held, else None."""
    main = 0x02 if user32.GetSystemMetrics(23) else 0x01  # 23 = SM_SWAPBUTTON, for left-handed mice
    if not user32.GetAsyncKeyState(main) & 0x8000:
        return None
    at = wintypes.POINT()
    _check(user32.GetCursorPos(ctypes.byref(at)))
    return at.x, at.y


def mouse_at() -> tuple[int, int] | None:
    """Where your mouse is (only read, never moved). None: Windows doesn't say."""
    at = wintypes.POINT()
    return (at.x, at.y) if user32.GetCursorPos(ctypes.byref(at)) else None


def check_can_type(hwnd: int) -> None:
    """Raises PermissionError for a window running as admin. Windows drops keys sent to those
    without any error, but it does refuse a message, so try a harmless one of our own first."""
    _check(user32.PostMessageW(hwnd, user32.RegisterWindowMessageW("TobyCanType"), 0, 0))


# ---- an app's own text box, without the keyboard -------------------------------------------

def text_box(hwnd: int) -> int:
    """The one text box of Windows' own kind in this window, like Notepad's page, or 0. It takes text without the
    keyboard, also while you work in another app. Never a password, a box you can't change, or a single line."""
    found = []

    @ENUM_PROC
    def each(child, _):
        kind, style = window_class(child).lower(), user32.GetWindowLongW(child, -16)  # -16 = GWL_STYLE
        page = kind.startswith("richedit") or kind == "edit" and style & 0x4  # ES_MULTILINE
        if page and not style & 0x08000820 and user32.IsWindowVisible(child):  # WS_DISABLED, ES_READONLY, ES_PASSWORD
            found.append(child)
        return True

    user32.EnumChildWindows(hwnd, each, 0)
    return found[0] if len(found) == 1 else 0


def _ask(box: int, message: int, number: int = 0, text=None) -> int:
    answer = ctypes.c_size_t()
    _check(user32.SendMessageTimeoutW(box, message, number, text, 2, 5000, ctypes.byref(answer)))  # 2: not if the app hangs
    return answer.value


def box_text(box: int) -> str:
    size = _ask(box, 0x0E) + 1  # WM_GETTEXTLENGTH
    text = ctypes.create_unicode_buffer(size)
    _ask(box, 0x0D, size, text)  # WM_GETTEXT
    return text.value.replace("\r\n", "\n").replace("\r", "\n")


def write_box(box: int, text: str, keep: str | None = None) -> None:
    """Put text at the end of a box from text_box(). keep: first cut everything after this, the start of what's in it."""
    end = 0x7FFFFFFF
    if keep is None:
        start = end
    else:  # a plain box counts a new line as two
        start = len(keep.encode("utf-16-le")) // 2 + (keep.count("\n") if window_class(box).lower() == "edit" else 0)
    _ask(box, 0xB1, start, wintypes.LPCWSTR(end))  # EM_SETSEL
    _ask(box, 0xC2, 1, text.replace("\n", "\r\n"))  # EM_REPLACESEL; 1: the app's own undo knows it too


# ---- a picture of one window (looking.py) --------------------------------------------------

def forbids_pictures(hwnd: int) -> bool:
    """Whether the app asked Windows to keep its window out of screenshots."""
    how = wintypes.DWORD()
    _check(user32.GetWindowDisplayAffinity(hwnd, ctypes.byref(how)))
    return how.value != 0


def picture(hwnd: int) -> tuple[int, int, bytes]:
    """(width, height, pixels as blue-green-red-unused) of this one window. The window draws itself, so what
    lies over it or next to it is never in the picture. Kept in memory only."""
    r = wintypes.RECT()
    _check(user32.GetWindowRect(hwnd, ctypes.byref(r)))
    w, h = r.right - r.left, r.bottom - r.top
    if not (0 < w <= 10_000 and 0 < h <= 10_000):
        raise OSError("that window has no size I can take a picture of")
    screen = memory = bitmap = None
    try:
        screen = user32.GetDC(None)  # only to make a bitmap of the right kind; nothing is copied from it
        _check(screen)
        memory = gdi32.CreateCompatibleDC(screen)
        _check(memory)
        bitmap = gdi32.CreateCompatibleBitmap(screen, w, h)
        _check(bitmap)
        before = gdi32.SelectObject(memory, bitmap)
        drawn = user32.PrintWindow(hwnd, memory, 2)  # 2 = also what the graphics card draws, as in browsers
        gdi32.SelectObject(memory, before)  # GetDIBits needs the bitmap to be free again
        _check(drawn)
        # BITMAPINFOHEADER: 40 bytes; a negative height means the top row comes first; 32 bits a pixel
        header = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0), 40 + 16)
        pixels = ctypes.create_string_buffer(w * h * 4)
        _check(gdi32.GetDIBits(memory, bitmap, 0, h, pixels, header, 0) == h)
        return w, h, pixels.raw
    finally:
        if bitmap:
            gdi32.DeleteObject(bitmap)
        if memory:
            gdi32.DeleteDC(memory)
        if screen:
            user32.ReleaseDC(None, screen)


# ---- Windows settings (pc_settings.py) -------------------------------------------------

def settings_changed() -> None:
    """Tell open windows to look at their settings again, so dark mode shows right away."""
    everyone, setting_change, skip_stuck_ones = 0xFFFF, 0x001A, 2
    user32.SendMessageTimeoutW(everyone, setting_change, 0, "ImmersiveColorSet", skip_stuck_ones, 100, None)


def less_motion() -> bool:
    """You switched "Animation effects" off in Windows (Settings, Accessibility, Visual effects): then nothing of Toby's moves either."""
    on = ctypes.c_int(1)
    return bool(user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)) and not on.value  # SPI_GETCLIENTAREAANIMATION


def mouse_speed() -> int:
    """1 (slowest) to 20 (fastest)."""
    speed = ctypes.c_int()
    _check(user32.SystemParametersInfoW(0x70, 0, ctypes.byref(speed), 0))
    return speed.value


def set_mouse_speed(speed: int) -> None:
    _check(user32.SystemParametersInfoW(0x71, 0, speed, 3))  # 3 = keep it after a restart, and tell apps


# ---- what you're doing right now (buddy.py) -------------------------------------------

class Front(NamedTuple):
    hwnd: int
    exe: str
    full_screen: bool


WS_CAPTION = 0x00C00000


def _names(hwnd: int) -> tuple[str, str]:
    """(title, class)."""
    return title(hwnd), window_class(hwnd)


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


MIC_USERS = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"


def mic_in_use() -> bool:
    """Does another app have the microphone open now, as in a call? From Windows' own list; nothing is recorded."""
    import winreg

    def users(path: str):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            names = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
        for name in names:
            if name == "NonPackaged":  # the normal programs, by their path
                yield from users(rf"{path}\{name}")
            elif not name.lower().endswith(("#python.exe", "#pythonw.exe")):  # Toby itself, listening for its name
                yield rf"{path}\{name}"

    try:
        for path in users(MIC_USERS):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                    start, stop = (winreg.QueryValueEx(key, f"LastUsedTime{which}")[0] for which in ("Start", "Stop"))
            except OSError:  # it never used it
                continue
            # no stop time yet: in use, unless that's left over from before the PC started. Counted from the year 1601
            if start and not stop and start / 1e7 - 11644473600 > psutil.boot_time():
                return True
    except OSError:  # no such list on this PC
        pass
    return False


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
CF_HDROP = 15


def _open_clipboard(owner=None) -> None:
    for _ in range(10):  # another app may be using it for a moment
        if user32.OpenClipboard(owner):
            return
        time.sleep(0.05)
    raise TimeoutError("another app is using the clipboard")


def _clipboard_data(kind: int) -> bytes:
    """One format of what's copied, or b"". The clipboard must be open."""
    handle = user32.GetClipboardData(kind)
    address = kernel32.GlobalLock(handle) if handle else None
    if not address:
        return b""
    try:
        return ctypes.string_at(address, kernel32.GlobalSize(handle))
    finally:
        kernel32.GlobalUnlock(handle)


def get_clipboard() -> str:
    """The copied text, or "" when there is none (empty, or an image or files)."""
    _open_clipboard()
    try:
        raw = _clipboard_data(CF_UNICODETEXT)
    finally:
        user32.CloseClipboard()
    return raw.decode("utf-16-le", "replace").split("\0")[0]


def copied() -> tuple[str, str, bool]:
    """(text, the program that copied it or "", whether it asked clipboard managers to leave it alone).
    The text of something private is never read."""
    _open_clipboard()
    try:
        may_keep = user32.RegisterClipboardFormatW("CanIncludeInClipboardHistory")
        if (any(user32.IsClipboardFormatAvailable(user32.RegisterClipboardFormatW(mark)) for mark in
                ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore"))
                or (user32.IsClipboardFormatAvailable(may_keep) and not any(_clipboard_data(may_keep)[:4]))):
            return "", "", True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(user32.GetClipboardOwner(), ctypes.byref(pid))
        raw = _clipboard_data(CF_UNICODETEXT)
    finally:
        user32.CloseClipboard()
    try:
        owner = psutil.Process(pid.value).name() if pid.value else ""
    except psutil.Error:
        owner = ""
    return raw.decode("utf-16-le", "replace").split("\0")[0], owner, False


def set_clipboard(text: str) -> None:
    raw = (text.replace("\0", "").replace("\r\n", "\n").replace("\n", "\r\n") + "\0").encode("utf-16-le", "replace")
    put_clipboard([(CF_UNICODETEXT, raw)])


def copy_file(path: str) -> None:
    """Copy a file the way Explorer does, so Ctrl+V hands the file itself to an app."""
    start = struct.pack("<IiiII", 20, 0, 0, 0, 1)  # DROPFILES: where the names begin, a spot nobody needs, and "UTF-16"
    put_clipboard([(CF_HDROP, start + f"{path}\0\0".encode("utf-16-le"))])


def clipboard_count() -> int:
    """Goes up whenever something is copied."""
    return user32.GetClipboardSequenceNumber()


# Formats that aren't plain memory (bitmap and metafile handles). Windows also offers a copied
# picture as plain memory (CF_DIB), so pictures survive without these.
HANDLE_FORMATS = {2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E, *range(0x200, 0x400)}


def save_clipboard() -> list[tuple[int, bytes]]:
    """Everything that's copied right now, in every format, for put_clipboard later."""
    saved, kind = [], 0
    _open_clipboard()
    try:
        while kind := user32.EnumClipboardFormats(kind):
            handle = user32.GetClipboardData(kind) if kind not in HANDLE_FORMATS else None
            address = kernel32.GlobalLock(handle) if handle else None
            if address:
                saved.append((kind, ctypes.string_at(address, kernel32.GlobalSize(handle))))
                kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()
    return saved


def put_clipboard(formats: list[tuple[int, bytes]]) -> None:
    # Prepared first: if anything here fails, what was copied before is still there.
    ready, owner = [], None
    try:
        for kind, raw in formats:
            handle = kernel32.GlobalAlloc(2, max(1, len(raw)))  # 2 = movable, which the clipboard requires
            _check(handle)
            ready.append((kind, handle))
            address = kernel32.GlobalLock(handle)
            _check(address)
            ctypes.memmove(address, raw, len(raw))
            kernel32.GlobalUnlock(handle)
        owner = user32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
        _check(owner)  # Windows only takes data from a clipboard owner, which must be a window
        _open_clipboard(owner)
        try:
            _check(user32.EmptyClipboard())
            while ready:
                _check(user32.SetClipboardData(*ready[0]))
                ready.pop(0)  # Windows owns that memory now
        finally:
            user32.CloseClipboard()
    finally:
        for _, handle in ready:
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


MENU_CLASSES = ("#32768", "Xaml_WindowedPopupClass", "Microsoft.UI.Content.PopupWindowSiteBridge")  # old and new menus


def locked() -> bool:
    """Whether the PC shows its lock screen. False when Windows doesn't say."""
    info, size = ctypes.c_void_p(), wintypes.DWORD()
    if not wtsapi32.WTSQuerySessionInformationW(None, 0xFFFFFFFF, 25, ctypes.byref(info), ctypes.byref(size)):  # 25 = WTSSessionInfoEx
        return False
    try:
        return size.value >= 20 and struct.unpack_from("<i", ctypes.string_at(info, 20), 16)[0] == 0  # SessionFlags: 0 locked, 1 not
    finally:
        wtsapi32.WTSFreeMemory(info)


def started_by(hwnd: int, other: int) -> bool:
    """Whether the program that shows `hwnd` was started by the one that shows `other`."""
    child, parent = wintypes.DWORD(), wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(child))
    user32.GetWindowThreadProcessId(other, ctypes.byref(parent))
    try:
        starter = psutil.Process(child.value).parent()
    except psutil.Error:
        return False
    return bool(starter and parent.value and starter.pid == parent.value)


def family(hwnd: int) -> list[int]:
    """A window with its open menus and dialogs, those first: Windows keeps them as windows of their own."""
    found, pid = [], wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

    @ENUM_PROC
    def each(other, _):
        if other == hwnd or not user32.IsWindowVisible(other):
            return True
        its = wintypes.DWORD()
        user32.GetWindowThreadProcessId(other, ctypes.byref(its))
        owner = user32.GetWindow(other, 4)  # 4 = its owner
        if owner == hwnd or owner in found or its.value == pid.value and window_class(other) in MENU_CLASSES:
            found.append(other)
        return True

    _check(user32.EnumWindows(each, 0))
    return [*found, hwnd]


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


def title_of(hwnd: int) -> str:
    return _names(hwnd)[0]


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


def link_target(link) -> str:
    """Where a shortcut points to; "" if it can't be read."""
    import comtypes
    from comtypes.client import CreateObject

    comtypes.CoInitialize()
    try:
        return str(CreateObject("WScript.Shell", dynamic=True).CreateShortcut(str(link)).TargetPath)
    except (OSError, comtypes.COMError):
        return ""
    finally:
        comtypes.CoUninitialize()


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


# ---- the recycle bin ----------------------------------------------------------------

class _Bin(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_ulong), ("size", ctypes.c_longlong), ("items", ctypes.c_longlong)]


def recycle_bin(drive: str) -> tuple[int, int]:
    """(bytes, things) in the recycle bin of a drive like "C:\\"."""
    info = _Bin(ctypes.sizeof(_Bin))
    result = shell32.SHQueryRecycleBinW(ctypes.c_wchar_p(drive), ctypes.byref(info))
    if result:
        raise OSError(f"Windows didn't say what's in the recycle bin ({result & 0xFFFFFFFF:#x})")
    return info.size, info.items


def empty_recycle_bin(drive: str) -> None:
    """For good. Only after a yes that named what's in it."""
    result = shell32.SHEmptyRecycleBinW(None, ctypes.c_wchar_p(drive), 0b111)  # no question, no progress window, no sound
    if result:
        raise OSError(f"Windows didn't empty the recycle bin ({result & 0xFFFFFFFF:#x})")
