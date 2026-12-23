"""Reading a window's text, against a pretend UI Automation. No real window is read."""

from types import SimpleNamespace as NS

import pytest

from toby import uia

REAL_CURSOR = uia.cursor  # conftest turns it off for every test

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


@pytest.fixture
def cursor_in(monkeypatch):
    """cursor_in(first, second): the element that has the cursor at each look."""
    def put(*looks):
        looks = list(looks)
        monkeypatch.setattr(uia.time, "sleep", lambda s: None)
        monkeypatch.setattr(uia, "_automation",
                            lambda: (NAMES, NS(GetFocusedElement=lambda: looks.pop(0) if len(looks) > 1 else looks[0])))
        return REAL_CURSOR()
    return put


def box(value=None, text=None, name="", password=False, read_only=False):
    """An element with a value, with only text (like a document), or with neither."""
    patterns = {"value": NS(QueryInterface=lambda k: NS(CurrentValue=value, CurrentIsReadOnly=read_only)),
                "text": NS(QueryInterface=lambda k: NS(DocumentRange=NS(GetText=lambda limit: text[:limit])))}
    has = {"value": value is not None, "text": text is not None}
    return NS(CurrentName=name, CurrentIsPassword=password, GetCurrentPattern=lambda k: patterns[k] if has[k] else None)


def test_sees_the_box_the_cursor_is_in(cursor_in):
    assert cursor_in(box("half a word", name="Search")) == ("Search", "half a word", False, False)
    assert cursor_in(box(text="a document")).text == "a document"
    assert cursor_in(box()).text is None  # the app doesn't say what's in it


def test_a_password_is_never_read(cursor_in):
    assert cursor_in(box("hunter2", password=True)) == ("", None, True, False)


def test_a_browser_gets_a_second_look(cursor_in):
    page = box("https://mail.example.com", read_only=True)
    assert cursor_in(page).locked
    assert cursor_in(page, box("", name="Message Body")) == ("Message Body", "", False, False)


def test_no_answer_means_unknown(monkeypatch):
    monkeypatch.setattr(uia, "_automation", lambda: (NAMES, NS(GetFocusedElement=lambda: None)))
    assert REAL_CURSOR() is None
