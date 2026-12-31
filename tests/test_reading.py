"""Reading a window you name (XA1). A pretend desktop and pretend pages: no real window is read or touched."""

import sys
from types import SimpleNamespace as NS

import pytest
from test_browser import WEB
from test_hands import NOTES, TERM, asked, desk, toby  # noqa: F401  (fixtures)
from test_uia import NAMES, Element, Items, show  # noqa: F401  (show: a fixture)

import toby as package
from toby import claims, reading, tools, trust, uia, winapi
from toby.tools import ToolError

REAL_PRIVATE = uia.private  # conftest turns it off for every test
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


# ---- tables and links (XA1.4) --------------------------------------------------------------------

PRICES = uia.Table("Price list", [["Lamp", "9"], ["Chair", "40"]], 2)
LINKS = [("Lamps", "https://shop.example/lamps"), ("Chairs", "https://shop.example/chairs")]


@pytest.fixture
def inside(chrome, monkeypatch):
    i = NS(tables=[PRICES, uia.Table("", [["Mon", "9-5"], ["Sun", "closed"]], 900)], links=LINKS)
    monkeypatch.setattr(uia, "tables", lambda hwnd: i.tables)
    monkeypatch.setattr(uia, "links", lambda hwnd: i.links)
    return i


def test_tables_keep_their_rows(toby, desk, inside, carry):  # noqa: F811
    said = toby.run_tool("read_window", {"window": "chrome", "what": "tables"})
    assert "Table 1 “Price list”, 2 rows x 2:\nLamp | 9\nChair | 40\n[[item 1]] table" in said
    assert "Table 2, 900 rows x 2, only the first 2 read:\nMon | 9-5" in said and desk.front == NOTES
    assert carry.kept[0] == ("table", [["Lamp", "9"], ["Chair", "40"]], "Price list", "Google Chrome: Shop")
    said = toby.run_tool("read_window", {"window": "chrome", "what": "tables", "find": "chair"})
    assert "Chair | 40" in said and "Mon" not in said
    assert "no table about “boats”" in toby.run_tool("read_window", {"window": "chrome", "what": "tables", "find": "boats"})


def test_links_come_with_their_address(toby, desk, inside, carry):  # noqa: F811
    said = toby.run_tool("read_window", {"window": "chrome", "what": "links"})
    assert "Lamps: https://shop.example/lamps\n[[item 1]] link\nChairs: https://shop.example/chairs" in said
    inside.links = [(f"Offer {n}", f"https://shop.example/{n}") for n in range(60)] + [("Long", "https://x.example/" + "a" * 200)]
    said = toby.run_tool("read_window", {"window": "chrome", "what": "links", "part": 3})
    assert "Offer 50" in said and "Offer 49" not in said and "part 3 of 3, 61 links" in said and "Long: (long: use find)" in said
    assert len(carry.kept) == 2 and "only 3 parts" in toby.run_tool("read_window", {"window": "chrome", "what": "links", "part": 4})
    inside.links = []
    assert "I see no link in Google Chrome" in toby.run_tool("read_window", {"window": "chrome", "what": "links"})


class Part:
    """An element of a pretend page. have: the patterns it has."""

    def __init__(self, kind, name="", *inside, password=False, **have):
        self.CurrentControlType = kind
        self.kind, self.CurrentName, self.inside, self.have, self.CurrentIsPassword = kind, name, inside, have, password

    def GetRuntimeId(self):
        return (id(self),)

    def all(self):
        return [self, *(p for i in self.inside for p in i.all())]

    def FindAll(self, scope, wanted):
        return Items(p for p in self.all() if all(p.kind == v if k == "type" else k == "offscreen" or k in p.have for k, v in wanted))

    def GetCurrentPattern(self, kind):
        found = self.have.get(kind)
        return found and NS(QueryInterface=lambda wanted: found)


