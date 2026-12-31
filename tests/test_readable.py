"""Everyone can read it: every text Toby draws has enough contrast with what's behind it, whichever colors you chose."""

import threading
import time

import pytest
from test_overlay import hud_ov, ov, wait_until  # noqa: F401  (fixtures)

from toby import hud, theme
from toby.widgets import Chip


def behind(c, text: int, ground: str) -> str:
    """The color under the middle of this text: of the last filled shape drawn before it there."""
    x1, y1, x2, y2 = c.bbox(text)
    x, y = (x1 + x2) / 2, (y1 + y2) / 2
    for i in reversed([i for i in c.find_overlapping(x, y, x, y) if i in c.below]):
        if c.type(i) in ("rectangle", "polygon", "oval") and c.itemcget(i, "fill"):
            return c.itemcget(i, "fill")
    return ground


def pale(c, ground: str = theme.BG) -> set:
    found, c.below = set(), []
    for i in c.find_all():
        if c.type(i) == "text" and c.itemcget(i, "text").strip() and c.itemcget(i, "state") != "hidden":
            fg, bg = c.itemcget(i, "fill"), behind(c, i, ground)
            if theme.contrast(fg, bg) < theme.READABLE:
                found.add((c.itemcget(i, "text").replace("\u200a", "")[:40], fg, bg, round(theme.contrast(fg, bg), 1)))
        c.below.append(i)
    return found


def test_the_measure_itself():
    assert round(theme.contrast("#000000", "#ffffff"), 1) == 21 and theme.contrast("#123456", "#123456") == 1


def test_your_own_color_stays_unless_nobody_could_read_it():
    try:
        theme.use_palette("custom", "#FF9900")
        assert theme.ACCENT == "#ff9900"
        theme.use_palette("custom", "#000000")
        assert theme.contrast(theme.ACCENT, theme.SURFACE) >= theme.READABLE
    finally:
        theme.use_palette("cyan")


@pytest.fixture
def busy(hud_ov, monkeypatch):  # noqa: F811
    """A main screen with something on it: a question that waits, a done task, a note in the log."""
    monkeypatch.setattr(hud_ov.assistant, "handle", lambda text: ("Calendar is clear.", True))
    hud_ov._submit("check my calendar")
    assert wait_until(hud_ov, lambda: not hud_ov.busy and hud_ov.typing is None)
    threading.Thread(target=lambda: hud_ov.confirm("Toby wants to: close Word. Allow?"), daemon=True).start()
    assert wait_until(hud_ov, lambda: hud_ov.pending_confirm is not None)
    return hud_ov.hud


@pytest.mark.parametrize("palette", [*theme.PALETTES, "custom"])
def test_every_page(busy, palette, monkeypatch):
    theme.use_palette(palette, "#1a1a80")  # custom: a blue nobody could read on black
    now = time.time()
    found = {}
    try:
        for page in hud.PAGE_KEYS:
            busy.set_page(page)
            busy.opened = busy.card_new = now - 60  # nothing is fading in any more
            busy.scrambles.clear()
            busy.size = (0, 0)
            busy._draw()
            if bad := pale(busy.c):
                found[page] = bad
    finally:
        theme.use_palette("cyan")
    assert not found


def test_the_bar(ov):  # noqa: F811
    ov._show_settings()

    def every(widget):
        yield widget
        for child in widget.winfo_children():
            yield from every(child)

    bad = {(str(w.cget("text")), w.cget("fg"), w.cget("bg")) for w in every(ov.root)
           if w.winfo_class() == "Label" and w.cget("text") and theme.contrast(w.cget("fg"), w.cget("bg")) < theme.READABLE}
    assert not bad
    for chip in (w for w in every(ov.root) if isinstance(w, Chip)):
        text = next(i for i in chip.find_all() if chip.type(i) == "text")
        assert min(theme.contrast(chip.itemcget(text, "fill"), bg) for bg in (chip.fill, chip.hover)) >= theme.READABLE
