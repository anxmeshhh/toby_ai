"""Web pages in your browser (PL4). No real browser is read or touched."""

from types import SimpleNamespace as NS

import pytest
from test_hands import desk, toby  # noqa: F401  (fixtures)
from test_uia import NAMES, Element, show  # noqa: F401  (show: a fixture)

from toby import uia, winapi

WEB = 5


@pytest.fixture
def web(desk, monkeypatch):  # noqa: F811
    """You're in Brave, on a page. web.shared: whether it shows Toby that page."""
    desk.titles[WEB], desk.exes[WEB], desk.got[WEB] = "Lentil soup - Brave", "brave.exe", ""
    w = NS(shared=False)
    monkeypatch.setattr(winapi, "last_window", WEB)
    monkeypatch.setattr(uia, "shares_page", lambda hwnd: w.shared)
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
