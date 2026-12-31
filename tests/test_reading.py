"""Reading a window you name (XA1). A pretend desktop and pretend pages: no real window is read or touched."""

from types import SimpleNamespace as NS

import pytest
from test_browser import WEB
from test_hands import NOTES, TERM, asked, desk, toby  # noqa: F401  (fixtures)

from toby import claims, reading, trust, uia, winapi

SHOP = "Pay us a visit. 12 Baker Street, London"


@pytest.fixture
def chrome(desk, monkeypatch):  # noqa: F811
    """You're in Notepad; Chrome is behind it. chrome.asleep: its page only shows up in front."""
    desk.titles[WEB], desk.exes[WEB], desk.got[WEB] = "Shop - Google Chrome", "chrome.exe", ""
    desk.front = NOTES
    c = NS(asleep=False, minimized=False, text=SHOP, was_front=[])

    def awake(hwnd):
        return not c.asleep or desk.front == WEB

    def read(hwnd):
        c.was_front.append(desk.front)
        return {WEB: c.text if awake(WEB) else "New tab\nReload", NOTES: "ideas"}.get(hwnd, "")

    def put_back(hwnd, before):
        c.minimized, desk.front = True, NOTES

    monkeypatch.setattr(uia, "shares_page", awake)
    monkeypatch.setattr(uia, "read", read)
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
