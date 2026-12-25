"""Web pages in your browser (PL4). No real browser, shortcut or registry is read or touched."""

from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_hands import desk, toby  # noqa: F401  (fixtures)
from test_uia import NAMES, Element, show  # noqa: F401  (show: a fixture)

from toby import browser, config, uia, winapi

WEB = 5
BRAVE = Path(r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe")
default = browser.default  # the real one: conftest swaps it


@pytest.fixture
def web(desk, monkeypatch):  # noqa: F811
    """You're in Brave, on a page. web.shared: whether it shows Toby that page."""
    desk.titles[WEB], desk.exes[WEB], desk.got[WEB] = "Lentil soup - Brave", "brave.exe", ""
    w = NS(shared=False)
    monkeypatch.setattr(winapi, "last_window", WEB)
    monkeypatch.setattr(uia, "shares_page", lambda hwnd: w.shared)
    monkeypatch.setattr(uia, "read", lambda hwnd: "Soak the lentils first." if w.shared else "New tab\nReload\nBookmarks")
    monkeypatch.setattr(browser, "default", lambda: BRAVE)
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
    assert looks(tab, then=[Page(Element(name="Soak them"))])  # some start sharing after the first question


def test_when_it_cannot_look_it_does_not_blame_the_browser(monkeypatch):
    assert uia.shares_page(1) is True  # conftest: nothing can be read here


def test_a_shared_page_is_read(toby, web):  # noqa: F811
    web.shared = True
    assert toby.run_tool("read_window", {}) == "Window: Lentil soup - Brave\nSoak the lentils first."


def test_a_page_it_cannot_see_is_not_made_up_from_the_buttons(toby, web, desk, monkeypatch):  # noqa: F811
    said = toby.run_tool("read_window", {})
    assert said.startswith("error: Brave doesn't share its pages with me") and "Bookmarks" not in said
    assert "Select the part" in said and 'turn on "Read web pages"' in said
    config.save({"read_pages": True})
    assert "close all its windows once" in toby.run_tool("read_window", {})
    monkeypatch.setattr(browser, "default", lambda: None)  # the setting is only for the browser that opens your links
    assert "Read web pages" not in toby.run_tool("read_window", {})
    desk.selected[WEB] = "Soak them"
    assert toby.run_tool("read_window", {}).endswith("(only what they selected: the browser doesn't share the page itself)\nSoak them")


@pytest.mark.parametrize("command, found", [
    (rf'"{BRAVE}" --single-argument %1', BRAVE), (r"C:\Chrome\chrome.exe %1", Path(r"C:\Chrome\chrome.exe")),
    (r'"C:\Program Files\Mozilla Firefox\firefox.exe" -osint -url "%1"', None), (None, None)])
def test_the_browser_that_opens_your_links(monkeypatch, command, found):
    class Key(str):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

    def value(key, name):
        if command is None:
            raise FileNotFoundError
        return ("BraveHTML" if name == "ProgId" else command, 1)

    monkeypatch.setattr(browser.winreg, "OpenKey", lambda root, path: Key(path))
    monkeypatch.setattr(browser.winreg, "QueryValueEx", value)
    assert default() == found
