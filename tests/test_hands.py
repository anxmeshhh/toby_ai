"""Toby's hands: typing into other apps, on a pretend desktop. No real window or key is touched."""

import pytest

from toby import core, tasks, tools, winapi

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
            self.selected[self.front] = self.get_clipboard()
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
    monkeypatch.setattr(tools.time, "sleep", lambda s: None)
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
    assert asked(events) == ["Toby wants to: typing “on my way” into “Mom - WhatsApp” and pressing Enter. Allow?"]
    assert desk.got[CHAT] == "on my way<enter>"


def test_saying_no_types_nothing(toby, desk, events):
    events.allow = False
    assert "declined" in toby.run_tool("type_into", {"window": "mom", "text": "hi", "press_enter": True})
    assert not any(desk.got.values()) and desk.front == 99


@pytest.mark.parametrize("window, text, press_enter, risk", [
    ("notepad", "hello", False, "write"),
    ("notepad", "one\ntwo", False, "sensitive"),  # a new line can send or run something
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
    out = toby.run_tool("type_into", {"window": "whatsapp", "text": "a" * 60, "press_enter": True})
    assert out.startswith("error:") and "stopped typing part-way" in out
    assert desk.got[CHAT] == "a" * 20 and not desk.got[NOTES]  # nothing more, and no Enter


def test_no_enter_when_the_window_changes_at_the_end(toby, desk):
    desk.on_type = lambda: setattr(desk, "front", NOTES)
    assert "didn't send it" in toby.run_tool("type_into", {"window": "mom", "text": "hi", "press_enter": True})
    assert desk.got[CHAT] == "hi" and not desk.got[NOTES]


def test_cancelling_the_task_stops_the_typing(toby, desk):
    task = tasks.Task(1, "x")
    tasks._local.task = task
    desk.on_type = task.cancelled.set
    try:
        assert "cancelled" in toby.run_tool("type_into", {"window": "notepad", "text": "a" * 60})
        assert desk.got[NOTES] == "a" * 20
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


def test_hidden_characters_are_not_typed(toby, desk, events):
    toby.run_tool("type_into", {"window": "notepad", "text": "a\tb\x1b[c\u202ed\r\ne"})
    assert desk.got[NOTES] == "a b [c d<shift+enter>e"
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
    assert tools.last_rewrite["original"] == "  send it now\n"
    assert asked(events) == ["Toby wants to: rewriting the text you selected in “ideas.txt - Notepad” (polite). Allow?"]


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
