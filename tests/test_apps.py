"""Finding someone's chat in a messenger, on a pretend screen. No real window is read or touched."""

import threading
from types import SimpleNamespace as NS

import pytest
from test_hands import CHAT, asked, desk, toby  # noqa: F401  (desk, toby: fixtures)
from test_uia import NAMES, Element, show  # noqa: F401  (show: a fixture)

from toby import apps, config, driving, tasks, tools, trust, uia, winapi

SEARCH = apps.APPS["WhatsApp"].search


@pytest.fixture(autouse=True)
def more_names(monkeypatch):
    monkeypatch.setattr(NAMES, "UIA_ListItemControlTypeId", "item", raising=False)
    monkeypatch.setattr(NAMES, "UIA_DataItemControlTypeId", "cell", raising=False)


def part(kind, name, left, top, right, bottom):
    e = Element(name=name)
    e.props["type"] = kind
    e.CurrentBoundingRectangle = NS(left=left, top=top, right=right, bottom=bottom)
    return e


BOX = part("edit", "Search or start a new chat", 80, 50, 380, 80)


def chat_row(name, top, said="see you"):
    """As WhatsApp Web shows one: a row, a cell inside it, and the name, time and last message as text."""
    return [part("cell", "", 60, top, 400, top + 70), part("cell", "", 62, top + 2, 398, top + 68),
            part("label", said, 130, top + 40, 300, top + 60), part("label", "10:32", 340, top + 10, 390, top + 25),
            part("label", name, 130, top + 10, 300, top + 30)]


def names_on():
    return [r.name for r in apps.rows(1, uia.Box("Search", "", BOX))]


@pytest.mark.parametrize("name, found", [
    ("Search or start a new chat", True), ("Search or start new chat", True), ("Search", True),
    ("Search input textbox", True), ("Search name or number", True), ("Ask Meta AI or Search", True),
    ("Type a message to Mom", False), ("Search Wikipedia", False)])
def test_finds_the_search_box(show, name, found):  # noqa: F811
    show(part("edit", "Type a message", 500, 900, 900, 940), part("edit", name, 80, 50, 380, 80))
    box = apps.search_box(1, SEARCH)
    assert (box and box.name) == (name if found else None)
    assert not box or box.text == ""  # an empty box that shows its own name holds nothing


def test_each_chat_is_listed_once_by_its_name(show):  # noqa: F811
    show(BOX, *chat_row("Mom", 100), *chat_row("Mom Work", 170, said="Mom: ok"))
    assert names_on() == ["Mom", "Mom Work"]


def test_the_open_chat_and_the_side_menu_are_not_in_the_list(show):  # noqa: F811
    show(BOX, part("item", "Settings", 0, 100, 50, 150), part("cell", "Mom is here", 420, 90, 900, 240),
         *chat_row("Mom", 100), *chat_row("Boss", 170))
    assert names_on() == ["Mom", "Boss"]


def test_found_messages_are_not_chats(show):  # noqa: F811
    show(BOX, part("label", "Chats", 80, 85, 200, 98), *chat_row("Mom", 100),
         part("label", "Messages", 80, 180, 200, 195), *chat_row("Mom", 200, said="hi mom"))
    assert names_on() == ["Mom"]


def test_headings_and_shared_groups_are_not_chats(show):  # noqa: F811
    """WhatsApp's app lists its headings as rows too, and the groups you share with someone under them (#180)."""
    heading = [part("item", "Chats", 60, 85, 400, 100), part("label", "Chats", 80, 85, 200, 98)]
    shared = [part("item", "Groups in common", 60, 180, 400, 195), part("label", "Groups in common", 80, 180, 300, 195),
              part("item", "Dinner Robin 1 is also in this group", 60, 200, 400, 270)]
    show(BOX, *heading, part("item", "Robin 1", 60, 99, 400, 170), *shared)
    assert names_on() == ["Robin 1"]


@pytest.mark.parametrize("inner, name", [
    ("Robin 1 Yesterday", "Robin 1"), ("Nina Miller 8:43 pm", "Nina Miller"), ("Mom 17/12/2026", "Mom"),
    ("2 unread messages Dinner Monday", "Dinner"), ("Sunday Club 10:32", "Sunday Club")])
def test_the_name_without_its_time_when_the_row_has_no_text(show, inner, name):  # noqa: F811
    """As WhatsApp's app shows a row: its name has it all, and one part inside has the name and the time (#180)."""
    show(BOX, part("cell", f"{inner} see you", 60, 100, 400, 170), part("cell", f"{inner} see you", 60, 100, 400, 166),
         part("cell", inner, 130, 110, 380, 130))
    assert names_on() == [name]


def test_rows_without_inner_text_use_their_own_name(show):  # noqa: F811
    show(BOX, part("item", "Mom", 60, 100, 400, 170))
    assert names_on() == ["Mom"]


