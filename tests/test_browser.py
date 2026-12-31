"""Web pages in your browser (PL4). No real browser is read or touched."""

from types import SimpleNamespace as NS

import pytest
from test_driving import Buttons
from test_hands import desk, toby  # noqa: F401  (fixtures)
from test_uia import NAMES, REAL_NEEDS_YOU, Element, show  # noqa: F401  (show: a fixture)

from toby import driving, trust, uia, winapi

WEB = 5


@pytest.fixture
def web(desk, monkeypatch):  # noqa: F811
    """You're in Brave, on a page. web.shared: whether it shows Toby that page."""
    desk.titles[WEB], desk.exes[WEB], desk.got[WEB] = "Lentil soup - Brave", "brave.exe", ""
    w = NS(shared=False)
    monkeypatch.setattr(winapi, "last_window", WEB)
    monkeypatch.setattr(uia, "shares_page", lambda hwnd: w.shared)
    monkeypatch.setattr(winapi, "minimized", lambda hwnd: False)
    monkeypatch.setattr(uia, "read", lambda hwnd: "Soak the lentils first." if w.shared else "New tab\nReload\nBookmarks")
    return w


# ---- does it share its page? (PL4.1) ---------------------------------------------------

class Page(Element):
    def __init__(self, *inside, **kw):
        super().__init__(**kw)
        self.props["type"], self.inside = "document", inside

    def FindFirst(self, scope, wanted):
        return self.inside[0] if self.inside else None


@pytest.fixture
def looks(show, monkeypatch):  # noqa: F811
    for name, value in {"UIA_DocumentControlTypeId": "document", "TreeScope_Descendants": 4}.items():
        monkeypatch.setattr(NAMES, name, value, raising=False)

    def look(*elements, **kw):
        show(*elements, **kw)
        uia._automation()[1].CreateTrueCondition = lambda: True
        return uia.shares_page(1)
    return look


def test_a_page_is_shared_when_there_is_something_in_it(looks):
    tab = Element(name="Lentil soup")
    assert looks(tab, Page(Element(name="Soak them")))
    assert not looks(tab) and not looks(tab, Page())  # only the browser's own parts, or an empty shell


def test_nothing_at_first_and_the_page_on_the_second_look(looks):
    tab = Element(name="Lentil soup")
    assert looks(tab, then=[tab, Page(Element(name="Soak them"))])
    assert looks(tab, Page(), then=[tab, Page(Element(name="Soak them"))])
    assert not looks(tab, then=[tab])  # still asleep


def test_when_it_cannot_look_it_does_not_blame_the_browser(monkeypatch):
    assert uia.shares_page(1) is True  # conftest: nothing can be read here


def test_a_shared_page_is_read(toby, web):  # noqa: F811
    web.shared = True
    assert toby.run_tool("read_window", {}) == "Window: Lentil soup - Brave\nSoak the lentils first."


def test_a_page_it_cannot_see_is_not_made_up_from_the_buttons(toby, web, desk):  # noqa: F811
    said = toby.run_tool("read_window", {})
    assert said.startswith("error: I can't see the page in Brave") and "bring it to the front, or select the part" in said and "Bookmarks" not in said
    desk.selected[WEB] = "Soak them"
    assert toby.run_tool("read_window", {}).endswith("(only what they selected: the browser doesn't share the page itself)\nSoak them")


def test_a_click_that_worked_brings_in_nothing_foreign(toby, web, desk, monkeypatch):  # noqa: F811
    page = Buttons(monkeypatch, "Next page")
    said = toby.run_tool("click_button", {"button": "next page"})
    assert page.pressed == ["Next page"] and said.startswith("Clicked") and not trust.has_read([{"role": "tool", "content": said}])


# ---- a site that's open already (PL4.4) --------------------------------------------------

@pytest.fixture
def tabbed(web, desk, monkeypatch):  # noqa: F811
    """Brave with a few tabs. tabbed.stuck: pressing one does nothing."""
    names = ["Lentil soup", "(3) Rain sounds - YouTube", "Inbox (4) - me@x.com - Gmail", "YouTube Music", "lentils.com - Google Search"]
    t = NS(names=names, pressed=[], stuck=False)

    def press(tab):
        t.pressed.append(tab.name)
        if not t.stuck:
            desk.titles[WEB] = f"{tab.name} - Brave"

    monkeypatch.setattr(winapi, "app_windows", lambda: [w for w in desk.windows() if w.hwnd == WEB])
    monkeypatch.setattr(uia, "tabs", lambda hwnd: [uia.Control(n, "TabItem", (0, 0, 9, 9), None) for n in t.names])
    monkeypatch.setattr(uia, "press", press)
    return t


@pytest.mark.parametrize("ask, tab", [
    ({"url": "youtube"}, "(3) Rain sounds - YouTube"), ({"url": "gmail"}, "Inbox (4) - me@x.com - Gmail"),
    ({"url": "https://www.youtube.com/"}, "(3) Rain sounds - YouTube")])
def test_goes_to_the_tab_instead_of_opening_it_again(toby, tabbed, desk, pc, ask, tab):  # noqa: F811
    said = toby.run_tool("open_web", ask)
    assert "It was open already" in said and tab not in said and "can't see the page" in said  # the page wrote its title
    assert tabbed.pressed == [tab] and desk.front == WEB and not pc.browser


