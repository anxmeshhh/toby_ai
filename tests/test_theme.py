"""One theme for every window."""

import re
from pathlib import Path

from toby import theme

TOBY = Path(theme.__file__).parent


def test_a_new_color_reaches_everything_that_reads_the_theme():
    theme.use_palette("amber")
    assert (theme.ACCENT, theme.TITLE) == theme.PALETTES["amber"] and theme.STATUS_COLOR["running"] == theme.ACCENT
    theme.use_palette("custom", "#FF00AA")
    assert theme.ACCENT == "#ff00aa"
    theme.use_palette("custom", "not a color")
    assert theme.ACCENT == theme.PALETTES["cyan"][0]


def test_no_window_keeps_its_own_copy_of_the_accent():
    """`from .theme import ACCENT` would stay the old color after you pick a new one."""
    for path in set(TOBY.rglob("*.py")) - {TOBY / "theme.py"}:
        for names in re.findall(r"from \.+theme import (\([^)]*\)|[^\n]*)", path.read_text(encoding="utf-8")):
            assert not re.search(r"\b(ACCENT|TITLE)\b", names), path.name


def test_the_fonts_toby_ships_are_there():
    assert len(list(theme.FONTS.glob("*.ttf"))) == 7
