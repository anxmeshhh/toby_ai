"""Reading a window's text, against a pretend UI Automation. No real window is read."""

from types import SimpleNamespace as NS

import pytest

from toby import uia

REAL_CURSOR, REAL_NEEDS_YOU = uia.cursor, uia.needs_you  # conftest turns these off for every test

NAMES = NS(UIA_IsOffscreenPropertyId="offscreen", UIA_IsTextPatternAvailablePropertyId="has_text",
           UIA_ControlTypePropertyId="type", UIA_TextControlTypeId="label", UIA_TextPatternId="text",
           UIA_EditControlTypeId="edit", UIA_ValuePatternId="value", UIA_IsPasswordPropertyId="password", IUIAutomationValuePattern="value",
           IUIAutomationTextPattern="text", TreeScope_Subtree=7)


class Items(list):
    Length = property(len)
    GetElement = list.__getitem__


class Element:
    def __init__(self, text=None, name="", password=False, offscreen=False, gone=False):
        self.text, self.name, self.CurrentIsPassword, self.gone = text, name, password, gone
        self.props = {"offscreen": offscreen, "password": password, "has_text": text is not None, "type": "label" if name else "other"}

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
    return NS(CurrentName=name, CurrentIsPassword=password, CurrentControlType="document" if text else "edit",
              CurrentBoundingRectangle=NS(left=1, top=2, right=3, bottom=4),
              GetRuntimeId=lambda: (42, 7), GetCurrentPattern=lambda k: patterns[k] if has[k] else None)


def test_sees_the_box_the_cursor_is_in(cursor_in):
    assert cursor_in(box("half a word", name="Search")) == ("Search", "half a word", False, False, (42, 7), (1, 2, 3, 4))
    assert cursor_in(box(text="a document")).text == "a document"
    assert cursor_in(box()).text is None  # the app doesn't say what's in it


def test_a_password_is_never_read(cursor_in):
    assert cursor_in(box("hunter2", password=True)) == ("", None, True, False, (), (1, 2, 3, 4))


def test_a_browser_gets_a_second_look(cursor_in):
    page = box("https://mail.example.com", read_only=True)
    assert cursor_in(page).locked
    assert cursor_in(page, box("", name="Message Body")) == ("Message Body", "", False, False, (42, 7), (1, 2, 3, 4))


def test_no_answer_means_unknown(monkeypatch):
    monkeypatch.setattr(uia, "_automation", lambda: (NAMES, NS(GetFocusedElement=lambda: None)))
    assert REAL_CURSOR() is None


# ---- buttons (E2) ------------------------------------------------------------------

class Thing:
    """A button, menu, tab... `ways`: what the app lets you do with it."""

    def __init__(self, name, kind="Button", ways=("Invoke",), rect=(0, 0, 10, 10), on=True, leaf=False):
        self.CurrentName, self.CurrentControlType, self.CurrentIsEnabled = name, kind, on
        self.CurrentBoundingRectangle = NS(**dict(zip(("left", "top", "right", "bottom"), rect)))
        self.ways, self.did = ways, []
        self.CurrentExpandCollapseState = 3 if leaf else 0
        self.CurrentDefaultAction = "Press"
        self.CurrentToggleState, self.CurrentIsSelected, self.row, self.states = 0, False, [self], 2

    def GetRuntimeId(self):
        return (id(self),)

    def Collapse(self):
        self.CurrentExpandCollapseState = 0

    def GetCurrentPattern(self, kind):
        return self if kind in self.ways else None

    def QueryInterface(self, kind):
        return self

    def __getattr__(self, act):  # Invoke(), Toggle(), Select()...
        if act not in ("Invoke", "Toggle", "Select", "Expand", "DoDefaultAction"):
            raise AttributeError(act)

        def do():
            self.did.append(act)
            if act == "Toggle":
                self.CurrentToggleState = (self.CurrentToggleState + 1) % self.states
            elif act == "Expand":
                self.CurrentExpandCollapseState = 1
            elif act == "Select":
                for other in self.row:
                    other.CurrentIsSelected = other is self
        return do


@pytest.fixture
def window_with(monkeypatch):
    """window_with(*things): what the pretend window contains."""
    def put(*things):
        names = NS(TreeScope_Subtree=7, UIA_IsOffscreenPropertyId="offscreen", UIA_NamePropertyId="name",
                   PropertyConditionFlags_IgnoreCase=1, PropertyConditionFlags_MatchSubstring=2,
                   ExpandCollapseState_LeafNode=3, **{f"UIA_{k}ControlTypeId": k for k in uia.KINDS},
                   **{f"{a}{k}Pattern{b}": k for k in ("Invoke", "Toggle", "SelectionItem", "ExpandCollapse",
                                                       "LegacyIAccessible") for a, b in (("UIA_", "Id"), ("IUIAutomation", ""))})

        def named(prop, name, flags):
            assert flags == 3
            return [name.lower()]

        auto = NS(CreatePropertyCondition=lambda p, v: [], CreateAndCondition=lambda a, b: a + b,
                  CreatePropertyConditionEx=named, ElementFromHandle=lambda hwnd: NS(
                      FindAll=lambda scope, wanted: Items(t for t in things if all(n in t.CurrentName.lower() for n in wanted))))
        monkeypatch.setattr(uia, "_automation", lambda: (names, auto))
    return put


def test_finds_buttons_by_name(window_with):
    window_with(Thing("File", "MenuItem"), Thing("Save As...", "MenuItem"), Thing("Save", "Button"), Thing("a file", "Image"),
                Thing("Save copy", on=False))
    assert [c.name for c in uia.controls([1])] == ["File", "Save As...", "Save"]
    assert [c.name for c in uia.matching("save", uia.controls([1], "save"))] == ["Save"]
    assert [c.name for c in uia.matching("save as", uia.controls([1], "save as"))] == ["Save As..."]
    assert [c.name for c in uia.matching("sav", uia.controls([1], "sav"))] == ["Save As...", "Save"]  # Toby asks which