@pytest.mark.parametrize("ask", [
    {"url": "github"},  # not open
    {"url": "google"}, {"url": "lentils.com"},  # an old search for it isn't the site
    {"url": "https://www.youtube.com/watch?v=1"}, {"query": "lofi", "site": "youtube"},  # a page inside it: which tab has that?
    {"url": "https://inbox.example.com"}])
def test_otherwise_it_opens_a_new_one(toby, tabbed, pc, ask):  # noqa: F811
    assert "in the browser" in toby.run_tool("open_web", ask) and len(pc.browser) == 1 and not tabbed.pressed


@pytest.mark.parametrize("trouble", ["stuck", "gone", "refused"])
def test_a_tab_it_cannot_get_to_is_opened_the_usual_way(toby, tabbed, desk, pc, monkeypatch, trouble):  # noqa: F811
    tabbed.stuck, desk.refuse_focus = trouble == "stuck", trouble == "refused"
    if trouble == "gone":
        monkeypatch.setattr(uia, "press", lambda tab: [][0])
    assert "opened https://www.youtube.com" in toby.run_tool("open_web", {"url": "youtube"}) and len(pc.browser) == 1


def test_tabs_drawn_by_a_page_are_not_the_browsers(show, monkeypatch):  # noqa: F811
    for name, value in {"UIA_DocumentControlTypeId": "document", "UIA_TabItemControlTypeId": "tab"}.items():
        monkeypatch.setattr(NAMES, name, value, raising=False)

    def at(kind, name, *rect):
        e = Element(name=name)
        e.GetRuntimeId = lambda: (1, *rect)
        e.props["type"], e.CurrentBoundingRectangle = kind, NS(**dict(zip(("left", "top", "right", "bottom"), rect)))
        return e

    show(at("tab", "GitHub", 0, 0, 200, 30), at("document", "Lentil soup", 0, 60, 900, 700), at("tab", "YouTube", 20, 80, 90, 100))
    assert [(t.name, t.id) for t in uia.tabs(1)] == [("GitHub", (1, 0, 0, 200, 30))]
    monkeypatch.setattr(uia, "_automation", None)
    assert uia.tabs(1) == []


# ---- a sign-in page is yours (PL4.5) -----------------------------------------------------

def field(name):
    e = Element(name=name)
    e.props["type"] = "edit"
    return e


@pytest.mark.parametrize("page, boxes, why", [
    ("Sign in\nUse your Google Account\nForgot email?", ["Email or phone"], "it asks you to sign in"),
    ("Log in to GitHub", ["Username or email address"], "it asks you to sign in"),
    ("Sign in\nto continue to Outlook", ["Email, phone, or Skype"], "it asks you to sign in"),
    ("Lentil soup. Log in. Get a recipe every week", ["Email"], ""),  # a newsletter, with a link to log in
    ("Sign in to save this recipe. Soak the lentils first.", ["Search recipes"], ""),
    ("Sign in to GitHub " + "and read the mail about it " * 80, ["Email"], "")])  # a long page only talks about it
def test_a_sign_in_that_asks_who_you_are_first(show, page, boxes, why):  # noqa: F811
    show(Element(page), *map(field, boxes))
    assert REAL_NEEDS_YOU(1) == why


def test_a_sign_in_page_is_handed_over_before_anything_is_pressed(toby, web, show, desk, monkeypatch):  # noqa: F811
    """On a page the browser shares: it says "your turn", and goes on with the page that comes after it."""
    form = [Element("Sign in\nUse your Google Account"), field("Email or phone")]
    show(*form)
    turns, pressed = [], []

    def you_signed_in(why, done):
        turns.append((why, done, list(pressed)))
        show(Element("Welcome back. Your orders are below."))

    monkeypatch.setattr(uia, "needs_you", REAL_NEEDS_YOU)
    monkeypatch.setattr(driving, "your_turn", you_signed_in)
    monkeypatch.setattr(uia, "controls", lambda hwnds, name="": [uia.Control("Orders", "Hyperlink", (0, 0, 9, 9), None)])
    monkeypatch.setattr(uia, "kind_of_press", lambda control: "pressed")
    monkeypatch.setattr(uia, "press", lambda control: pressed.append(control.name) or "pressed")
    assert toby.run_tool("click_button", {"button": "Orders", "window": "brave"}).startswith("Clicked")
    assert turns == [("Brave: it asks you to sign in", "pressed nothing", [])] and pressed == ["Orders"]


def test_which_tab_is_showing(monkeypatch):
    def tab(on):
        return uia.Control("x", "TabItem", (0, 0, 9, 9), NS(GetCurrentPattern=lambda kind: NS(
            QueryInterface=lambda wanted: NS(CurrentIsSelected=on))))

    for name in ("UIA_SelectionItemPatternId", "IUIAutomationSelectionItemPattern"):
        monkeypatch.setattr(NAMES, name, name, raising=False)
    monkeypatch.setattr(uia, "_automation", lambda: (NAMES, None))
    row = [tab(0), tab(1)]
    assert uia.chosen(row) is row[1] and uia.chosen([tab(0)]) is None and uia.chosen([uia.Control("x", "TabItem", (), None)]) is None
