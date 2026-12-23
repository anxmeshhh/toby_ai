"""Reading a window's text, against a pretend UI Automation. No real window is read."""

from types import SimpleNamespace as NS

import pytest

from toby import uia

NAMES = NS(UIA_IsOffscreenPropertyId="offscreen", UIA_IsTextPatternAvailablePropertyId="has_text",
           UIA_ControlTypePropertyId="type", UIA_TextControlTypeId="label", UIA_TextPatternId="text",
           UIA_EditControlTypeId="edit", UIA_ValuePatternId="value", IUIAutomationValuePattern="value",
           IUIAutomationTextPattern="text", TreeScope_Subtree=7)


class Items(list):
    Length = property(len)
    GetElement = list.__getitem__


class Element:
    def __init__(self, text=None, name="", password=False, offscreen=False, gone=False):
        self.text, self.name, self.CurrentIsPassword, self.gone = text, name, password, gone
        self.props = {"offscreen": offscreen, "has_text": text is not None, "type": "label" if name else "other"}

    @property
    def CurrentName(self):
        return self.name

    def GetCurrentPattern(self, kind):
        if self.gone:
            raise RuntimeError("element not available")
        return self

    def QueryInterface(self, kind):
        return self

    def GetVisibleRanges(self):
        return Items([NS(GetText=lambda limit: self.text[:limit])])


@pytest.fixture
def show(monkeypatch):
    """show(*elements): what the pretend window contains. show(a, then=[b]): differs on the second look."""
    monkeypatch.setattr(uia.time, "sleep", lambda s: None)

    def _show(*elements, then=None):
        looks = [list(elements), then if then is not None else list(elements)]

        def find(scope, wanted):
            return Items(e for e in looks[0] if all(e.props.get(p) == v for p, v in wanted))

        def second_look(s):
            looks.pop(0)

        monkeypatch.setattr(uia.time, "sleep", second_look)
        auto = NS(CreatePropertyCondition=lambda p, v: [(p, v)], CreateAndCondition=lambda a, b: a + b,
                  ElementFromHandle=lambda hwnd: NS(FindAll=find))
        monkeypatch.setattr(uia, "_automation", lambda: (NAMES, auto))
    return _show


def test_reads_visible_text_once(show):
    page = "Traceback (most recent call last): KeyError: 'name' in app.py"
    show(Element(page), Element("KeyError: 'name'"), Element("scrolled away", offscreen=True))
    assert uia.read(1) == page


def test_error_popups_are_read_from_their_labels(show):
    show(Element(name="Cannot find msvcp140.dll."), Element(name="Reinstall the program."), Element())
    assert uia.read(1) == "Cannot find msvcp140.dll.\nReinstall the program."


def test_passwords_and_vanished_parts_are_skipped(show):
    show(Element("hunter2", password=True), Element("x", gone=True), Element("Wrong password"))
    assert uia.read(1) == "Wrong password"


def test_browsers_answer_on_the_second_look(show):
    show(then=[Element("404 not found")])
    assert uia.read(1) == "404 not found"


def test_an_app_that_shares_nothing_reads_as_empty(monkeypatch, show):
    show()
    assert uia.read(1) == ""

    def broken():
        raise RuntimeError("COM said no")

    monkeypatch.setattr(uia, "_automation", broken)
    assert uia.read(1) == ""


def edit(name, value="", focusable=True):
    e = Element(name=name)
    e.props["type"], e.CurrentValue, e.CurrentHasKeyboardFocus = "edit", value, False
    e.SetFocus = lambda: setattr(e, "CurrentHasKeyboardFocus", focusable)
    return e


def test_finds_the_message_box_but_not_the_search_box(show):
    show(edit("Search or start a new chat"), edit("To recipients"), edit("Type a message to Mom", "Type a message to Mom"))
    assert [(b.name, b.text) for b in uia.message_boxes(1)] == [("Type a message to Mom", "")]
    for name in ("Type a message", "Message Body", "Message body, press Alt+F10 to exit", "Type to Mom"):
        show(edit(name, " a draft "))
        assert [(b.name, b.text) for b in uia.message_boxes(1)] == [(name, "a draft")]


def test_focus_is_only_true_when_the_cursor_is_there(show):
    show(edit("Type a message"))
    assert uia.focus(uia.message_boxes(1)[0])
    show(edit("Type a message", focusable=False))
    box = uia.message_boxes(1)[0]
    uia.time.sleep = lambda s: None
    assert not uia.focus(box)
    assert not uia.focus(uia.Box("x", "", None))


def test_whose_chat_is_the_name_above_the_box(show, monkeypatch):
    def at(e, left, top, right, bottom):
        e.CurrentBoundingRectangle = NS(left=left, top=top, right=right, bottom=bottom)
        return e

    def label(name, *where):
        return at(Element(name=name), *where)

    box = uia.Box("Message", "", at(edit("Message"), 400, 900, 1000, 940))
    parts = [label("Signal", 10, 5, 60, 20), label("Boss", 80, 100, 200, 120),  # title bar, chat list
             label("Mom", 420, 60, 480, 80), label("Online", 420, 82, 480, 95), label("hi Boss", 420, 400, 600, 420)]

    def window(*elements):
        show(*elements)
        names, auto = uia._automation()
        root = auto.ElementFromHandle(1)
        root.CurrentBoundingRectangle = NS(left=0, top=0, right=1000, bottom=1000)
        monkeypatch.setattr(uia, "_automation", lambda: (names, NS(**{**vars(auto), "ElementFromHandle": lambda h: root})))

    window(*parts)
    assert uia.heading(1, box) == "Mom"
    window(parts[0], parts[1], parts[4])  # a message further down isn't a name
    assert uia.heading(1, box) == ""
    monkeypatch.setattr(uia, "_automation", None)
    assert uia.heading(1, box) == ""
