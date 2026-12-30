"""Toby's hands: typing into other apps, on a pretend desktop. No real window or key is touched."""

import pytest

from toby import buddy, core, details, tasks, tools, verify, winapi

CHAT, NOTES, TERM, CLAUDE = 1, 2, 3, 4


class Desk:
    """Open windows, which one is in front, and what each one received."""

    def __init__(self):
        self.titles = {CHAT: "Mom - WhatsApp", NOTES: "ideas.txt - Notepad", TERM: "PS C:\\work",
                       CLAUDE: "✳ fixing tests - claude"}
        self.exes = {CHAT: "WhatsApp.exe", NOTES: "notepad.exe", TERM: "WindowsTerminal.exe", CLAUDE: "odd.exe"}
        self.front = 99  # Toby itself
        self.got = {hwnd: "" for hwnd in self.titles}
        self.refuse_focus = self.held = self.admin = False
        self.on_type = lambda: None
        self.selected = {}  # hwnd: selected text
        self.clip, self.copies = [(8, b"a picture")], 0

    def box(self, hwnd):
        """What's in the message box now."""
        return self.got[hwnd].split("<ctrl+a>")[-1].replace("<shift+enter>", "\n").partition("<enter>")[0]

    def windows(self):
        return [winapi.Window(h, t, self.exes[h]) for h, t in self.titles.items()]

    def focus(self, hwnd):
        if not self.refuse_focus:
            self.front = hwnd
        return not self.refuse_focus

    def type_chars(self, text):
        self.got[self.front] += text
        self.on_type()

    def press(self, *keys):
        if keys == ("ctrl", "c"):
            if self.selected.get(self.front):
                self.set_clipboard(self.selected[self.front])
        elif keys == ("ctrl", "v"):
            if self.front in self.selected:
                self.selected[self.front] = self.get_clipboard()
            else:  # nothing selected: it lands at the cursor
                self.type_chars(self.get_clipboard())
        else:
            self.got[self.front] += f"<{'+'.join(keys)}>"

    def set_clipboard(self, text):
        self.put_clipboard([(13, text)])

    def put_clipboard(self, formats):
        self.clip, self.copies = list(formats), self.copies + 1

    def get_clipboard(self):
        return dict(self.clip).get(13, "")

    def check_can_type(self, hwnd):
        if self.admin:
            raise PermissionError("denied")


@pytest.fixture
def desk(monkeypatch):
    d = Desk()
    monkeypatch.setattr(winapi, "windows", d.windows)
    monkeypatch.setattr(winapi, "title", lambda hwnd: d.titles.get(hwnd, ""))
    monkeypatch.setattr(winapi, "window_class", lambda hwnd: "")
    monkeypatch.setattr(winapi, "front", lambda: d.front)
    monkeypatch.setattr(winapi, "modifier_held", lambda: d.held)
    for name in ("focus", "type_chars", "press", "check_can_type", "set_clipboard", "put_clipboard", "get_clipboard"):
        monkeypatch.setattr(winapi, name, getattr(d, name))
    monkeypatch.setattr(winapi, "save_clipboard", lambda: list(d.clip))
    monkeypatch.setattr(winapi, "clipboard_count", lambda: d.copies)
    monkeypatch.setattr(winapi, "window", lambda hwnd: next((w for w in d.windows() if w.hwnd == hwnd), None))
    monkeypatch.setattr(winapi, "last_window", NOTES)
    d.slept, clock = 0.0, tools.time.monotonic
    monkeypatch.setattr(tools.time, "sleep", lambda s: setattr(d, "slept", d.slept + s))  # only the clock moves on
    monkeypatch.setattr(tools.time, "monotonic", lambda: clock() + d.slept)
    monkeypatch.setattr(tools.uia, "message_boxes", lambda hwnd: [tools.uia.Box("Type a message", d.box(hwnd), None)]
                        if hwnd in d.got and "WhatsApp" in d.titles.get(hwnd, "") else [])
    monkeypatch.setattr(tools.uia, "focus", lambda box: True)
    return d


@pytest.fixture
def toby(cfg, events):
    return core.Assistant(cfg, events)


def asked(events):
    return [e[1] for e in events.log if e[0] == "confirm"]


# ---- type_into (#34) ---------------------------------------------------------------