def grid(name, *rows, count=0):
    cells = [[c if isinstance(c, Part) else Part("cell", c) for c in row] for row in rows]
    return Part("table", name, *(c for row in cells for c in row), grid=NS(
        CurrentRowCount=count or len(rows), CurrentColumnCount=len(rows[0]),
        GetItem=lambda r, c: cells[r][c] if r < len(cells) else None))


@pytest.fixture
def page(monkeypatch):
    for name, value in {"UIA_DocumentControlTypeId": "document", "UIA_HyperlinkControlTypeId": "link", "UIA_GridPatternId": "grid",
                        "UIA_IsGridPatternAvailablePropertyId": "grid", "IUIAutomationGridPattern": "grid"}.items():
        monkeypatch.setattr(NAMES, name, value, raising=False)

    def show_page(*inside, bar=()):
        window = Part("window", "", Part("document", "Shop", *inside), *bar)
        monkeypatch.setattr(uia, "_automation", lambda: (NAMES, NS(
            CreatePropertyCondition=lambda p, v: [(p, v)], CreateAndCondition=lambda a, b: a + b, ElementFromHandle=lambda hwnd: window)))
    return show_page


def test_tables_on_a_page(page):
    excel = Part("cell", "B2", value=NS(CurrentValue="40"))
    worded = Part("cell", "", Part("label", "Chair,"), Part("label", "red"))
    page(grid("Prices", ["Lamp", " 9 ", ""], [worded, excel, ""], ["", "", ""]), grid("", ["only one"]),
         grid("Codes", ["bank", Part("cell", "hunter2", password=True)], ["a", "b"]), bar=[grid("Tabs", ["a", "b"], ["c", "d"])])
    assert uia.tables(1) == [("Prices", [["Lamp", "9"], ["Chair, red", "40"]], 2), ("Codes", [["bank", ""], ["a", "b"]], 2)]


def test_an_endless_sheet_ends_and_a_long_table_says_so(page, monkeypatch):
    page(grid("Sheet", ["a", "b"], ["c", "d"], count=1_000_000))
    assert uia.tables(1) == [("Sheet", [["a", "b"], ["c", "d"]], 2)]
    monkeypatch.setattr(uia, "ROWS", 2)
    page(grid("Long", *[[str(n), "x"] for n in range(9)]))
    assert uia.tables(1) == [("Long", [["0", "x"], ["1", "x"]], 9)]


def test_links_on_a_page(page):
    def link(name, url):
        return Part("link", name, value=NS(CurrentValue=url))

    page(link("Lamps", "https://shop.example/lamps"), link("Lamps", "https://shop.example/lamps"), link("", "https://x.example"),
         link("Menu", "javascript:void(0)"), Part("link", "No address"), bar=[link("Bookmark", "https://b.example")])
    assert uia.links(1) == [("Lamps", "https://shop.example/lamps")]
    page()
    assert uia.links(1) == [] and uia.tables(1) == []


# ---- what stays closed (XA1.5) -------------------------------------------------------------------

@pytest.mark.parametrize("address", [
    "https://vault.bitwarden.com/#/vault", "https://my.1password.eu/", "https://passwords.google.com/", "chrome://password-manager/passwords",
    "edge://settings/passwords", "chrome-extension://abc/popup.html", "moz-extension://abc/x", "about:logins", "https://pass.proton.me/u/0"])
def test_pages_with_passwords_are_not_read(toby, desk, chrome, monkeypatch, address):  # noqa: F811
    monkeypatch.setattr(uia, "address", lambda hwnd: address)
    for args in ({"window": "chrome"}, {"window": "chrome", "what": "tables"}):
        said = toby.run_tool("read_window", args)
        assert "for passwords, so I don't read it" in said and SHOP not in said and not chrome.was_front


@pytest.mark.parametrize("address", ["https://shop.example/1password.com", "https://notbitwarden.com.example/", "https://blog.example/passwords", ""])
def test_other_pages_are(toby, desk, chrome, monkeypatch, address):  # noqa: F811
    monkeypatch.setattr(uia, "address", lambda hwnd: address)
    assert SHOP in toby.run_tool("read_window", {"window": "chrome"})