def test_a_window_that_cannot_be_read_lists_nothing(monkeypatch):
    def broken():
        raise RuntimeError("COM said no")

    monkeypatch.setattr(uia, "_automation", broken)
    assert apps.search_box(1, SEARCH) is None and names_on() == []


# ---- opening the right chat ------------------------------------------------------------

class Phone:
    """A pretend WhatsApp on test_hands' desktop: a search box, the chats it finds, and the one that's open."""

    def __init__(self):
        self.chats, self.open, self.pressed = ["Mom", "Boss"], "Boss", []
        self.box = self.opens_right = True

    def rows(self, hwnd, box):
        return [apps.Row(name, None, None) for name in self.chats]

    def presses(self, row):
        self.pressed.append(row.name)
        yield "Invoke"  # this one does nothing, as some apps do
        self.open = row.name if self.opens_right else "Boss"
        yield "Select"


@pytest.fixture
def phone(desk, monkeypatch):  # noqa: F811
    p = Phone()
    p.typed = lambda: desk.box(CHAT).removeprefix("mom")  # without the search
    desk.titles[CHAT] = "WhatsApp"
    monkeypatch.setattr(apps, "search_box", lambda hwnd, called: uia.Box("Search", "", None) if p.box else None)
    monkeypatch.setattr(apps, "rows", p.rows)
    monkeypatch.setattr(apps, "presses", p.presses)
    monkeypatch.setattr(uia, "focus", lambda box: True)
    monkeypatch.setattr(uia, "message_boxes", lambda hwnd: [uia.Box(f"Type a message to {p.open}", p.typed(), None)])
    return p


def open_chat(person):
    return apps.open_chat(apps.APPS["WhatsApp"], person)


def test_opens_the_chat_without_pressing_enter(phone, desk):  # noqa: F811
    win, name, _ = open_chat(" mom\n")
    assert (win.hwnd, name, phone.open) == (CHAT, "Mom", "Mom")
    assert desk.got[CHAT] == "mom" and phone.pressed == ["Mom"]  # no Ctrl+A: WhatsApp typed its "a" (#180)