def test_types_any_language_into_the_named_window(toby, desk):
    text = "नमस्ते, I'll be late 🦊 " + "x" * 50
    assert toby.run_tool("type_into", {"window": "whatsapp", "text": text}) == "Typed into WhatsApp."
    assert desk.got[CHAT] == text and not desk.got[NOTES]


def test_enter_always_asks_with_the_exact_text_and_window(toby, desk, events):
    tools.set_permission("type_into", "auto", toby.cfg)
    assert toby.run_tool("type_into", {"window": "mom", "text": "on my way", "press_enter": "true"}) == \
        "Sent in WhatsApp."
    assert asked(events) == ["Toby wants to: typing “on my way” into “Mom - WhatsApp” (I can't see which chat is open, "
                             "so check it first) and pressing Enter. I can't undo this. Allow?"]
    assert desk.got[CHAT] == "on my way<enter>"


def test_saying_no_types_nothing(toby, desk, events):
    events.allow = False
    assert "declined" in toby.run_tool("type_into", {"window": "mom", "text": "hi", "press_enter": True})
    assert not any(desk.got.values()) and desk.front == 99


@pytest.mark.parametrize("window, text, press_enter, risk", [
    ("notepad", "hello", False, "write"),
    ("notepad", "one\ntwo", False, "write"),  # it's pasted, so a new line presses no Enter
    ("work", "one\ntwo", False, "sensitive"),
    ("notepad", "hello", True, "sensitive"),
    ("work", "dir", False, "sensitive"),  # a terminal
    ("claude", "hello", False, "sensitive"),
])
def test_typing_risk(desk, window, text, press_enter, risk):
    args = tools.TOOLS["type_into"]["prepare"]({"window": window, "text": text, "press_enter": press_enter})
    assert tools.risk_of("type_into", args) == risk


def test_old_console_windows_are_terminals_too(desk, monkeypatch):
    monkeypatch.setattr(winapi, "window_class", lambda hwnd: "ConsoleWindowClass")
    assert tools.is_terminal(winapi.Window(9, "my script", "python.exe"))


def test_the_approved_window_is_the_one_typed_into(toby, desk, events):
    def say_yes(question):  # while you read the question, another WhatsApp window opens in front
        desk.titles = {7: "Boss - WhatsApp", **desk.titles}
        desk.exes[7], desk.got[7] = "WhatsApp.exe", ""
        return True

    events.confirm = say_yes
    toby.run_tool("type_into", {"window": "whatsapp", "text": "love you", "press_enter": True})
    assert desk.got[CHAT] == "love you<enter>" and desk.got[7] == ""


def test_the_ai_cannot_pick_the_window_behind_the_approval(toby, desk):
    toby.run_tool("type_into", {"window": "notepad", "text": "hi", "win": [CHAT, "x", "y"]})
    assert desk.got[NOTES] == "hi" and not desk.got[CHAT]


def test_stops_when_you_switch_windows(toby, desk):
    desk.on_type = lambda: setattr(desk, "front", NOTES)
    out = toby.run_tool("type_into", {"window": "whatsapp", "text": "a" * 20, "press_enter": True})
    assert out.startswith("error:") and "stopped typing part-way" in out
    assert desk.got[CHAT] == "a" and not desk.got[NOTES]  # nothing more, and no Enter


def test_no_enter_when_the_window_changes_at_the_end(toby, desk):
    desk.on_type = lambda: desk.got[CHAT] == "hi" and setattr(desk, "front", NOTES)
    assert "didn't send it" in toby.run_tool("type_into", {"window": "mom", "text": "hi", "press_enter": True})
    assert desk.got[CHAT] == "hi" and not desk.got[NOTES]


def test_cancelling_the_task_stops_the_typing(toby, desk):
    task = tasks.Task(1, "x")
    tasks._local.task = task
    desk.on_type = task.cancelled.set
    try:
        assert "cancelled" in toby.run_tool("type_into", {"window": "notepad", "text": "a" * 20})
        assert desk.got[NOTES] == "a"
    finally:
        tasks._local.task = None


@pytest.mark.parametrize("problem, says", [
    ({"refuse_focus": True}, "isn't the window in front"), ({"held": True}, "being held down"),
    ({"admin": True}, "admin rights"),
])
def test_types_nothing_when_it_cannot_be_sure(toby, desk, problem, says):
    vars(desk).update(problem)
    out = toby.run_tool("type_into", {"window": "notepad", "text": "hi"})
    assert out.startswith("error:") and says in out and not any(desk.got.values())