@pytest.mark.parametrize("title, exe", [
    ("Bitwarden Web vault - Google Chrome", "chrome.exe"), ("Google Password Manager - Google Chrome", "chrome.exe"),
    ("Shop — Mozilla Firefox Privater Modus", "firefox.exe"), ("Shop - Google Chrome (Incognito)", "chrome.exe")])
def test_a_title_can_say_it_too(toby, desk, chrome, title, exe):  # noqa: F811
    desk.titles[WEB], desk.exes[WEB] = title, exe
    assert "so I don't read it" in toby.run_tool("read_window", {"window": exe.removesuffix(".exe")})


def test_a_private_window_is_left_for_the_normal_one(toby, desk, chrome, monkeypatch):  # noqa: F811
    monkeypatch.setattr(uia, "private", lambda hwnd, exe: hwnd == 77)
    desk.titles = {77: "Gifts - Google Chrome", **desk.titles}
    desk.exes[77] = "chrome.exe"
    said = toby.run_tool("read_window", {"window": "chrome"})
    assert SHOP in said and "Gifts" not in said
    assert "private" in toby.run_tool("read_window", {"window": "gifts"})
    assert 77 not in [w.hwnd for w in reading.browsers()]  # nor are its tabs looked through
    winapi.last_window = 77
    assert "private" in toby.run_tool("read_window", {}) and desk.front == NOTES and "private" in toby.run_tool("look_at_window", {"question": "?"})


def test_a_sleeping_page_says_what_it_is_when_it_wakes(toby, desk, chrome, monkeypatch):  # noqa: F811
    chrome.asleep = True
    monkeypatch.setattr(uia, "address", lambda hwnd: "https://vault.bitwarden.com/" if desk.front == WEB else "")
    assert "so I don't read it" in toby.run_tool("read_window", {"window": "chrome"})
    assert desk.front == NOTES and not chrome.was_front


def test_how_a_private_window_is_recognized(monkeypatch):
    for name, value in {"UIA_DocumentControlTypeId": "document", "UIA_ButtonControlTypeId": "button", "UIA_MenuItemControlTypeId": "menu",
                        "UIA_NamePropertyId": "name", "PropertyConditionFlags_IgnoreCase": 1, "PropertyConditionFlags_MatchSubstring": 2}.items():
        monkeypatch.setattr(NAMES, name, value, raising=False)

    def at(kind, name, top, *inside, **have):
        part = Part(kind, name, *inside, **have)
        part.CurrentBoundingRectangle = NS(left=0, top=top, right=50, bottom=top + 20)
        return part

    def look(name, exe, *bar, url="https://shop.example/"):
        page = at("document", "Shop", 100, at("button", "Private", 100), value=NS(CurrentValue=url))
        window = Part("window", name, *bar, page)
        monkeypatch.setattr(uia, "_automation", lambda: (NAMES, NS(
            CreatePropertyCondition=lambda p, v: [(p, v)], CreateAndCondition=lambda a, b: a + b, ElementFromHandle=lambda hwnd: window,
            CreatePropertyConditionEx=lambda p, v, flags: [])))
        assert uia.address(1) == ("" if url == "Shop" else url)
        return REAL_PRIVATE(1, exe)

    assert look("Shop - Google Chrome (Incognito)", "chrome.exe") and look("Shop", "chrome.exe", at("button", "Incognito (2)", 0))
    assert look("Shop", "msedge.exe", at("button", "InPrivate", 0)) and look("Shop", "brave.exe", at("button", "Private", 0))
    assert not look("Shop", "brave.exe", at("tab", "Private lessons", 0), url="Shop")  # nor the button in the page
    assert not look("What is Incognito mode - Google Chrome", "chrome.exe")
    monkeypatch.setattr(uia, "_automation", None)
    assert REAL_PRIVATE(1, "chrome.exe") and not REAL_PRIVATE(1, "notepad.exe") and uia.address(1) == ""  # can't tell: closed
