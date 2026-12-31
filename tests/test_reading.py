"""Reading a window you name (XA1). A pretend desktop and pretend pages: no real window is read or touched."""

import sys
from types import SimpleNamespace as NS

import pytest
from test_browser import WEB
from test_hands import NOTES, TERM, asked, desk, toby  # noqa: F401  (fixtures)
from test_uia import NAMES, Element, show  # noqa: F401  (show: a fixture)

import toby as package
from toby import claims, reading, tools, trust, uia, winapi
from toby.tools import ToolError

SHOP = "Pay us a visit. 12 Baker Street, London"


@pytest.fixture
def chrome(desk, monkeypatch):  # noqa: F811
    """You're in Notepad; Chrome is behind it. chrome.asleep: its page only shows up in front."""
    desk.titles[WEB], desk.exes[WEB], desk.got[WEB] = "Shop - Google Chrome", "chrome.exe", ""
    desk.front = NOTES
    c = NS(asleep=False, minimized=False, text=SHOP, whole="", was_front=[])

    def awake(hwnd):
        return not c.asleep or desk.front == WEB

    def read(hwnd):
        c.was_front.append(desk.front)
        return {WEB: c.text if awake(WEB) else "New tab\nReload", NOTES: "ideas"}.get(hwnd, "")

    def put_back(hwnd, before):
        c.minimized, desk.front = True, NOTES

    monkeypatch.setattr(winapi, "app_windows", desk.windows)
    monkeypatch.setattr(uia, "tabs", lambda hwnd: [])
    monkeypatch.setattr(uia, "shares_page", awake)
    monkeypatch.setattr(uia, "read", read)
    monkeypatch.setattr(uia, "whole", lambda hwnd: c.whole if hwnd == WEB and awake(WEB) else "")
    monkeypatch.setattr(winapi, "minimized", lambda hwnd: c.minimized)
    monkeypatch.setattr(winapi, "placement", lambda hwnd: "down there")
    monkeypatch.setattr(winapi, "put_back", put_back)
    return c


# ---- a window you name (XA1.1) -------------------------------------------------------------------

def test_reads_chrome_while_you_are_somewhere_else(toby, desk, chrome, events):  # noqa: F811
    said = toby.run_tool("read_window", {"window": "chrome"})
    assert said == f"Window: Shop - Google Chrome\n{SHOP}" and desk.front == NOTES and chrome.was_front == [NOTES]
    assert not asked(events) and not any(desk.got.values())  # no question and no key
    assert "ideas" in toby.run_tool("read_window", {})  # without a name: where you are


def test_a_sleeping_page_comes_up_for_a_moment(toby, desk, chrome):  # noqa: F811
    chrome.asleep = True
    assert SHOP in toby.run_tool("read_window", {"window": "Chrome"})
    assert chrome.was_front == [WEB] and desk.front == NOTES  # and you're back where you were


def test_a_minimized_one_goes_down_again(toby, desk, chrome):  # noqa: F811
    chrome.asleep = chrome.minimized = True
    assert SHOP in toby.run_tool("read_window", {"window": "chrome"})
    assert chrome.minimized and desk.front == NOTES


def test_it_waits_for_your_pause(toby, desk, chrome, monkeypatch):  # noqa: F811
    chrome.asleep = True
    waited = []
    monkeypatch.setattr(reading.driving, "wait_for_pause", lambda done: waited.append(desk.front))
    toby.run_tool("read_window", {"window": "chrome"})
    assert waited == [NOTES]


def test_an_app_that_shares_nothing_is_not_guessed_at(toby, desk, chrome):  # noqa: F811
    desk.titles[9], desk.exes[9], desk.selected[9] = "Odd game", "odd.exe", "something"
    said = toby.run_tool("read_window", {"window": "odd game"})
    assert said.startswith("error: I can't see into Odd game") and desk.front == NOTES  # no Ctrl+C in a window you're not in
    assert "no open window" in toby.run_tool("read_window", {"window": "photoshop"})
    desk.refuse_focus = chrome.asleep = True
    assert "wouldn't let me bring" in toby.run_tool("read_window", {"window": "chrome"})