def test_another_tab_in_the_same_window_is_not_the_same_window(toby, desk, events):
    events.confirm = lambda q: desk.titles.update({CHAT: "Boss - WhatsApp"}) or True
    assert "isn't open there" in toby.run_tool("type_into", {"window": "mom", "text": "hi", "press_enter": True})
    events.confirm = lambda q: desk.titles.update({CHAT: "(2) Boss - WhatsApp"}) or True  # only a counter
    assert toby.run_tool("type_into", {"window": "boss", "text": "hi", "press_enter": True}) == "Sent in WhatsApp."


def test_a_long_text_is_pasted_and_what_you_copied_comes_back(toby, desk):
    text = "Unit tests\n\n" + "One small part at a time.\n" * 60 + "The end"
    assert toby.run_tool("type_into", {"window": "whatsapp", "text": text}) == "Typed into WhatsApp."
    assert desk.got[CHAT] == text and desk.clip == [(8, b"a picture")]  # no Enter, so nothing is sent on the way


def test_a_paste_goes_nowhere_else(toby, desk, monkeypatch):
    monkeypatch.setattr(winapi, "set_clipboard", lambda text: setattr(desk, "front", NOTES))  # a window pops up just then
    assert "so I typed nothing" in toby.run_tool("type_into", {"window": "whatsapp", "text": "a" * 50})
    assert not any(desk.got.values()) and desk.clip == [(8, b"a picture")]


def test_a_new_line_still_asks_where_it_can_run_something(desk):
    desk.titles[NOTES], desk.exes[NOTES] = "main.py - Visual Studio Code", "Code.exe"
    assert tools.risk_of("type_into", tools.TOOLS["type_into"]["prepare"]({"window": "studio", "text": "a\nb"})) == "sensitive"


def test_hidden_characters_are_not_typed(toby, desk, events):
    toby.run_tool("type_into", {"window": "notepad", "text": "a\tb\x1b[c\u202ed\r\ne"})
    assert desk.got[NOTES] == "a b [c d\ne"
    assert "“a b [c d\ne”" in asked(events)[0]


def test_text_too_long_to_show_is_not_offered_for_sending(toby, desk, events):
    assert "too long" in toby.run_tool("type_into", {"window": "mom", "text": "a" * 700, "press_enter": True})
    assert not asked(events)
    assert toby.run_tool("type_into", {"window": "notepad", "text": "a" * 700}).startswith("Typed")
    assert "(700 characters)" in asked(events)[0]


def test_missing_window_and_bad_flag(toby, desk, events):
    assert "no open window" in toby.run_tool("type_into", {"window": "photoshop", "text": "hi"})
    assert "true or false" in toby.run_tool("type_into", {"window": "mom", "text": "hi", "press_enter": "maybe"})
    assert events.log == []


# ---- rewrite the selection (#45) ---------------------------------------------------

@pytest.fixture
def ai(toby, monkeypatch):
    """What the AI was asked to rewrite; answers in capitals."""
    asked_for = []
    monkeypatch.setattr(tools, "rewrite_text", lambda text, how: asked_for.append((text, how)) or text.upper())
    return asked_for


def test_rewrites_the_selection_in_place(toby, desk, events, ai):
    desk.selected[NOTES] = "  send it now\n"
    out = toby.run_tool("rewrite_selection", {"how": "polite"})
    assert out.startswith("Rewrote it in Notepad.")
    assert ai == [("  send it now\n", "polite")] and desk.selected[NOTES] == "  SEND IT NOW\n"
    assert desk.clip == [(8, b"a picture")]  # what you had copied is back
    assert asked(events) == ["Toby wants to: rewriting the text you selected in “ideas.txt - Notepad” (polite). Allow?"]


@pytest.fixture
def rewritten(toby, desk, ai, monkeypatch):
    """Notepad after "make it polite": Ctrl+Z there takes the rewrite back. Returns the text on screen."""
    screen = {"text": "hello SEND IT bye"}
    monkeypatch.setattr(tools.uia, "read", lambda hwnd: screen["text"])
    desk.selected[NOTES] = "send it"
    toby.run_tool("rewrite_selection", {"how": "polite"})
    press = winapi.press
    monkeypatch.setattr(winapi, "press", lambda *keys: screen.update(text=screen["then"]) if keys == ("ctrl", "z")
                        else press(*keys))
    screen["then"] = "hello send it bye"
    return screen


