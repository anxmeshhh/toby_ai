"""Toby's look, in one place: every window takes its colors, fonts and sizes from here.

The accent is personal and can change while Toby runs, so read it as `theme.ACCENT` and `theme.TITLE`
each time you draw. `from .theme import ACCENT` would keep the old color.
"""

from __future__ import annotations

import ctypes
import re
import sys
from pathlib import Path

BG, GRID, PANEL, LINE = "#05080c", "#0c1820", "#0a1219", "#1d3a48"
SURFACE = "#0f1e28"  # the running task, the input, highlighted rows
TEXT, DIM, BADGE_LINE = "#cdebf2", "#7c9ba6", "#2a6f82"
AMBER, RED, VIOLET, MINT = "#f5a742", "#ff5a5a", "#a99bff", "#5fe0a0"
FAINT, HOVER = "#6d8a94", "#16303d"  # hints and quiet icons; a chip under the mouse
YES_FILL, YES_HOVER, NO_FILL, NO_HOVER = "#15261c", "#1c3426", "#2a1818", "#3a1f1f"  # Allow / Deny, GO ON / STOP
READABLE = 4.5  # the contrast every text has with what's behind it (WCAG AA); tests/test_readable.py measures it
# Personal colors: (accent, title). "custom" uses the color the user picked.
PALETTES = {"cyan": ("#3fd8f0", "#a8f2ff"), "blue": ("#4f8dff", "#b5ceff"), "amber": ("#f5a742", "#ffd9a8"),
            "mono": ("#d8e2e6", "#ffffff")}
ACCENT, TITLE = PALETTES["cyan"]
STATUS_COLOR = {"running": ACCENT, "queued": DIM, "waiting": AMBER, "paused": AMBER, "done": MINT, "failed": RED, "cancelled": DIM}

TASKS = (VIOLET, MINT, "#ff8fc7", "#7fb0ff", "#d9e26a")  # tasks side by side, after the first, which has your accent

MINI_W = 454  # the HUD's corner view
BAR_W, PAD = 640, 18  # the bar and its margin, at 100% scaling

# The first family the PC has is used. Chakra Petch, Saira and JetBrains Mono ship with Toby (OFL).
HEAD = ("Chakra Petch SemiBold", "Chakra Petch", "Bahnschrift SemiBold SemiConden", "Bahnschrift", "Segoe UI Semibold")
LIGHT = ("Saira SemiCondensed Light", "Bahnschrift Light SemiCondensed", "Bahnschrift Light", "Segoe UI Light")
BODY = ("Saira SemiCondensed", "Bahnschrift SemiCondensed", "Bahnschrift", "Segoe UI")
MONO = ("JetBrains Mono", "Cascadia Mono", "Consolas")
FONTS = Path(__file__).parent / "assets" / "fonts"
_fonts_loaded = False


def load_fonts() -> None:
    """Load Toby's own fonts for this process only: nothing is installed on the PC."""
    global _fonts_loaded
    if _fonts_loaded or sys.platform != "win32":
        return
    _fonts_loaded = True
    for ttf in FONTS.glob("*.ttf"):
        ctypes.windll.gdi32.AddFontResourceExW(str(ttf), 0x10, 0)  # 0x10 = FR_PRIVATE


def use_palette(name: str, custom: str = "") -> None:
    """Switch the accent colors everywhere (module-wide: drawing reads them each frame)."""
    global ACCENT, TITLE
    if name == "custom" and re.fullmatch(r"#[0-9a-fA-F]{6}", custom or ""):
        color = custom.lower()
        ACCENT = next(c for n in range(21) if contrast(c := blend(color, "#ffffff", n / 20), SURFACE) >= READABLE)  # a dark one, lighter
        TITLE = blend(ACCENT, "#ffffff", 0.55)
    else:
        ACCENT, TITLE = PALETTES.get(name, PALETTES["cyan"])
    STATUS_COLOR["running"] = ACCENT


def contrast(a: str, b: str) -> float:
    """How well one color reads on the other: 1 is not at all, 21 is black on white (WCAG)."""
    def light(color):
        parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        return sum(w * (p / 12.92 if p <= 0.03928 else ((p + 0.055) / 1.055) ** 2.4) for w, p in zip((0.2126, 0.7152, 0.0722), parts))

    low, high = sorted((light(a), light(b)))
    return (high + 0.05) / (low + 0.05)


def task_color(number: int) -> str:
    """The color of task 1, 2, 3 …, the same wherever it shows."""
    return (ACCENT, *TASKS)[(number - 1) % (len(TASKS) + 1)]


def blend(a: str, b: str, k: float) -> str:
    """Color between a and b (k=0 → a, 1 → b). tk has no transparency, so fades blend."""
    k = min(1.0, max(0.0, k))
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * k) for x, y in zip(pa, pb))


def spaced(text: str) -> str:
    """Letter-spaced capitals for titles (Tk has no letter-spacing, so hair spaces)."""
    return "\u200a".join(text)
