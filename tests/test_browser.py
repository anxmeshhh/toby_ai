"""Web pages in your browser (PL4). No real browser, shortcut or registry is read or touched."""

from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from test_hands import desk, toby  # noqa: F401  (fixtures)
from test_overlay import ov, texts  # noqa: F401
from test_uia import NAMES, Element, show  # noqa: F401  (show: a fixture)

from toby import browser, config, tools, uia, winapi

WEB = 5
BRAVE = Path(r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe")
default, shortcuts = browser.default, browser._shortcuts  # the real ones: conftest swaps them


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


# ---- the setting changes your shortcuts, and puts them back (PL4.2) ----------------------
# Real shortcut files, but only ones made here, in the test's own folder.

@pytest.fixture
def own(tmp_path, monkeypatch):
    """own.make(name, program, arguments) puts a shortcut in the pretend Start menu."""
    exe = tmp_path / "Brave Browser" / "brave.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    menu = tmp_path / "menu"
    menu.mkdir()

    def make(name, program=exe, arguments=""):
        import comtypes
        from comtypes.client import CreateObject
        from comtypes.persist import IPersistFile
        from comtypes.shelllink import IShellLinkW, ShellLink

        comtypes.CoInitialize()
        link = CreateObject(ShellLink, interface=IShellLinkW)
        link.SetPath(str(program))
        link.SetArguments(arguments)
        link.QueryInterface(IPersistFile).Save(str(menu / f"{name}.lnk"), True)
        return menu / f"{name}.lnk"

    monkeypatch.setattr(browser, "default", lambda: exe)
    monkeypatch.setattr(browser, "_shortcuts", lambda: sorted(menu.glob("*.lnk")))
    return NS(exe=exe, menu=menu, make=make)


def arguments(path):
    return browser._link(path)[0].GetArguments()


def test_on_adds_the_switch_and_off_puts_back_the_very_same_file(own):
    plain, work = own.make("Brave"), own.make("Work", arguments='--profile-directory="Profile  1"')
    other = own.make("Notes", program=own.exe.with_name("notes.exe"))
    before = {p: p.read_bytes() for p in (plain, work, other)}
    for _ in range(2):  # on when it's on already changes nothing more
        assert "Close all Brave windows once" in browser.turn_on() and "won't close it" in browser.turn_on()
    assert arguments(plain) == browser.SWITCH
    assert arguments(work) == f'{browser.SWITCH} --profile-directory="Profile  1"'
    assert other.read_bytes() == before[other]
    assert "as they were" in browser.turn_off()
    assert {p: p.read_bytes() for p in before} == before and not browser._kept()


def test_what_you_did_in_the_meantime_stays(own):
    changed, gone = own.make("Brave"), own.make("Old")
    yours = own.make("Mine", arguments=f"{browser.SWITCH} --incognito")
    was = yours.read_bytes()
    browser.turn_on()
    own.make("Brave", arguments=f"{browser.SWITCH} --incognito")  # you added a word to it
    gone.unlink()
    browser.turn_off()
    assert arguments(changed) == "--incognito" and not gone.exists()
    assert yours.read_bytes() == was  # you had put the switch there yourself


def test_a_copy_is_kept_before_anything_changes(own, monkeypatch):
    path = own.make("Brave")
    before = path.read_bytes()

    def crash(path, on):
        assert browser._kept()[str(path)]["before"]
        raise OSError("locked")

    monkeypatch.setattr(browser, "_set_switch", crash)
    browser.turn_on()
    assert path.read_bytes() == before
    assert "couldn't put 1 of your shortcuts back: Brave" in browser.turn_off() and browser._kept()  # it can try again


def test_it_says_when_there_is_nothing_to_change(own, monkeypatch):
    assert "found no Brave shortcut of your own" in browser.turn_on()
    monkeypatch.setattr(browser, "default", lambda: None)
    assert "only do this for Brave, Chrome, Edge or Vivaldi" in browser.turn_on()


def test_only_the_desktop_itself_is_searched(tmp_path, monkeypatch):
    desktop, roaming = tmp_path / "Desktop", tmp_path / "Roaming/Microsoft"
    places = [desktop / "a.lnk", desktop / "project/deep/b.lnk", roaming / "Windows/Start Menu/Programs/Brave/c.lnk",
              roaming / "Internet Explorer/Quick Launch/User Pinned/TaskBar/d.lnk"]
    for p in places:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.touch()
    monkeypatch.setenv("APPDATA", str(tmp_path / "Roaming"))
    monkeypatch.setattr(tools, "known_folder", lambda name: desktop)
    assert {p.name for p in shortcuts()} == {"a.lnk", "c.lnk", "d.lnk"}  # not all your folders on the desktop


def test_the_switch_in_settings(ov, own, monkeypatch):  # noqa: F811
    own.make("Brave")
    said = []
    monkeypatch.setattr(ov, "notice", said.append)
    assert not config.DEFAULTS["read_pages"]
    ov._show_settings()
    assert "Read web pages" in texts(ov) and "heavy ones can be slower" in texts(ov)
    ov._toggle_read_pages()
    assert ov.cfg["read_pages"] and config.load()["read_pages"] and "restarted your browser" in texts(ov)
    ov._toggle_read_pages()
    assert not ov.cfg["read_pages"] and "as they were" in said[-1]
    monkeypatch.setattr(browser, "default", lambda: None)  # Firefox: it stays off, and says why
    ov._toggle_read_pages()
    assert not ov.cfg["read_pages"] and "something else" in said[-1]