def test_undo_that_brings_the_old_text_back(rewritten, desk):
    said, ok = buddy.undo()
    assert ok and said.startswith("Undone: rewriting the text") and rewritten["text"] == "hello send it bye"
    assert desk.clip == [(8, b"a picture")]


def test_undo_leaves_later_changes_alone(rewritten, desk):
    rewritten["text"] = "you wrote something else"  # the rewrite is gone: Ctrl+Z would undo your own typing
    said, ok = buddy.undo()
    assert not ok and "on the clipboard" in said
    assert rewritten["text"] == "you wrote something else" and desk.get_clipboard() == "send it"


def test_undo_is_honest_when_ctrl_z_undid_something_else(rewritten, desk):
    rewritten["then"] = "hello SEND IT"  # it took back a later edit; the rewrite is still there
    said, ok = buddy.undo()
    assert not ok and desk.get_clipboard() == "send it"


def test_nothing_to_undo_when_nothing_was_pasted(toby, desk, ai):
    toby.run_tool("rewrite_selection", {"how": "polite"})  # nothing was selected
    assert "nothing to undo" in buddy.undo()[0]


def test_works_in_the_window_you_asked_from(toby, desk, ai):
    task = tasks.Task(1, "make it polite")  # asked from Notepad
    winapi.last_window = CHAT
    desk.selected = {NOTES: "a", CHAT: "b"}
    tasks._local.task = task
    try:
        toby.run_tool("rewrite_selection", {"how": "polite"})
    finally:
        tasks._local.task = None
    assert desk.selected == {NOTES: "A", CHAT: "b"}


def test_never_presses_ctrl_c_in_a_terminal(toby, desk, events, ai):
    winapi.last_window = TERM
    desk.selected[TERM] = "npm run dev"
    assert "terminal" in toby.run_tool("rewrite_selection", {"how": "polite"})
    with pytest.raises(tools.ToolError, match="terminal"):
        tools.copy_selection(winapi.window(TERM))
    assert not ai and not asked(events) and desk.front == 99


def test_nothing_selected_or_too_much(toby, desk, ai):
    assert "no text is selected" in toby.run_tool("rewrite_selection", {"how": "polite"})
    desk.selected[NOTES] = "a" * 3001
    assert "3001 characters" in toby.run_tool("rewrite_selection", {"how": "polite"})
    assert not ai and desk.clip == [(8, b"a picture")]


def test_does_not_paste_somewhere_else(toby, desk, monkeypatch):
    desk.selected = {NOTES: "a", CHAT: "b"}
    monkeypatch.setattr(tools, "rewrite_text", lambda text, how: setattr(desk, "front", CHAT) or "new")
    assert "changed nothing" in toby.run_tool("rewrite_selection", {"how": "polite"})
    assert desk.selected == {NOTES: "a", CHAT: "b"} and desk.clip == [(8, b"a picture")]


def test_ai_trouble_leaves_the_text_alone(toby, desk, monkeypatch):
    def fail(text, how):
        raise core.BrainError("I can't reach Groq.")

    desk.selected[NOTES] = "a"
    monkeypatch.setattr(tools, "rewrite_text", fail)
    assert toby.run_tool("rewrite_selection", {"how": "polite"}) == "error: I can't reach Groq."
    assert desk.selected[NOTES] == "a" and desk.clip == [(8, b"a picture")]


def test_unknown_window(toby, desk, ai):
    winapi.last_window = 0
    assert "which window" in toby.run_tool("rewrite_selection", {"how": "polite"})


# ---- read the window (#46) ---------------------------------------------------------

def test_reads_the_window_you_are_in_without_touching_it(toby, desk, events, monkeypatch):
    monkeypatch.setattr(tools.uia, "read", {NOTES: "KeyError: 'name'"}.get)
    assert toby.run_tool("read_window", {}) == "Window: ideas.txt - Notepad\nKeyError: 'name'"
    assert not asked(events) and desk.front == 99  # reading needs no focus and no keys
    tools.set_permission("read_window", "off", toby.cfg)
    assert "turned off" in toby.run_tool("read_window", {})


def test_long_text_keeps_the_useful_end(toby, desk, monkeypatch):
    monkeypatch.setattr(tools.uia, "read", lambda hwnd: "START" + "." * 9000 + "END")
    page = toby.run_tool("read_window", {})
    winapi.last_window = TERM
    terminal = toby.run_tool("read_window", {})
    assert "START" in page and "END" not in page
    assert "END" in terminal and "START" not in terminal