def test_a_terminal_shows_its_end(toby, desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(uia, "read", lambda hwnd: "START" + "." * 9000 + "END")
    said = toby.run_tool("read_window", {"window": "PS C:"})
    assert "END" in said and "START" not in said and winapi.last_window != TERM


def test_what_it_says_is_text_from_others(chrome):
    call = {"function": {"name": "read_window", "arguments": '{"window": "chrome"}'}}
    assert trust.has_read([{"role": "assistant", "content": "", "tool_calls": [call]}])


def test_another_task_that_uses_that_window_waits(chrome):
    assert claims.of("read_window", {"window": "chrome"}) & claims.of("type_into", {"window": "shop"})


# ---- all of it, not just the part you see (XA1.2) ------------------------------------------------

LONG = f"{SHOP}\n" + "Lamps and chairs. " * 600 + "\nThe delivery costs 4 euros."


@pytest.fixture
def carry(monkeypatch):
    """A pretend carry.py. carry.kept: what was handed to it."""
    kept = []

    def keep(kind, value, label, source):
        if "password" in str(value):
            raise ToolError("there's something like a password in it")
        kept.append((kind, value, label, source))
        return len(kept)

    fake = NS(kept=kept, keep=keep, line=lambda n: f"[[item {n}]] {kept[n - 1][0]}")
    monkeypatch.setitem(sys.modules, "toby.carry", fake)
    monkeypatch.setattr(package, "carry", fake, raising=False)
    return fake


def test_what_is_scrolled_away_is_read_too(toby, desk, chrome):  # noqa: F811
    chrome.whole = f"{SHOP}\nOpen on Sunday"
    assert toby.run_tool("read_window", {"window": "chrome"}).startswith(f"Window: Shop - Google Chrome\n{chrome.whole}")
    chrome.whole = "Pay us"  # less than what's in view: then that counts
    assert SHOP in toby.run_tool("read_window", {"window": "chrome"})


def test_a_long_page_says_how_much_more_there_is(toby, desk, chrome, monkeypatch):  # noqa: F811
    chrome.whole = LONG
    said = toby.run_tool("read_window", {"window": "chrome"})
    assert SHOP in said and "delivery" not in said and f"{len(LONG)} letters, 3 parts" in said
    assert "delivery costs 4" in toby.run_tool("read_window", {"window": "chrome", "part": 3})
    assert "only 3 parts" in toby.run_tool("read_window", {"window": "chrome", "part": 9})
    monkeypatch.setattr(reading.filework, "_fitting", lambda question, text: f"{question}: 4 euros" if text == LONG else "")
    assert "delivery: 4 euros" in toby.run_tool("read_window", {"window": "chrome", "find": "delivery"})


def test_all_of_it_can_be_handed_on(toby, desk, chrome, carry):  # noqa: F811
    chrome.whole = LONG
    assert toby.run_tool("read_window", {"window": "chrome"}).endswith("\n[[item 1]] text")
    assert carry.kept == [("text", LONG, "", "Google Chrome: Shop")]
    chrome.whole = f"{SHOP}, password: rosebud"
    said = toby.run_tool("read_window", {"window": "chrome"})
    assert SHOP in said and "[[item" not in said and len(carry.kept) == 1  # read, but not picked up


def test_the_ai_gets_all_that_was_read(toby):  # noqa: F811
    from toby import brain

    assert brain.LONG_OUTPUT["read_window"] >= tools.WINDOW_CHARS + 600  # the note about the rest, and the item


# ---- which tab you mean (XA1.3) ------------------------------------------------------------------

PAGES = {"Shop": SHOP, "Inbox (4) - Gmail": "Kim: see you at 5", "Lamps - Shop": "Lamps cost 9", "Lamps - Wikipedia": "A lamp gives light"}


@pytest.fixture
def tabs(desk, chrome, monkeypatch):  # noqa: F811
    """Chrome with four tabs, "Shop" is showing. tabs.went: where it went. tabs.stuck: pressing does nothing."""
    t = NS(went=[], stuck=False, gone=[], on_read=lambda: None)

    def press(tab):
        t.went.append(tab.name)
        if not t.stuck:
            desk.titles[WEB] = f"{tab.name} - Google Chrome"

    def showing():
        return desk.titles[WEB].removesuffix(" - Google Chrome")

    def read(hwnd):
        said = PAGES[showing()] if hwnd == WEB else "ideas"
        t.on_read()
        return said

    monkeypatch.setattr(uia, "tabs", lambda hwnd: [uia.Control(n, "TabItem", (0, 0, 9, 9), None, (n,)) for n in PAGES
                                                   if n not in t.gone] if hwnd == WEB else [])
    monkeypatch.setattr(uia, "chosen", lambda row: next((c for c in row if c.name == showing()), None))
    monkeypatch.setattr(uia, "press", press)
    monkeypatch.setattr(uia, "read", read)
    return t


@pytest.mark.parametrize("name", ["gmail", "the Gmail tab", "my inbox tab"])
def test_reads_another_tab_and_goes_back(toby, desk, tabs, name):  # noqa: F811
    said = toby.run_tool("read_window", {"window": name})
    assert said == "Window: Inbox (4) - Gmail - Google Chrome\nKim: see you at 5"
    assert tabs.went == ["Inbox (4) - Gmail", "Shop"] and desk.front == NOTES and not any(desk.got.values())


def test_the_tab_that_is_showing_needs_no_switch(toby, desk, tabs):  # noqa: F811
    desk.titles[WEB] = "Inbox (4) - Gmail - Google Chrome"
    assert "Kim" in toby.run_tool("read_window", {"window": "gmail tab"}) and not tabs.went


def test_several_tabs_that_fit_are_a_question(toby, desk, tabs):  # noqa: F811
    said = toby.run_tool("read_window", {"window": "lamps tab"})
    assert "2 tabs fit" in said and "Lamps - Wikipedia" in said and not tabs.went
    assert trust.has_read([{"role": "tool", "content": said}])  # those titles were written by others
    assert "Lamps cost 9" in toby.run_tool("read_window", {"window": "lamps shop"})


def test_a_tab_that_is_not_there(toby, desk, tabs):  # noqa: F811
    assert "no open window matching" in toby.run_tool("read_window", {"window": "recipes tab"})
    tabs.stuck = True
    assert "didn't go to that tab, so I read nothing" in toby.run_tool("read_window", {"window": "gmail"})
    win = winapi.window(WEB)
    assert "just closed" in str(pytest.raises(ToolError, reading.read_window, "gmail", win=win, tab=("gone",)).value)


def test_a_tab_you_went_to_meanwhile_stays(toby, desk, tabs):  # noqa: F811
    tabs.on_read = lambda: desk.titles.update({WEB: "Lamps - Shop - Google Chrome"})
    assert "Kim" in toby.run_tool("read_window", {"window": "gmail"})
    assert tabs.went == ["Inbox (4) - Gmail"]


def test_a_tab_keeps_the_other_tasks_out_of_the_browser(tabs):
    assert claims.of("read_window", {"window": "gmail"}) & claims.of("type_into", {"window": "chrome"})


class Text(Element):
    """A page or a box: what's in view, and all of it."""

    def __init__(self, text, kind="document", **kw):
        super().__init__(text, **kw)
        self.props["type"] = kind
        self.DocumentRange = NS(GetText=lambda limit: text[:limit])


def test_the_whole_document_without_passwords_and_repeats(show, monkeypatch):  # noqa: F811
    monkeypatch.setattr(NAMES, "UIA_DocumentControlTypeId", "document", raising=False)
    show(Text("Shop\r\nLamps\r\nChairs"), Text("Lamps", "edit"), Text("hunter2", "edit", password=True), Text("Ask us", "edit"))
    assert uia.whole(1) == "Shop\nLamps\nChairs\nAsk us"
    monkeypatch.setattr(uia, "LONGEST", 4)
    assert uia.whole(1) == "Shop"
    show(Text("x", gone=True))
    assert uia.whole(1) == ""