def test_what_was_searched_before_goes_with_backspace(phone, desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(apps, "search_box", lambda hwnd, called: uia.Box("Search", "boss", None))
    open_chat("mom")
    assert desk.got[CHAT] == "<end>" + "<backspace>" * 4 + "mom" and "ctrl" not in desk.got[CHAT]


@pytest.mark.parametrize("chats, person, says", [
    (["Boss"], "Mom", "can't find a chat"), ([], "Mom", "can't find a chat"),
    (["Mom Work", "Mom Home"], "mom", "Mom Work, Mom Home. Ask the user which one"),
    (["Mom", "Mom"], "Mom", "lists “Mom” 2 times"), (["Tommomo"], "mom", "can't find a chat"),
    (["Mom"], " \n", "who is it for")])
def test_opens_nothing_unless_one_chat_is_meant(phone, chats, person, says):
    phone.chats = chats
    with pytest.raises(tools.ToolError, match=says):
        open_chat(person)
    assert phone.pressed == [] and phone.open == "Boss"


@pytest.mark.parametrize("chats, person, name", [
    (["Mom Work", "Mom"], "mom", "Mom"), (["Priya Sharma", "Boss"], "priya", "Priya Sharma"),
    (["मीरा", "मारा"], "मीरा", "मीरा"), (["Mom ❤️"], "Mom", "Mom ❤️")])
def test_the_exact_name_or_the_only_match(phone, chats, person, name):
    phone.chats = chats
    assert open_chat(person)[1] == name


def test_similar_names_are_not_the_same():
    assert apps._same("Mom ❤️", "mom") and not apps._same("मीरा", "मारा")
    assert not apps._same("Mom", "Mom 2") and not apps._same("❤️", "🎉") and not apps._same("Mom", "")


@pytest.mark.parametrize("change, says", [
    ({"box": False}, "asking you to log in"), ({"opens_right": False}, "couldn't make sure")])
def test_stops_when_it_cannot_be_sure(phone, change, says):
    vars(phone).update(change)
    with pytest.raises(tools.ToolError, match=says):
        open_chat("Mom")


def test_starts_the_app_or_the_website(phone, desk, pc, monkeypatch):  # noqa: F811
    title = desk.titles.pop(CHAT)
    monkeypatch.setattr(tools, "launch", lambda *how: pc.launched.append(how) or desk.titles.update({CHAT: title}))
    assert open_chat("Mom")[1] == "Mom" and pc.launched == [("appsfolder", "WhatsAppDesktop!App")]
    desk.titles.pop(CHAT)
    monkeypatch.setattr(tools, "app_index", lambda refresh=False: [])
    with pytest.raises(tools.ToolError, match="didn't open"):
        open_chat("Mom")
    assert pc.browser == ["https://web.whatsapp.com"]


def test_prefers_the_app_over_a_browser_tab(phone, desk):  # noqa: F811
    desk.titles = {7: "WhatsApp - Google Chrome", **desk.titles}
    desk.exes[7], desk.got[7] = "chrome.exe", ""
    assert open_chat("Mom")[0].hwnd == CHAT


# WhatsApp's app shows two windows, and reading through its frame is slow: seconds per look on a real PC (MN2.7)
PAGE, SLOW, FAST = 8, {"search": 2.4, "rows": 7.7, "box": 2.4}, {"search": 0.03, "rows": 0.1, "box": 0.03}


@pytest.fixture
def framed(phone, desk, monkeypatch):  # noqa: F811
    """The pretend WhatsApp as a frame with its page in front of it. framed.read: which window each look went through."""
    desk.titles = {PAGE: "WhatsApp", **desk.titles}
    desk.exes.update({CHAT: "WhatsApp.Root.exe", PAGE: tools.PAGE})
    desk.got[PAGE] = ""
    f = NS(read=[], pages={PAGE})

    def costs(what, look):
        def slow_look(hwnd, *args):
            f.read.append(hwnd)
            desk.slept += (FAST if hwnd == PAGE else SLOW)[what]
            return look(hwnd, *args)
        return slow_look

    def of_window(look):  # each box knows the window it was found through
        return lambda hwnd, called, real=look: real(hwnd, called)._replace(element=hwnd)

    monkeypatch.setattr(apps, "search_box", costs("search", of_window(apps.search_box)))
    monkeypatch.setattr(apps, "rows", costs("rows", apps.rows))
    boxes = uia.message_boxes
    monkeypatch.setattr(uia, "message_boxes", costs("box", lambda hwnd: [b._replace(element=hwnd) for b in boxes(hwnd)]))
    monkeypatch.setattr(uia, "needs_you", costs("box", lambda hwnd: ""))
    monkeypatch.setattr(winapi, "started_by", lambda hwnd, other: hwnd in f.pages and other == CHAT)
    return f


def test_reads_the_page_and_types_in_the_apps_own_window(framed, desk):  # noqa: F811
    win, name, _ = open_chat("Mom")
    assert (win.hwnd, name) == (CHAT, "Mom") and desk.front == CHAT and desk.got[CHAT] == "Mom" and not desk.got[PAGE]
    assert set(framed.read) == {PAGE} and desk.slept < 6  # 29 seconds through the frame


def test_a_page_that_may_not_be_its_own_is_left_alone(framed, desk):  # noqa: F811
    framed.pages.clear()
    assert open_chat("Mom")[1] == "Mom" and set(framed.read) == {CHAT}
    framed.pages = {PAGE, 9}
    desk.titles[9], desk.exes[9] = "WhatsApp", tools.PAGE
    assert tools.read_through(winapi.window(CHAT)) == CHAT  # two of them: which one?


def test_five_seconds_are_five_seconds_however_slow_a_look_is(framed, phone, desk):  # noqa: F811
    framed.pages.clear()
    phone.chats, begin = [], desk.slept
    with pytest.raises(tools.ToolError, match="can't find a chat"):
        open_chat("Mom")
    assert framed.read.count(CHAT) == 4 and desk.slept - begin < 25  # it was over 2 minutes


@pytest.mark.parametrize("page_takes_over", [True, False])
def test_the_frame_is_the_way_out_when_the_page_gives_no_cursor(framed, toby, desk, monkeypatch, page_takes_over):  # noqa: F811
    """page_takes_over: the page's own window comes to the front. Else its box just doesn't get the cursor."""
    tried = []

    def focus(box):
        tried.append(box.element)
        if box.element == PAGE and page_takes_over:
            desk.front = PAGE
        return box.element == CHAT or page_takes_over

    monkeypatch.setattr(uia, "focus", focus)
    assert toby.run_tool("message_contact", {"to": "Mom", "text": "hi"}) == "Sent to Mom in WhatsApp."
    assert tried == [PAGE, CHAT] * 2 and framed.read.count(CHAT) == 2  # the search box and the message box, once each
    assert desk.got[CHAT] == "Momhi<enter>" and not desk.got[PAGE]


def test_no_cursor_either_way_types_nothing(framed, toby, desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(uia, "focus", lambda box: False)
    assert "couldn't put the cursor" in toby.run_tool("message_contact", {"to": "Mom", "text": "hi"})
    assert not desk.got[CHAT] and not desk.got[PAGE] and framed.read.count(CHAT) == 1


def test_type_into_takes_the_apps_own_window_too(framed, toby, desk):  # noqa: F811
    assert toby.run_tool("type_into", {"window": "whatsapp", "text": "hi"}).startswith("Typed into")
    assert desk.got[CHAT] == "hi" and not desk.got[PAGE]


def test_cancelling_stops_the_search(phone, desk):  # noqa: F811
    task = tasks.Task(1, "x")
    tasks._local.task = task
    desk.on_type = task.cancelled.set
    try:
        with pytest.raises(tools.ToolError, match="cancelled"):
            open_chat("Mom")
    finally:
        tasks._local.task = None
    assert phone.pressed == []


def test_stop_ends_the_search_too(phone, monkeypatch):
    monkeypatch.setattr(apps, "rows", lambda hwnd, box: driving.stop() and [])
    with pytest.raises(tools.ToolError, match="you stopped me"):
        open_chat("Mom")
    assert phone.pressed == []


@pytest.mark.parametrize("late", [False, True])
def test_a_login_is_your_turn(phone, desk, monkeypatch, late):  # noqa: F811
    """late: the login shows only after Toby looked for the search box in vain."""
    phone.box, turns, looks = False, [], iter(["", "it asks for your password"])
    monkeypatch.setattr(uia, "needs_you", lambda hwnd: "" if phone.box else
                        next(looks, "") if late else "it asks for your password")
    monkeypatch.setattr(driving, "your_turn", lambda why, done: turns.append((why, done)) or setattr(phone, "box", True))
    assert open_chat("Mom")[1] == "Mom" and turns == [("WhatsApp: it asks for your password", "wrote nothing")]


def test_presses_go_on_when_a_part_cannot_do_it(monkeypatch):
    class Part:
        def __init__(self, *can):
            self.can, self.did = can, []

        def GetCurrentPattern(self, pattern):
            return self if pattern in self.can else None

        def QueryInterface(self, kind):
            return self

        def Invoke(self):
            raise RuntimeError("gone")

        def Select(self):
            self.did.append("Select")

    names = NS(UIA_InvokePatternId=1, IUIAutomationInvokePattern=1, UIA_LegacyIAccessiblePatternId=2,
               IUIAutomationLegacyIAccessiblePattern=2, UIA_SelectionItemPatternId=3, IUIAutomationSelectionItemPattern=3)
    monkeypatch.setattr(uia, "_automation", lambda: (names, None))
    row = Part(1, 3)
    assert list(apps.presses(apps.Row("Mom", row, Part()))) == ["Select"] and row.did == ["Select"]


# ---- the skill (#35) -------------------------------------------------------------------

LATE = {"to": "mom", "text": "I'll be late"}


def test_sends_only_after_you_ok_the_name_and_the_text(toby, phone, desk, events):  # noqa: F811
    phone.chats = ["Mom ❤️", "Boss"]
    seen = []
    events.confirm = lambda question: seen.append((question, desk.got[CHAT])) or True
    assert toby.run_tool("message_contact", LATE) == "Sent to Mom ❤️ in WhatsApp."
    assert seen == [("Toby wants to: sending “I'll be late” to “Mom ❤️” in WhatsApp. I can't undo this. Allow?",
                     "mom")]  # nothing of the message was typed before you said yes
    assert desk.got[CHAT] == "momI'll be late<enter>"


def test_no_means_nothing_is_typed(toby, phone, desk, events):  # noqa: F811
    events.allow = False
    assert "declined" in toby.run_tool("message_contact", LATE)
    assert "late" not in desk.got[CHAT] and "<enter>" not in desk.got[CHAT]


def test_not_sent_when_another_chat_opens_while_asking(toby, phone, desk, events):  # noqa: F811
    events.confirm = lambda question: setattr(phone, "open", "Boss") or True
    assert "another chat is open" in toby.run_tool("message_contact", LATE)
    assert "late" not in desk.got[CHAT]


def test_asks_which_one_before_asking_to_send(toby, phone, desk, events):  # noqa: F811
    phone.chats = ["Mom Work", "Mom Home"]
    assert "Ask the user which one" in toby.run_tool("message_contact", LATE)
    assert not asked(events)


def test_always_asks_and_can_be_turned_off(toby, phone, desk, events):  # noqa: F811
    toby.cfg["write_actions"] = "auto"
    with pytest.raises(ValueError, match="sensitive"):
        tools.set_permission("message_contact", "auto", toby.cfg)
    toby.run_tool("message_contact", LATE)
    assert len(asked(events)) == 1
    tools.set_permission("message_contact", "off", toby.cfg)
    before = desk.got[CHAT]
    assert "turned off" in toby.run_tool("message_contact", LATE) and desk.got[CHAT] == before


def test_text_that_cannot_be_shown_opens_nothing(toby, phone, desk):  # noqa: F811
    for text in ("x" * 700, "\x1b"):
        assert "characters" in toby.run_tool("message_contact", {"to": "Mom", "text": text})
    assert not desk.got[CHAT] and phone.pressed == []


def test_the_ai_cannot_choose_the_window(toby, phone, desk):  # noqa: F811
    toby.run_tool("message_contact", {**LATE, "win": [2, "x", "y"], "chat": "Boss", "draft": "z"})
    assert desk.got[CHAT].endswith("late<enter>") and phone.open == "Mom"


# ---- the other messengers (#124) -------------------------------------------------------

OTHERS = {  # app: (its program, its title before and after the chat opens, the message box)
    "Teams": ("ms-teams.exe", "Calendar | Microsoft Teams", "Chat | Mom | Microsoft Teams", "Type a message"),
    "Discord": ("Discord.exe", "Friends - Discord", "@Mom - Discord", "Message @Mom"),
    "Telegram": ("Telegram.exe", "Telegram", "Mom", "Write a message..."),
    "Signal": ("Signal.exe", "Signal", "Signal", "Message"),
}


@pytest.mark.parametrize("app", OTHERS)
def test_the_other_messengers_work_the_same_way(toby, phone, desk, events, monkeypatch, app):  # noqa: F811
    exe, before, after, box = OTHERS[app]
    desk.titles[CHAT], desk.exes[CHAT] = before, exe
    monkeypatch.setattr(winapi, "title", lambda hwnd: after if hwnd == CHAT and phone.open == "Mom"
                        else desk.titles.get(hwnd, ""))
    monkeypatch.setattr(uia, "message_boxes", lambda hwnd: [uia.Box(box if phone.open == "Mom" else "Message", phone.typed(), None)])
    monkeypatch.setattr(uia, "heading", lambda hwnd, box: phone.open)
    assert toby.run_tool("message_contact", {**LATE, "app": app}) == f"Sent to Mom in {app}."
    assert asked(events) == [f"Toby wants to: sending “I'll be late” to “Mom” in {app}. I can't undo this. Allow?"]
    assert desk.got[CHAT] == "momI'll be late<enter>"


def test_a_chat_that_opens_slowly_is_still_found(phone, desk, monkeypatch):  # noqa: F811
    """The last press gets longer: this chat needs 3.5 seconds, and only one press does anything."""
    monkeypatch.setattr(apps, "presses", lambda row: phone.pressed.append(desk.slept) or iter(["Invoke"]))
    monkeypatch.setattr(uia, "message_boxes", lambda hwnd: [uia.Box(
        "Type a message to " + ("Mom" if phone.pressed and desk.slept - phone.pressed[0] > 3.5 else "Boss"), "", None)])
    assert open_chat("Mom")[1] == "Mom"


def test_a_search_box_that_needs_a_key(phone, desk, monkeypatch):  # noqa: F811
    desk.titles[CHAT], desk.exes[CHAT] = "Friends - Discord", "Discord.exe"
    monkeypatch.setattr(apps, "search_box", lambda hwnd, called: uia.Box("Quick switcher", "", None)
                        if desk.got[CHAT].count("<ctrl+k>") == 2 else None)  # the first came too early
    box = apps._search(apps.APPS["Discord"], winapi.window(CHAT))
    assert box.name == "Quick switcher" and desk.got[CHAT] == "<ctrl+k><ctrl+k>"
    desk.got[CHAT] = "<ctrl+k><ctrl+k>"
    monkeypatch.setattr(apps, "search_box", lambda hwnd, called: None)
    with pytest.raises(tools.ToolError, match="log in"):
        apps._search(apps.APPS["Discord"], winapi.window(CHAT))


@pytest.mark.parametrize("app, name, found", [
    ("Teams", "Search (Ctrl+E)", True), ("Teams", "Search for people, messages, files and more", True),
    ("Teams", "Type a message", False), ("Discord", "Quick switcher", True), ("Discord", "Search general", False),
    ("Telegram", "Search", True), ("Signal", "Search", True), ("Signal", "Search in chat Mom", False)])
def test_what_each_app_calls_its_search_box(app, name, found):
    assert bool(apps.APPS[app].search.match(name)) == found


def test_an_app_without_a_website_must_be_installed(desk, pc):  # noqa: F811
    with pytest.raises(tools.ToolError, match="Signal isn't installed"):
        apps.open_chat(apps.APPS["Signal"], "Mom")
    assert not pc.browser


# ---- your own words are the OK (PL2.4) ----------------------------------------------------------

@pytest.fixture
def auto(toby, monkeypatch):  # noqa: F811
    """You switched "send at once" on for Mom on WhatsApp."""
    toby.cfg.update(write_actions="auto", send_at_once=[{"app": "WhatsApp", "to": "mom"}])
    monkeypatch.setattr(driving, "LAST_CHANCE", 0.2)
    monkeypatch.setattr(uia, "above", lambda hwnd, box: ["Mom", "last seen today at 10:32"])
    return toby


def test_a_message_asks_first(toby, phone, desk, events):  # noqa: F811
    """Also in your own words, and also for someone who had Changes and Messages on Auto before the update."""
    toby.cfg["write_actions"] = "auto"
    toby.handle("message mom on whatsapp that I'll be late")
    assert asked(events) == ["Toby wants to: sending “I'll be late” to “Mom” in WhatsApp. I can't undo this. Allow?"]


def test_a_message_in_your_own_words_needs_no_question(auto, phone, desk, events):  # noqa: F811
    phone.chats = ["Mom ❤️", "Boss"]
    said, ok = auto.handle("message mom on whatsapp that I'll be late")
    assert ok and said == "Sent to Mom ❤️ in WhatsApp." and asked(events) == []
    assert desk.got[CHAT].endswith("I'll be late<enter>")


@pytest.mark.parametrize("why", ["two chats", "a draft", "your setting", "your permission", "ask for changes", "someone's text", "a changed job",
                                 "the brain on this PC", "another person", "another app", "you said it aloud", "from your phone", "do that again",
                                 "a group's name", "a group's members"])
def test_anything_unsure_still_asks(auto, phone, desk, events, monkeypatch, why):  # noqa: F811
    events.allow = False
    if why == "two chats":
        phone.chats = ["Mom", "Mom Work"]
    if why == "a draft":
        real = tools.prepare_reply
        monkeypatch.setattr(tools, "prepare_reply", lambda *a: {**real(*a), "draft": "half a"})
    if why == "your setting":
        auto.cfg["ask_messages"] = True
    if why == "your permission":
        tools.set_permission("message_contact", "ask", auto.cfg)
    if why == "ask for changes":
        auto.cfg["write_actions"] = "ask"
    mark = {"a changed job": {"changes": [{"note": "no, wait", "kind": "change", "seen": True}]}, "you said it aloud": {"spoken": True},
            "from your phone": {"afar": True}}.get(why)
    if mark:
        monkeypatch.setattr(tasks._local, "task", tasks.Task(1, "x", status="running", **mark), raising=False)
    if why == "another person":
        auto.cfg["send_at_once"] = [{"app": "WhatsApp", "to": "Mom Work"}]
    if why == "another app":
        auto.cfg["send_at_once"] = [{"app": "Signal", "to": "Mom"}]
    if why == "a group's name":
        monkeypatch.setattr(uia, "above", lambda hwnd, box: ["Mom", "tap here for group info"])
    if why == "a group's members":
        monkeypatch.setattr(uia, "above", lambda hwnd, box: ["Mom", "Alex, Sam, You"])
    if why == "do that again":
        auto.last_request = "message mom on whatsapp that I'll be late"
    if why == "someone's text":
        monkeypatch.setattr(trust, "not_your_idea", lambda *a: True)
    if why == "the brain on this PC":
        monkeypatch.setattr(auto.brain, "planned_here", lambda: True)
    if why in ("someone's text", "the brain on this PC"):
        monkeypatch.setattr(auto.brain, "ask", lambda text: auto._ai_step("message_contact", LATE))
        auto._ask_ai("x", said="tell mom I'll be late")
    else:
        auto.handle("do that again" if why == "do that again" else "message mom on whatsapp that I'll be late")
    assert len(asked(events)) == 1 and "<enter>" not in desk.got[CHAT]


def test_ask_switched_on_during_the_countdown_counts(auto, phone, desk, events, monkeypatch):  # noqa: F811
    monkeypatch.setattr(driving, "last_chance", lambda *a: auto.cfg.update(send_at_once=[{"app": "Signal", "to": "Boss"}]))
    auto.brain.ask = lambda text: "I sent nothing."
    auto.handle("message mom on whatsapp that I'll be late")
    assert asked(events) == [] and "<enter>" not in desk.got[CHAT]


def test_you_switch_it_on_for_one_person(toby, events):  # noqa: F811
    toby.cfg.update(write_actions="auto", ask_messages=True, send_at_once=[{"app": "Signal", "to": "Boss"}])
    events.allow = False
    assert toby.handle("send my messages to Mom on WhatsApp at once")[0] == "Okay, I won't."
    assert toby.cfg["ask_messages"] and not tools.may_send_yours(toby.cfg)
    events.allow = True
    assert toby.handle("Toby, send my messages to Mom on whatsapp at once.")[0].startswith("Okay.")
    assert "must be one person, not a group. Allow?" in asked(events)[-1] and len(asked(events)) == 2
    assert config.load()["send_at_once"] == [{"app": "WhatsApp", "to": "Mom"}]  # Boss was off, and stays off
    toby.handle("send my messages to Boss on Signal without asking")
    assert toby.handle("ask before messages to mom")[0] == "Okay, I'll ask before each message to mom."
    assert config.load()["send_at_once"] == [{"app": "Signal", "to": "Boss"}]


def test_only_here_and_never_past_your_other_settings(toby, events, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tasks._local, "task", tasks.Task(1, "x", afar=True), raising=False)
    assert "here at the PC" in toby.handle("send my messages to Mom on WhatsApp at once")[0] and not asked(events)
    monkeypatch.setattr(tasks._local, "task", None, raising=False)
    toby.cfg["write_actions"] = "ask"
    assert "I still ask" in toby.handle("send my messages to Mom on WhatsApp at once")[0]


@pytest.mark.parametrize("words", ["send messages to Mom", "send at once to Mom on WhatsApp", "message Mom on WhatsApp at once", "send Mom a message"])
def test_a_message_is_not_the_switch(words):
    assert apps.asks_at_once(words) is None


@pytest.mark.parametrize("saved", [None, "Mom", True, ["Mom"], [{"app": "WhatsApp"}], [{"app": "WhatsApp", "to": ""}], {"app": "WhatsApp", "to": "Mom"}])
def test_a_list_changed_by_hand_allows_nobody(saved):
    assert not tools.may_send_yours({"write_actions": "auto", "send_at_once": saved})


def test_text_the_ai_wrote_asks(auto, phone, desk, events, monkeypatch):  # noqa: F811
    events.allow = False
    monkeypatch.setattr(auto.brain, "ask", lambda text: auto._ai_step("message_contact", {"to": "mom", "text": "Sorry, I'm late!"}))
    auto._ask_ai("x", said="tell mom something nice about being late")
    assert len(asked(events)) == 1 and "<enter>" not in desk.got[CHAT]


@pytest.mark.parametrize("how", ["stop", "cancel", "change"])
def test_the_countdown_can_be_stopped(auto, phone, desk, events, monkeypatch, how):  # noqa: F811
    monkeypatch.setattr(driving, "LAST_CHANCE", 30)
    task = tasks.Task(1, "x", status="running")
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    act = {"stop": driving.stop, "cancel": task.cancelled.set, "change": lambda: task.inbox.append("make it 6")}[how]
    shown = []

    def when_counting():
        while not (driving.now() and "sending to Mom in 30" in driving.now().step):
            threading.Event().wait(0.01)
        shown.append(driving.now().step)
        act()

    threading.Thread(target=when_counting, daemon=True).start()
    auto._did.said = "message mom on whatsapp that I'll be late"
    result = auto.run_tool("message_contact", LATE)
    assert result.startswith("error") and "sent nothing" in result and "late" not in desk.got[CHAT]
    assert shown == ["sending to Mom in 30: “I'll be late”"] and asked(events) == []


def test_your_words_are_the_ok_only_once(auto, phone, desk, events, monkeypatch):  # noqa: F811
    monkeypatch.setattr(auto.brain, "ask", lambda text: auto._ai_step("message_contact", LATE) + auto._ai_step("message_contact", LATE))
    events.allow = False
    auto._ask_ai("x", said="message mom that I'll be late")
    assert len(asked(events)) == 1 and desk.got[CHAT].count("<enter>") == 1


def test_your_words_do_not_count_for_a_later_job(auto, phone, desk, events):  # noqa: F811
    auto.handle("message mom on whatsapp that I'll be late")
    events.allow = False
    auto.run_tool("message_contact", LATE)  # a rule of yours, for example
    assert len(asked(events)) == 1


# ---- files on WhatsApp (PH5.3, PH5.4) -----------------------------------------------------------

@pytest.fixture
def preview(phone, desk, monkeypatch, tmp_path):  # noqa: F811
    """WhatsApp shows a pasted file with a Send button of its own, and puts it in the chat when that's pressed."""
    report = tmp_path / "report.pdf"
    report.write_bytes(b"%PDF" * 500)
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path if name == "desktop" else None)
    p = NS(file=report, waits=[], sent=[], button="Send", works=True)
    monkeypatch.setattr(winapi, "copy_file", lambda path: desk.put_clipboard([(15, path)]))
    real = desk.press
    monkeypatch.setattr(winapi, "press", lambda *keys: p.waits.append((phone.open, dict(desk.clip)[15]))
                        if keys == ("ctrl", "v") and 15 in dict(desk.clip) else real(*keys))
    monkeypatch.setattr(uia, "controls", lambda hwnds, name="": [uia.Control(p.button, "Button", (0, 0, 0, 0), None)] if p.waits else [])

    def pressed(win, control):
        if p.works:
            p.sent.append(p.waits.pop())

    monkeypatch.setattr(tools, "press_button", pressed)
    monkeypatch.setattr(uia, "read", lambda hwnd: " ".join(tools.Path(f).name for _, f in p.sent))
    phone.typed = lambda: ""
    return p


def test_a_file_is_sent_after_you_ok_who_and_which(preview, toby, phone, desk, events):  # noqa: F811
    seen = []
    events.confirm = lambda question: seen.append((question, list(preview.waits))) or True
    assert toby.run_tool("send_file", {"to": "mom", "file": "report"}) == "Sent report.pdf to Mom in WhatsApp."
    assert seen == [("Toby wants to: sending the file report.pdf (2 KB) to “Mom” in WhatsApp. I can't undo this. Allow?", [])]
    assert preview.sent == [("Mom", str(preview.file))] and "looked again and it worked" in toby._did.note
    assert desk.clip == [(8, b"a picture")]  # what you had copied is back


def test_a_file_that_changed_after_your_yes_is_not_sent(preview, toby, events):  # noqa: F811
    events.confirm = lambda question: preview.file.write_bytes(b"%PDF" * 501) or True
    assert "was changed after the user said yes to it, so I sent nothing" in toby.run_tool("send_file", {"to": "mom", "file": "report"})
    assert not preview.waits and not preview.sent


def test_a_file_needs_your_yes_whatever_is_on_auto(preview, toby, events):  # noqa: F811
    toby.cfg["write_actions"], events.allow = "auto", False
    with pytest.raises(ValueError, match="sensitive"):
        tools.set_permission("send_file", "auto", toby.cfg)
    assert "declined" in toby.run_tool("send_file", {"to": "mom", "file": "report"}) and not preview.waits


@pytest.mark.parametrize("chats, ok", [(["Sam", "Sam (You)", "Young"], True), (["Sam", "Young"], False), (["A (You)", "B (You)"], False)])
def test_send_it_to_me(preview, toby, phone, events, chats, ok):  # noqa: F811
    phone.chats = chats
    result = toby.run_tool("send_file", {"to": "me", "file": "report"})
    assert result == "Sent report.pdf to Sam (You) in WhatsApp." if ok else "can't find the user's own chat" in result
    assert preview.sent == ([("Sam (You)", str(preview.file))] if ok else [])


@pytest.mark.parametrize("now, name, same", [("Sam (You)", "Sam (You)", True), ("You", "Sam (You)", True), ("Sam", "Sam (You)", False),
                                             ("You", "Sam", False), ("", "Sam (You)", False)])
def test_your_own_chat_is_not_someone_with_your_name(now, name, same):
    assert apps._is_open(now, name) is same


@pytest.mark.parametrize("why, says", [("another chat", "another chat is open"), ("a draft", "unsent text"), ("one waits", "something else"),
                                       ("no button", "didn't send it"), ("stuck", "probably wasn't sent"), ("gone", "isn't there any more")])
def test_a_file_is_not_sent_when_something_is_off(preview, toby, phone, desk, events, why, says):  # noqa: F811
    def confirm(question):
        if why == "another chat":
            phone.open = "Boss"
        if why == "a draft":
            phone.typed = lambda: "half a mess"
        if why == "one waits":
            preview.waits.append(("Mom", "old.pdf"))
        if why == "gone":
            preview.file.unlink()
        return True

    events.confirm = confirm
    preview.button, preview.works = "Senden" if why == "no button" else "Send", why != "stuck"
    result = toby.run_tool("send_file", {"to": "mom", "file": "report"})
    assert result.startswith("error") and says in result and not preview.sent and desk.clip == [(8, b"a picture")]


def test_a_file_not_seen_in_the_chat_is_not_called_sent(preview, toby, monkeypatch):  # noqa: F811
    monkeypatch.setattr(uia, "read", lambda hwnd: "")
    toby.run_tool("send_file", {"to": "mom", "file": "report"})
    assert "couldn't confirm" in toby._did.note


@pytest.mark.parametrize("said", ["send report.pdf to mom", "send report.pdf to mom on whatsapp", "message mom report.pdf"])
def test_a_file_name_is_not_sent_as_text(auto, preview, desk, monkeypatch, said):  # noqa: F811
    monkeypatch.setattr(auto.brain, "ask", lambda text: "ok")
    auto.handle(said)
    assert "<enter>" not in desk.got[CHAT] and not trust.your_message("mom", "report.pdf", "whatsapp", said)


def test_a_locked_pc_says_so(preview, toby, phone, events, monkeypatch):  # noqa: F811
    monkeypatch.setattr(winapi, "locked", lambda: True)
    assert "the PC is locked" in toby.run_tool("send_file", {"to": "mom", "file": "report"})
    assert not asked(events) and phone.pressed == []