def test_uses_the_selection_when_the_app_shares_nothing(toby, desk, monkeypatch):
    monkeypatch.setattr(tools.uia, "read", lambda hwnd: "")
    assert "Select the part" in toby.run_tool("read_window", {})
    desk.selected[NOTES] = "error 0x80070005"
    assert "0x80070005" in toby.run_tool("read_window", {})
    assert desk.clip == [(8, b"a picture")]


def test_no_ctrl_c_when_a_terminal_shares_nothing(toby, desk, monkeypatch):
    monkeypatch.setattr(tools.uia, "read", lambda hwnd: "")
    winapi.last_window, desk.selected[TERM] = TERM, "npm run dev"
    assert "can't read the text in that terminal" in toby.run_tool("read_window", {})
    assert desk.front == 99


# ---- reply in context (#47) --------------------------------------------------------

@pytest.fixture
def chat(desk, monkeypatch):
    """A chat window with one message box. chat.boxes / chat.can_focus change what Toby finds."""
    from types import SimpleNamespace

    c = SimpleNamespace(boxes=[tools.uia.Box("Type a message to Mom", "", None)], can_focus=True)
    desk.titles[CHAT] = "(2) WhatsApp - Google Chrome"
    monkeypatch.setattr(winapi, "last_window", CHAT)
    monkeypatch.setattr(tools.uia, "message_boxes", lambda hwnd: [b._replace(text=b.text + desk.box(CHAT)) for b in c.boxes])
    monkeypatch.setattr(tools.uia, "focus", lambda box: c.can_focus)
    return c


def test_reply_asks_with_the_chat_and_the_exact_text(toby, desk, events, chat):
    tools.set_permission("reply_here", "auto", toby.cfg)  # sending asks anyway
    assert toby.run_tool("reply_here", {"text": "I'll come at 6"}) == "Sent to Mom in WhatsApp."
    assert asked(events) == ["Toby wants to: sending “I'll come at 6” to “Mom” in WhatsApp. I can't undo this. Allow?"]
    assert desk.got[CHAT] == "I'll come at 6<enter>"


@pytest.mark.parametrize("title, box, app, to", [
    ("WhatsApp", "Type a message", "WhatsApp", ""),
    ("WhatsApp", "Type to Family group", "WhatsApp", "Family group"),
    ("Chat | Priya S | Microsoft Teams", "Type a message", "Teams", "Priya S"),
    ("(1) Priya S | Microsoft Teams - Microsoft Edge", "Type a message", "Teams", "Priya S"),
    ("Chat | Microsoft Teams", "Type a message", "Teams", ""),
    ("Lunch - Friday - me@x.com - Gmail - Google Chrome", "Message Body", "Gmail", "Lunch - Friday"),
    ("Sent invoice for May - me@x.com - Gmail", "Message Body", "Gmail", "Sent invoice for May"),
    ("Inbox (4) - me@x.com - Gmail - Google Chrome", "Message Body", "Gmail", ""),
    ("Mail - Sam Lee - Outlook - Microsoft Edge", "Message body, press Alt+F10 to exit", "Outlook", ""),
    ("How to use WhatsApp safely - Blog - Google Chrome", "Reply", None, ""),
])
def test_knows_the_app_and_the_open_chat(title, box, app, to):
    win = winapi.Window(1, title, "chrome.exe")
    assert tools._messenger(win) == app
    if app:
        assert tools._open_chat(app, win, tools.uia.Box(box, "", None)) == to


@pytest.mark.parametrize("title, exe, box, head, app, to", [
    ("@Mom - Discord", "Discord.exe", "Message @Mom", "", "Discord", "Mom"),
    ("#general | My Server - Discord", "Discord.exe", "Message #general", "", "Discord", "#general"),
    ("Friends - Discord", "Discord.exe", "Message", "", "Discord", ""),
    ("Discord | @Mom - Google Chrome", "chrome.exe", "Message @Mom", "", "Discord", "Mom"),
    ("Mom – (3)", "Telegram.exe", "Write a message...", "Mom", "Telegram", "Mom"),
    ("Telegram Web - Google Chrome", "chrome.exe", "Message", "Mom", "Telegram", "Mom"),
    ("Signal (2)", "Signal.exe", "Message", "Signal", "Signal", ""),
    ("Signal", "Signal.exe", "Message", "Mom", "Signal", "Mom"),
])
def test_knows_the_open_chat_in_other_messengers(monkeypatch, title, exe, box, head, app, to):
    monkeypatch.setattr(tools.uia, "heading", lambda hwnd, box: head)
    win = winapi.Window(1, title, exe)
    assert tools._messenger(win) == app and tools._open_chat(app, win, tools.uia.Box(box, "", None)) == to