def test_a_button_in_a_row_of_the_same_name_is_one_button(window_with):
    window_with(Thing("Export", "ListItem", rect=(0, 0, 100, 20)), Thing("Export", rect=(5, 5, 50, 15)))
    assert len(uia.matching("export", uia.controls([1], "export"))) == 1
    window_with(Thing("Export", rect=(0, 0, 100, 20)), Thing("Export", rect=(0, 50, 100, 70)))
    assert len(uia.matching("export", uia.controls([1], "export"))) == 2


@pytest.mark.parametrize("thing, act, did", [
    (Thing("Export"), "Invoke", "pressed"),
    (Thing("File", "MenuItem", ("Invoke", "ExpandCollapse")), "Expand", "opened"),
    (Thing("Exit", "MenuItem", ("Invoke", "ExpandCollapse"), leaf=True), "Invoke", "pressed"),
    (Thing("Bold", "CheckBox", ("Toggle",)), "Toggle", "switched"),
    (Thing("Home", "TabItem", ("SelectionItem", "LegacyIAccessible")), "Select", "chose"),
    (Thing("Old", "Button", ("LegacyIAccessible",)), "DoDefaultAction", "pressed"),
])
def test_presses_each_kind_its_own_way(window_with, thing, act, did):
    window_with(thing)
    assert uia.press(uia.controls([1])[0]) == did and thing.did == [act]


def test_a_button_without_any_way_is_left_alone(window_with):
    thing = Thing("Odd", ways=())
    window_with(thing)
    assert uia.press(uia.controls([1])[0]) == "" and not thing.did


@pytest.mark.parametrize("page, why", [
    ("Verify you are human by completing the action below.", "human"), ("I'm not a robot", "human"),
    ("Enter the 6-digit code we sent to your phone", "code"), ("Two-factor authentication", "code"),
    ("Enter your zip code", "code"),  # a wrong guess only costs you a "go on"
    ("Shopping list: eggs, code review at 5", ""),
    ("Your verification code is 1234. " * 100 + "enter the code", ""),  # a chat about codes
])
def test_notices_pages_that_are_for_you(show, page, why):
    show(Element(page))
    assert why in REAL_NEEDS_YOU(1) and bool(why) == bool(REAL_NEEDS_YOU(1))


def test_a_password_box_means_a_login_in_any_language(show):
    show(Element("Anmelden"), Element("", password=True))
    assert REAL_NEEDS_YOU(1) == "it asks for your password"


def test_a_window_that_cannot_be_read_is_no_login(monkeypatch):
    monkeypatch.setattr(uia, "_automation", lambda: (NAMES, None))
    assert REAL_NEEDS_YOU(1) == ""


def test_puts_old_text_back_only_if_nobody_changed_it(show):
    e = edit("Notes", "hello there")
    e.GetRuntimeId = lambda: (42, 7)
    e.SetValue = lambda text: setattr(e, "CurrentValue", text)
    show(e)
    assert "changed since" in uia.put_text(1, (42, 7), "hello", "") and e.CurrentValue == "hello there"
    assert "isn't on screen" in uia.put_text(1, (42, 8), "hello there", "hello")
    assert uia.put_text(1, (42, 7), "hello there", "hello") == "" and e.CurrentValue == "hello"
    e.SetValue = lambda text: None
    assert "didn't take" in uia.put_text(1, (42, 7), "hello", "")


def press_with_undo(name):
    """Press it like tools.press_button does. Returns what's needed to undo it."""
    control = uia.matching(name, uia.controls([1], name))[0]
    before = uia.state(control, uia.kind_of_press(control), [1])
    did = uia.press(control)
    return did, before, uia.state(control, did, [1])


@pytest.mark.parametrize("thing, attribute", [
    (Thing("Bold", "CheckBox", ("Toggle",)), "CurrentToggleState"),
    (Thing("Options", "MenuItem", ("ExpandCollapse",)), "CurrentExpandCollapseState"),
])
def test_ticks_and_menus_go_back(window_with, thing, attribute):
    window_with(thing)
    undo = press_with_undo(thing.CurrentName.lower())
    assert getattr(thing, attribute) == 1
    assert uia.press_back([1], *undo) == "" and getattr(thing, attribute) == 0
    assert "changed again" in uia.press_back([1], *undo) and getattr(thing, attribute) == 0
    window_with()
    assert "isn't on screen" in uia.press_back([1], *undo)


def test_a_tick_box_with_three_states_goes_back(window_with):
    box = Thing("All", "CheckBox", ("Toggle",))
    box.states = 3
    window_with(box)
    assert uia.press_back([1], *press_with_undo("all")) == "" and box.CurrentToggleState == 0


def test_the_earlier_tab_comes_back(window_with):
    home, view = (Thing(n, "TabItem", ("SelectionItem",), rect=(x, 0, x + 9, 9)) for n, x in (("Home", 0), ("View", 10)))
    home.row = view.row = [home, view]
    home.CurrentIsSelected = True
    window_with(home, view)
    undo = press_with_undo("view")
    assert view.CurrentIsSelected and not home.CurrentIsSelected
    assert uia.press_back([1], *undo) == "" and home.CurrentIsSelected


def test_a_plain_button_has_no_way_back(window_with):
    thing = Thing("Export")
    window_with(thing)
    assert press_with_undo("export") == ("pressed", None, None) and thing.did == ["Invoke"]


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
