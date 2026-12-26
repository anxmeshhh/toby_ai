"""Writing in an app's own text box: no keyboard, no window in front (MN5.2)."""

import ctypes
from types import SimpleNamespace

import pytest
from test_hands import NOTES, desk, toby  # noqa: F401  (fixtures)

from toby import buddy, driving, tools, winapi

find_box, REAL = winapi.text_box, winapi.user32
LONG = "Software testing\n\n" + "\n".join(f"{i}. Unit tests – “small”, नमस्ते 😀" for i in range(80))


@pytest.fixture
def page(desk, monkeypatch):  # noqa: F811
    """Notepad's page: page.text is what's in it."""
    p = SimpleNamespace(text="", box=501, garble=False)

    def write(box, text, keep=None):
        assert box == p.box
        p.text = (p.text if keep is None else keep) + (text[:3] if p.garble else text)

    monkeypatch.setattr(winapi, "text_box", lambda hwnd: p.box if hwnd == NOTES else 0)
    monkeypatch.setattr(winapi, "box_text", lambda box: p.text)
    monkeypatch.setattr(winapi, "write_box", write)
    return p


def test_a_long_text_goes_in_while_you_work(toby, desk, page, events, monkeypatch):  # noqa: F811
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 0.0)  # you're using the mouse all the time
    toby.cfg["write_actions"] = "auto"
    page.text, front = "my notes", desk.front
    assert toby.run_tool("type_into", {"window": "notepad", "text": LONG, "press_enter": True}) == "Typed into Notepad."
    assert page.text == "my notes\n" + LONG
    assert desk.front == front and not any(desk.got.values()) and not driving.now()
    assert not [e for e in events.log if e[0] == "confirm"]


def test_undo_takes_out_only_what_toby_wrote(desk, page):  # noqa: F811
    page.text = "my notes"
    tools.type_into("notepad", "more", box=page.box)
    back = buddy.take_undo()
    back()
    assert page.text == "my notes"
    tools.type_into("notepad", "more", box=page.box)
    page.text += " and yours"
    with pytest.raises(tools.ToolError, match="has changed since"):
        buddy.take_undo()()
    assert page.text == "my notes\nmore and yours"


def test_it_never_says_done_when_the_text_is_wrong(toby, page):  # noqa: F811
    page.garble = True
    assert "doesn't look right" in toby.run_tool("type_into", {"window": "notepad", "text": "good morning"})


@pytest.mark.parametrize("kids, found", [
    ([("RichEditD2DPT", 0x50000000, True)], 1),
    ([("Edit", 0x50000004, True)], 1),
    ([("Edit", 0x50000000, True)], 0),  # one line: a name, a search, an address
    ([("Edit", 0x50000024, True)], 0),  # a password
    ([("RichEdit20W", 0x50000800, True)], 0),  # only to read
    ([("RichEdit20W", 0x58000000, True)], 0),  # switched off
    ([("RichEditD2DPT", 0x50000000, False), ("RichEditD2DPT", 0x50000000, True)], 2),  # another tab is hidden
    ([("Edit", 0x50000004, True), ("Edit", 0x50000004, True)], 0),  # which one?
    ([("Chrome_RenderWidgetHostHWND", 0x50000000, True)], 0),
])
def test_which_boxes_it_uses(monkeypatch, kids, found):
    monkeypatch.setattr(winapi, "window_class", lambda h: kids[h - 1][0])
    monkeypatch.setattr(winapi, "user32", SimpleNamespace(
        EnumChildWindows=lambda hwnd, each, _: all(each(i, 0) for i in range(1, len(kids) + 1)),
        GetWindowLongW=lambda h, what: kids[h - 1][1], IsWindowVisible=lambda h: kids[h - 1][2]))
    assert find_box(7) == found


@pytest.mark.parametrize("kind", ["Edit", "RICHEDIT50W"])
def test_with_a_real_box_that_is_never_shown(monkeypatch, kind):
    monkeypatch.setattr(winapi, "user32", REAL)
    ctypes.WinDLL("msftedit.dll")
    box = REAL.CreateWindowExW(0, kind, "", 0x44, 0, 0, 300, 200, None, None, None, None)
    assert box
    try:
        winapi.write_box(box, "old 😀\ntext")
        before = winapi.box_text(box)
        winapi.write_box(box, "\n" + LONG)
        assert winapi.box_text(box) == before + "\n" + LONG == "old 😀\ntext\n" + LONG
        winapi.write_box(box, "", keep=before)
        assert winapi.box_text(box) == before
    finally:
        REAL.DestroyWindow(box)