def test_mail_is_sent_with_ctrl_enter(toby, desk, chat):
    desk.titles[CHAT] = "Lunch - me@x.com - Gmail - Google Chrome"
    chat.boxes = [tools.uia.Box("Message Body", "", None)]
    assert toby.run_tool("reply_here", {"text": "Yes"}) == "Sent to Lunch in Gmail."
    assert desk.got[CHAT] == "Yes<ctrl+enter>"


def test_draft_only_is_never_sent(toby, desk, events, chat):
    toby.cfg["write_actions"] = "auto"
    assert "not sent" in toby.run_tool("reply_here", {"text": "see you", "send": False})
    assert desk.got[CHAT] == "see you" and not asked(events)


def test_asks_who_it_is_for_when_it_cannot_tell(toby, desk, events, chat):
    chat.boxes = [tools.uia.Box("Type a message", "", None)]
    assert "Ask the user" in toby.run_tool("reply_here", {"text": "hi"})
    assert not asked(events)
    assert toby.run_tool("reply_here", {"text": "hi", "chat": "Mom"}) == "Sent to Mom in WhatsApp."
    assert "I can't see which chat is open; you said “Mom”" in asked(events)[0]


def test_an_unsent_draft_is_part_of_the_question(toby, desk, events, chat):
    chat.boxes = [tools.uia.Box("Type a message to Mom", "I hate this", None)]
    toby.run_tool("reply_here", {"text": "hi"})
    assert "already in the box: “I hate this”" in asked(events)[0]


@pytest.mark.parametrize("change, says", [
    (lambda c, d: setattr(c, "boxes", []), "can't find a message box"),
    (lambda c, d: setattr(c, "boxes", c.boxes * 2), "more than one"),
    (lambda c, d: setattr(c, "boxes", [tools.uia.Box("Type a message to Boss", "", None)]), "another chat"),
    (lambda c, d: setattr(c, "boxes", [tools.uia.Box("Type a message to Mom", "half a thought", None)]), "changed"),
    (lambda c, d: setattr(c, "can_focus", False), "couldn't put the cursor"),
    (lambda c, d: d.titles.update({CHAT: "YouTube - Google Chrome"}), "isn't open there"),
])
def test_types_nothing_if_anything_changed_while_asking(toby, desk, events, chat, change, says):
    events.confirm = lambda q: change(chat, desk) or True
    out = toby.run_tool("reply_here", {"text": "love you"})
    assert out.startswith("error:") and says in out and not any(desk.got.values())


def test_not_sent_if_the_chat_changes_while_typing(toby, desk, chat):
    desk.on_type = lambda: setattr(chat, "boxes", [tools.uia.Box("Type a message to Boss", "", None)])
    assert "didn't send it" in toby.run_tool("reply_here", {"text": "love you"})
    assert "<enter>" not in desk.got[CHAT]


def test_reply_needs_a_messaging_app_and_the_right_chat(toby, desk, events, chat):
    assert "not “Boss”" in toby.run_tool("reply_here", {"text": "hi", "chat": "Boss"})
    winapi.last_window = NOTES
    assert "isn't WhatsApp" in toby.run_tool("reply_here", {"text": "hi"})
    assert not asked(events) and not any(desk.got.values())


# ---- tell Claude (#36) -------------------------------------------------------------

@pytest.fixture
def claude(desk, monkeypatch):
    """A terminal running Claude Code. claude["screen"] is what it shows; typing appears on it."""
    shown = {"screen": "Welcome back!\n> \n? for shortcuts", "echo": True}
    desk.exes[CLAUDE] = "WindowsTerminal.exe"
    monkeypatch.setattr(tools.uia, "read", lambda hwnd: shown["screen"] and
                        shown["screen"] + ("\n> " + desk.got[CLAUDE] if shown["echo"] and desk.got[CLAUDE] else ""))
    return shown


def test_tells_claude_after_asking(toby, desk, events, claude):
    assert toby.run_tool("tell_claude", {"message": "make 4 agents:\none lead"}) .startswith("Sent to Claude Code.")
    assert asked(events) == ["Toby wants to: telling Claude Code in “✳ fixing tests - claude”: "
                             "“make 4 agents: one lead”. I can't undo this. Allow?"]
    assert desk.got[CLAUDE] == "make 4 agents: one lead<enter>"


