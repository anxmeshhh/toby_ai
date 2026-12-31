"""Change Windows settings in plain words: "turn on dark mode", "make my mouse faster".

A short list of settings that Toby can read, change and put back. For ones Windows gives apps no
proper way to change (text size, night light...), it opens the right Settings page and says so.
"""

from __future__ import annotations

import winreg
from functools import partial

from . import buddy, tools, winapi
from .tools import ToolError

_THEME = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
_EXPLORER = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced"
# setting: (what it's called, key, value names, number for on, number for off, what Windows uses if it's not set)
SWITCHES = {
    "dark_mode": ("dark mode", _THEME, ("AppsUseLightTheme", "SystemUsesLightTheme"), 0, 1, 1),
    "transparency": ("see-through effects", _THEME, ("EnableTransparency",), 1, 0, 1),
    "file_extensions": ("file endings like .pdf in File Explorer", _EXPLORER, ("HideFileExt",), 0, 1, 1),
    "hidden_files": ("hidden files in File Explorer", _EXPLORER, ("Hidden",), 1, 2, 2),
    "taskbar_left": ("the Start button on the left", _EXPLORER, ("TaskbarAl",), 0, 1, 1),
}
PAGES = {
    "pointer_size": ("the mouse pointer's size", "easeofaccess-mousepointer"),
    "text_size": ("the text size", "easeofaccess-display"),
    "night_light": ("night light", "nightlight"),
    "screen_timeout": ("when the screen turns off", "powersleep"),
    "wallpaper": ("the wallpaper", "personalization-background"),
}
SPEED_STEP, SLOWEST, FASTEST = 3, 1, 20  # Windows' own range; 10 is normal


def _read(key: str, name: str) -> int | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            return winreg.QueryValueEx(k, name)[0]
    except FileNotFoundError:
        return None


def _write(key: str, name: str, value: int | None) -> None:
    """None takes the value away again: it wasn't set before."""
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as k:
        if value is None:
            winreg.DeleteValue(k, name)
        else:
            winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, value)


def _put(key: str, values: dict[str, int | None]) -> None:
    for name, value in values.items():
        _write(key, name, value)
    winapi.settings_changed()


def _switch(setting: str, change: str) -> str:
    label, key, value_names, on, off, normal = SWITCHES[setting]
    if change not in ("on", "off"):
        raise ToolError(f"{label} can only be on or off")
    before = {n: _read(key, n) for n in value_names}
    after = dict.fromkeys(value_names, on if change == "on" else off)
    if {n: normal if v is None else v for n, v in before.items()} == after:
        return f"{label} is already {change}"

    try:
        _put(key, after)
    except OSError:  # never leave it half changed
        for name in value_names:
            if _read(key, name) != before[name]:
                _write(key, name, before[name])
        raise
    buddy.can_undo(partial(switch_back, setting, before, after))
    return f"turned {change} {label}" + (". Folders that are open may need F5" if "Explorer" in label else "")


def switch_back(setting: str, before: dict, after: dict) -> None:
    label, key, *_ = SWITCHES[setting]
    if {n: _read(key, n) for n in after} != after:
        raise ToolError(f"{label} was changed again since, so I left it")
    _put(key, before)


def _mouse_speed(change: str) -> str:
    if change not in ("more", "less"):
        raise ToolError("the mouse can go faster (more) or slower (less)")
    before = winapi.mouse_speed()
    after = max(SLOWEST, min(FASTEST, before + (SPEED_STEP if change == "more" else -SPEED_STEP)))
    if after == before:
        return f"the mouse is already as {'fast' if change == 'more' else 'slow'} as Windows allows"

    winapi.set_mouse_speed(after)
    buddy.can_undo(partial(mouse_back, before, after))
    return f"mouse speed is now {after} of {FASTEST} (it was {before})"


def mouse_back(before: int, after: int) -> None:
    if winapi.mouse_speed() != after:
        raise ToolError("the mouse speed was changed again since, so I left it")
    winapi.set_mouse_speed(before)


def _line(a: dict) -> str:
    setting, change = a.get("setting", ""), a.get("change", "")
    if setting in PAGES:
        return f"opening Windows Settings for {PAGES[setting][0]}"
    if setting == "mouse_speed":
        return f"making the mouse {'faster' if change == 'more' else 'slower'}"
    return f"turning {change} {SWITCHES[setting][0] if setting in SWITCHES else setting}"


@tools.tool("Change a Windows setting: dark mode, mouse speed, text size, night light...",
            {"setting": {"type": "string", "enum": [*SWITCHES, "mouse_speed", *PAGES]},
             "change": {"type": "string", "enum": ["on", "off", "more", "less"]}}, ["setting", "change"],
            describe=_line, risk="write")
def pc_setting(setting: str, change: str) -> str:
    if setting in PAGES:
        label, page = PAGES[setting]
        tools.launch("uri", f"ms-settings:{page}")
        return f"I can't change {label} myself, so nothing changed yet. I opened its Settings page for the user"
    return _mouse_speed(change) if setting == "mouse_speed" else _switch(setting, change)