@pytest.mark.parametrize("title, exe, found", [
    ("✳ Fix login", "WindowsTerminal.exe", True), ("⠂ Fix login", "powershell.exe", True),
    ("Claude", "claude.exe", False),  # the desktop app
    ("Claude - Google Chrome", "chrome.exe", False), ("PS C:\\work", "WindowsTerminal.exe", False),
])
def test_finds_claude_code_only_in_terminals(desk, title, exe, found):
    desk.titles, desk.exes = {5: title}, {5: exe}
    assert bool(tools.coding.claude_windows()) == found


def test_asks_which_session_when_there_are_several(toby, desk, events, claude):
    desk.titles[TERM] = "⠂ write docs"
    out = toby.run_tool("tell_claude", {"message": "go on"})
    assert "ask which" in out and "write docs" in out and "fixing tests" in out and not asked(events)
    toby.run_tool("tell_claude", {"message": "go on", "session": "fixing"})
    assert desk.got[CLAUDE] == "go on<enter>" and not desk.got[TERM]


@pytest.mark.parametrize("screen, says", [
    ("bye!\nPS C:\\work>", "isn't running"), ("bye!\nme@pc MINGW64 ~/x\n$", "isn't running"),
    ("Do you want to proceed?\n❯ 1. Yes\n  2. No\n", "Answer that first"), ("", "can't see"),
])
def test_types_nothing_unless_claude_is_ready_for_a_message(toby, desk, claude, screen, says):
    claude["screen"] = screen
    assert says in toby.run_tool("tell_claude", {"message": "delete the old logs"})
    assert not desk.got[CLAUDE]


def test_enter_only_once_the_message_is_on_screen(toby, desk, claude):
    claude["echo"] = False
    assert "didn't press Enter" in toby.run_tool("tell_claude", {"message": "hello"})
    assert desk.got[CLAUDE] == "hello"


def test_another_tab_gets_nothing(toby, desk, events, claude):
    events.confirm = lambda q: desk.titles.update({CLAUDE: "PS C:\\work"}) or True
    assert "typed nothing" in toby.run_tool("tell_claude", {"message": "hello"})
    assert not desk.got[CLAUDE]


def test_shell_escape_and_empty_messages_are_refused(toby, desk, events, claude):
    for bad in ("!del *", "  ", "x" * 700):
        assert toby.run_tool("tell_claude", {"message": bad}).startswith("error:")
    assert not asked(events)


def test_new_session_starts_in_the_folder(toby, events, monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(tools.coding, "claude_windows", lambda: [])
    monkeypatch.setattr(tools.shutil, "which", lambda name: "claude")
    monkeypatch.setattr(tools.subprocess, "Popen", lambda cmd, **k: started.append((cmd, k)))
    args = {"message": '--resume say "hi" --yolo\\', "new_session": True, "folder": str(tmp_path)}
    assert "Started" in toby.run_tool("tell_claude", args)
    (cmd, options), = started
    assert options["cwd"] == tmp_path and options["env"]["TOBY_MESSAGE"] == "resume say 'hi' --yolo"
    assert "yolo" not in " ".join(cmd)  # the message is never part of the command line
    assert tools.last_project() == tmp_path
    assert "resume say 'hi' --yolo" in asked(events)[0] and str(tmp_path) in asked(events)[0]
    tools.PROJECT_FILE.unlink()
    monkeypatch.setattr(tools, "_project", None)
    assert "Which project folder" in toby.run_tool("tell_claude", {"message": "hi", "new_session": True})
    events.allow = False
    toby.run_tool("tell_claude", args)
    assert len(started) == 1


@pytest.mark.parametrize("seen, heard", [(True, "Typed into Notepad." + verify.SEEN),
                                         (False, "Typed into Notepad." + verify.NOT_SURE), (None, "Typed into Notepad." + verify.UNSEEN)])
def test_the_ai_hears_whether_the_typing_arrived(toby, desk, monkeypatch, seen, heard):
    monkeypatch.setattr(tools, "type_text", lambda *a, **k: seen)
    assert toby._ai_step("type_into", {"window": "notepad", "text": "hi"}) == heard


def test_the_question_names_spotify_and_not_the_song(toby, desk, events):
    desk.titles[NOTES], desk.exes[NOTES] = "AP Dhillon - TERE TE", "Spotify.exe"  # what the owner got on 2026-12-26
    toby.run_tool("type_into", {"window": "spotify", "text": "straight up", "press_enter": True})
    assert asked(events) == ["Toby wants to: typing “straight up” into “Spotify” and pressing Enter. I can't undo this. Allow?"]
    win = winapi.Window(NOTES, "AP Dhillon - TERE TE", "Spotify.exe")
    assert "TERE" not in str(details.rows("type_into", {"text": "x", "win": win, "press_enter": True}))
    assert tools._app_name(win) == "Spotify" and tools.shown_as(win._replace(exe="notepad.exe")) == win.title


# ---- Enter in a search box is a search (PL2.3) ---------------------------------------------------

@pytest.fixture
def spotify(desk, toby, monkeypatch):
    toby.cfg["write_actions"] = "auto"
    desk.titles[NOTES], desk.exes[NOTES] = "AP Dhillon - TERE TE", "Spotify.exe"
    desk.name = "What do you want to play? Search"
    monkeypatch.setattr(tools.uia, "cursor", lambda: tools.uia.Field(desk.name, None, False, False))
    return desk


SEARCH = {"window": "spotify", "text": "straight up", "press_enter": True}


def test_enter_in_a_search_box_needs_no_question(toby, spotify, events):
    assert toby.run_tool("type_into", SEARCH) == "Searched in Spotify."
    assert asked(events) == [] and spotify.got[NOTES] == "straight up<enter>"
    toby.cfg["write_actions"] = "ask"  # it's still a change
    toby.run_tool("type_into", SEARCH)
    assert asked(events) == ["Toby wants to: typing “straight up” into “Spotify” to search. Allow?"]


@pytest.mark.parametrize("box, exe", [("Message Mom", "Spotify.exe"), ("Reply to search team", "Spotify.exe"),
                                      ("", "Spotify.exe"), ("Research notes", "Spotify.exe"),
                                      ("Search box", "SearchHost.exe")])  # the Start menu: Enter opens a program
def test_enter_anywhere_else_still_asks(toby, spotify, events, box, exe):
    spotify.name, spotify.exes[NOTES] = box, exe
    toby.run_tool("type_into", {**SEARCH, "window": "TERE"})
    assert len(asked(events)) == 1


def test_the_ai_cannot_say_it_is_a_search_box(toby, spotify, events):
    spotify.name = "Message Mom"
    toby.run_tool("type_into", {**SEARCH, "search": "Message Mom"})
    assert len(asked(events)) == 1


def test_the_cursor_that_left_the_search_box_stops_it(toby, spotify, events):
    toby.cfg["write_actions"] = "ask"
    events.confirm = lambda question: setattr(spotify, "name", "Message Mom") or True
    assert "isn't in the search box any more" in toby.run_tool("type_into", SEARCH) and spotify.got[NOTES] == ""


def test_the_next_song_does_not_stop_the_typing(toby, spotify, events):
    def next_song(question):
        spotify.titles[NOTES] = "Karan Aujla - Straight Up"
        return True

    toby.cfg["write_actions"], events.confirm = "ask", next_song
    assert toby.run_tool("type_into", SEARCH) == "Searched in Spotify."
    spotify.titles[NOTES] = "AP Dhillon - TERE TE"

    def another_app(question):
        spotify.exes[NOTES] = "notepad.exe"
        return True

    events.confirm = another_app
    assert "isn't open there any more" in toby.run_tool("type_into", SEARCH)


@pytest.mark.parametrize("kind, risk", [("#32770", "write"), ("SomeApp", "sensitive")])
def test_a_file_name_needs_no_question(toby, desk, events, monkeypatch, kind, risk):
    """MN6.1: Enter in Windows' own Save as box; an app's own box of that name is any box."""
    desk.titles[NOTES] = "Save as"
    monkeypatch.setattr(winapi, "window_class", lambda hwnd: kind)
    monkeypatch.setattr(tools.uia, "cursor", lambda: tools.uia.Field("File name:", None, False, False))
    toby.cfg["write_actions"] = "auto"
    out = toby.run_tool("type_into", {"window": "save as", "text": "testing.txt", "press_enter": True})
    assert out == ("Entered in Save as." if risk == "write" else "Sent in Save as.")
    assert desk.got[NOTES] == "testing.txt<enter>" and len(asked(events)) == (risk == "sensitive")
