"""Who has the keyboard, and stopping it at once. No real key or window is touched."""

import threading
import time
from types import SimpleNamespace

import pytest
from test_buddy import hud_ov  # noqa: F401
from test_hands import CHAT, NOTES, desk, toby  # noqa: F401  (the pretend desktop)
from test_overlay import ov, pump, submit, texts  # noqa: F401

from toby import buddy, buttons, driving, overlay, tasks, tools, uia, winapi


@pytest.fixture
def task():
    tasks._local.task = tasks.Task(1, "x")
    yield tasks._local.task
    tasks._local.task = None


def test_knows_who_has_the_keyboard():
    assert driving.now() is None and not driving.stop()
    with driving.hands("typing") as outer:
        assert driving.now() is outer
        with driving.hands("something inside it") as inner:
            assert inner is outer
        assert driving.now().what == "typing"
    assert driving.now() is None


def test_stop_ends_the_typing_and_the_task(toby, desk, task):  # noqa: F811
    desk.on_type = driving.stop
    out = toby.run_tool("type_into", {"window": "whatsapp", "text": "a" * 20, "press_enter": True})
    assert out == "error: you stopped me; I stopped typing part-way"
    assert desk.got[CHAT] == "a" and task.cancelled.is_set()
    assert "cancelled" in toby.run_tool("type_into", {"window": "notepad", "text": "hi"})  # no second try
    assert not desk.got[NOTES] and driving.now() is None


def test_stop_also_reaches_the_job_that_waits_for_its_turn():
    said, waiting = [], threading.Event()

    def second():
        waiting.set()
        try:
            with driving.hands("second"):
                said.append("typed")
        except tools.ToolError as exc:
            said.append(str(exc))

    with driving.hands("first"):
        other = threading.Thread(target=second, daemon=True)
        other.start()
        assert waiting.wait(5)
        while len(driving._drives) < 2:
            pass
        assert driving.now().what == "first"
        assert driving.stop()
    other.join(5)
    assert said == ["you stopped me; I did nothing"] and driving.now() is None


def test_esc_in_any_app_stops_it_but_not_one_from_before(monkeypatch):
    taps = [True, False, False, True]  # the first was before Toby started
    monkeypatch.setattr(winapi, "escape_pressed", lambda: bool(taps) and taps.pop(0))
    with driving.hands("typing") as drive:
        assert drive.stopped.wait(5) and not taps
        with pytest.raises(tools.ToolError, match="you stopped me; I typed nothing"):
            driving.check("typed nothing")


@pytest.mark.parametrize("when, stops", [("between two parts", True), ("long before", False), ("in a question", False), ("another step", False)])
def test_an_esc_between_two_parts_of_a_step(monkeypatch, task, when, stops):
    """Finding a chat, counting down and typing each take the keyboard for themselves."""
    esc = [False]
    monkeypatch.setattr(winapi, "escape_pressed", lambda: (esc[0], esc.__setitem__(0, False))[0])
    driving.new_step()
    with driving.hands("finding Mom"):
        pass
    if when == "long before":
        driving._mine.drove -= 3
    if when == "in a question":
        with driving.stoppable():
            pass
    if when == "another step":
        driving.new_step()
    esc[0] = True
    if stops:
        with pytest.raises(tools.ToolError, match="did nothing more"), driving.hands("sending to Mom"):
            pass
    else:
        with driving.hands("sending to Mom"):
            driving.check("typed nothing")
    assert task.cancelled.is_set() == stops and driving.now() is None


def test_no_key_leaves_after_stop(monkeypatch, task):
    sent = []
    monkeypatch.setattr(winapi, "user32", SimpleNamespace(SendInput=lambda n, events, size: sent.append(n) or n,
                                                          GetAsyncKeyState=lambda key: 0))
    with driving.hands("typing"):
        winapi.type_chars("a")
        driving.stop()
        for key in (lambda: winapi.type_chars("b"), lambda: winapi.press("enter"), lambda: winapi.press("ctrl", "v")):
            with pytest.raises(tools.ToolError, match="you stopped me"):
                key()
    assert len(sent) == 1


def test_nothing_goes_to_google_after_stop(monkeypatch, task):
    from toby.connectors import company, google, oauth

    asked = []
    monkeypatch.setattr(company.Company, "access_token", lambda self, name: "x")
    monkeypatch.setattr(oauth, "fetch", lambda method, *a, **k: asked.append(method) or {})
    task.cancelled.set()
    with pytest.raises(tools.ToolError, match="sent nothing to Google"):
        google.api("gmail", "POST", "https://x/send", body={})
    google.api("gmail", "GET", "https://x")
    assert asked == ["GET"]


@pytest.mark.parametrize("by_ai", [True, False])
def test_stop_does_not_wait_for_the_ai(toby, desk, task, by_ai):  # noqa: F811
    desk.on_type = driving.stop
    if by_ai:
        toby.brain.ask = lambda text: toby._ai_step("type_into", {"window": "notepad", "text": "a" * 20}) + " and the AI went on"
        assert toby.handle("write something in notepad for me") == ("Cancelled.", False)
    else:  # a shortcut that you stopped must not end up at the AI
        toby.brain.ask = lambda text: pytest.fail("asked the AI")
        toby._from_recipe = lambda *a, **k: ("", toby.run_tool("type_into", {"window": "notepad", "text": "a" * 20}))
        assert toby.handle("write something in notepad for me") == ("Cancelled.", False)
    assert desk.got[NOTES] == "a"


def test_stop_ends_the_wait_for_another_try(toby, monkeypatch, task):  # noqa: F811
    tries = []

    def broken(**args):
        tries.append(1)
        threading.Timer(0.05, driving.stop).start()
        raise ConnectionError("no internet")

    monkeypatch.setitem(tools.TOOLS["system_status"], "fn", broken)
    began = time.monotonic()
    assert "stopped trying" in toby.run_tool("system_status", {})
    assert len(tries) == 1 and time.monotonic() - began < 0.4 and not driving._held


def test_esc_is_yours_when_only_a_question_is_open(task):
    with driving.stoppable():
        assert not driving.stop(by_key=True) and not task.cancelled.is_set()
        assert driving.stop() and task.cancelled.is_set()


def test_the_esc_watcher_ends_with_the_job():
    with driving.hands("typing"):
        assert any(t.name == "toby-escape" for t in threading.enumerate())
    end = time.time() + 5
    while any(t.name == "toby-escape" for t in threading.enumerate()):
        assert time.time() < end


def test_the_hotkey_only_stops_it(monkeypatch):
    did = []
    bar = type("Bar", (), {"hush": lambda self: False, "cfg": {"voice_input": False}, "_post": lambda self, m: did.append(m)})()
    with driving.hands("typing") as drive:
        overlay.Overlay._hotkey_pressed(bar)
        assert drive.stopped.is_set() and not did
    overlay.Overlay._hotkey_pressed(bar)
    assert did == ["toggle"]


@pytest.fixture
def quiet_bar(monkeypatch):
    """Records when the bar would come up or go away, instead of doing it."""
    did = []

    def appear(self):
        self.visible = True
        did.append("up")

    monkeypatch.setattr(overlay.Overlay, "_appear", appear)
    monkeypatch.setattr(overlay.Overlay, "hide", lambda self: (setattr(self, "visible", False), did.append("down")))
    monkeypatch.setattr(driving, "SHOW_AFTER", 0.0)
    return did


def labels(row):
    return [w.cget("text") for w in row.winfo_children() if w.winfo_class() == "Label"]


def test_the_bar_says_that_toby_is_driving_and_can_stop_it(ov, quiet_bar):  # noqa: F811
    ov.visible = False
    with driving.hands("typing into Notepad") as drive:
        ov._show_driving()
        assert labels(ov.drive_row) == ["●  Toby is driving", "typing into Notepad"] and quiet_bar == ["up"]
        stop = next(w for w in ov.drive_row.winfo_children() if isinstance(w, overlay.Chip))
        assert stop.bind("<Button-1>")
        driving.stop()
        assert drive.stopped.is_set()
    ov._show_driving()
    assert not ov.drive_row.winfo_children() and quiet_bar == ["up", "down"]


def test_a_quick_job_does_not_flicker(ov, quiet_bar, monkeypatch):  # noqa: F811
    monkeypatch.setattr(driving, "SHOW_AFTER", 60)
    with driving.hands("typing"):
        ov._show_driving()
    assert not quiet_bar


def test_a_bar_that_was_open_stays_open(ov, quiet_bar):  # noqa: F811
    with driving.hands("typing"):
        ov._show_driving()
    ov._show_driving()
    assert not quiet_bar


def test_the_hud_shows_it_too_and_its_stop_works(hud_ov, quiet_bar):  # noqa: F811
    hud_ov.visible = False
    with driving.hands("typing into Notepad") as drive:
        assert hud_ov.hud.strip()[0] == "Toby is driving: typing into Notepad (Esc stops it)"
        hud_ov._show_driving()
        assert quiet_bar == ["up"]  # the app covers a full-screen HUD, so its STOP can't be clicked
        hud_ov.hud._strip_click("STOP")
        assert drive.stopped.is_set()
    assert hud_ov.hud.strip() is None


# ---- check before and after (E3) ---------------------------------------------------

@pytest.mark.parametrize("box, says", [
    (uia.Field("Password", None, True, False), "password box"),
    (uia.Field("Inbox", "https://mail.example.com", False, True), "isn't in a box"),
])
def test_types_nothing_in_a_password_box_or_outside_a_box(toby, desk, monkeypatch, box, says):  # noqa: F811
    monkeypatch.setattr(uia, "cursor", lambda: box)
    out = toby.run_tool("type_into", {"window": "notepad", "text": "hi"})
    assert out.startswith("error:") and says in out and not desk.got[NOTES]


def test_a_terminal_has_no_box_to_look_at(toby, desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(uia, "cursor", lambda: pytest.fail("looked"))
    assert toby.run_tool("type_into", {"window": "work", "text": "dir"}).startswith("Typed")


class Screen:
    """What the box with the cursor in it shows. `app` changes the text on its way in."""

    def __init__(self, desk, monkeypatch, name="", app=lambda text: text):  # noqa: F811
        self.desk, self.name, self.app, self.old, self.sent = desk, name, app, "", True
        monkeypatch.setattr(uia, "cursor", lambda: uia.Field(self.name, self.text(), False, False))

    def text(self):
        typed, enter, _ = "".join(self.desk.got.values()).partition("<enter>")
        return self.old + ("" if enter and self.sent else self.app(typed))


def test_checks_that_the_text_arrived(toby, desk, monkeypatch):  # noqa: F811
    screen = Screen(desk, monkeypatch, app=lambda t: t.replace("'", "\u2019"))
    screen.old = "I'll be late. "  # the same words were there already
    win = tools.find_window("notepad")
    assert tools.type_text(win, "I'll be late") is True
    monkeypatch.setattr(uia, "cursor", lambda: uia.Field("", None, False, False))
    assert tools.type_text(win, "more") is None


def test_does_not_send_what_it_cannot_see(toby, desk, monkeypatch):  # noqa: F811
    Screen(desk, monkeypatch, app=lambda t: "")
    out = toby.run_tool("type_into", {"window": "mom", "text": "on my way", "press_enter": True})
    assert "can't see it in the box, so I didn't send it" in out and desk.got[CHAT] == "on my way"
    # without Enter nothing is at stake, and some editors never show their text
    assert toby.run_tool("type_into", {"window": "notepad", "text": "hi"}) == "Typed into Notepad."


def test_stops_when_the_app_changed_the_words(toby, desk, monkeypatch):  # noqa: F811
    Screen(desk, monkeypatch, app=lambda t: t.replace("duck", "luck"))
    out = toby.run_tool("type_into", {"window": "notepad", "text": "good duck", "press_enter": True})
    assert "doesn't look right" in out and desk.got[NOTES] == "good duck"  # in a messenger it asks: test_watch_typing.py


def test_checks_that_a_message_left_the_box(toby, desk, monkeypatch):  # noqa: F811
    screen = Screen(desk, monkeypatch, name="Type a message to Mom")
    send = {"window": "mom", "text": "on my way", "press_enter": True}
    assert toby.run_tool("type_into", send) == "Sent in WhatsApp."
    desk.got[CHAT], screen.sent = "", False
    out = toby.run_tool("type_into", send)
    assert "still in the box" in out and "don't send it again" in out


def test_enter_in_a_document_is_not_sending(toby, desk, monkeypatch):  # noqa: F811
    Screen(desk, monkeypatch, name="Text editor").sent = False
    assert toby.run_tool("type_into", {"window": "notepad", "text": "hi", "press_enter": True}) == "Sent in Notepad."


def test_a_shortcut_alone_needs_no_box_but_can_be_stopped(toby, desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(uia, "cursor", lambda: uia.Field("", "a page", False, True))
    win = tools.find_window("whatsapp")
    tools.type_text(win, "", ("ctrl", "k"))
    assert desk.got[CHAT] == "<ctrl+k>"
    with driving.hands("a search"):
        driving.stop()
        with pytest.raises(tools.ToolError, match="you stopped me"):
            tools.type_text(win, "", ("ctrl", "k"))
    assert desk.got[CHAT] == "<ctrl+k>"


def test_a_failed_check_shows_why(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ov, "confirm", lambda question: True)
    monkeypatch.setitem(tools.TOOLS["type_into"], "prepare", None)
    monkeypatch.setitem(tools.TOOLS["type_into"], "describe", lambda a: "typing hi")
    reason = "I typed it, but it doesn't look right in the box, so I stopped there. " * 3

    def fails(window, text):
        raise tools.ToolError(reason)

    monkeypatch.setitem(tools.TOOLS["type_into"], "fn", fails)
    ov.assistant.run_tool("type_into", {"window": "notepad", "text": "hi"})
    pump(ov)
    assert "✖" in texts(ov) and reason in texts(ov)
    row = next(iter(ov.actions.values()))["text"]
    assert row.winfo_reqwidth() <= ov.width  # wrapped, not cut off


# ---- buttons and menus (E2) --------------------------------------------------------

class Buttons:
    """What can be pressed on the pretend desktop. Pressing a menu shows the items in `opens`."""

    def __init__(self, monkeypatch, *names, **opens):
        self.names, self.opens, self.pressed = list(names), opens, []
        self.on_press = lambda: None
        monkeypatch.setattr(uia, "controls", lambda hwnds, name="": [
            uia.Control(n, "Button", (0, i * 20, 50, i * 20 + 10), n) for i, n in enumerate(self.names) if name in uia.same_name(n)])
        monkeypatch.setattr(uia, "press", self.press)
        monkeypatch.setattr(uia, "kind_of_press", lambda control: "pressed")

    def press(self, control):
        self.on_press()
        self.pressed.append(control.name)
        self.names += self.opens.get(control.name, [])
        return "pressed"


def test_clicks_a_button_by_name_in_the_app_you_are_in(toby, desk, monkeypatch, events):  # noqa: F811
    b = Buttons(monkeypatch, "Export...", "Close")
    assert toby.run_tool("click_button", {"button": "export"}) == "Clicked “Export...” in Notepad. I can't see what that did."
    assert b.pressed == ["Export..."] and desk.front == NOTES
    assert [e[1] for e in events.log if e[0] == "confirm"] == [
        "Toby wants to: clicking “Export...” in “ideas.txt - Notepad”. Allow?"]


def test_follows_a_menu_that_opens(toby, desk, monkeypatch):  # noqa: F811
    b = Buttons(monkeypatch, "File", "Edit", File=["Save", "Save As…"])
    assert toby.run_tool("click_button", {"button": "file > save as", "window": "notepad"}) == \
        "Clicked “File › Save As…” in Notepad. I can't see what that did."
    assert b.pressed == ["File", "Save As…"]


@pytest.mark.parametrize("button, risk", [("Export", "write"), ("File > Save as", "write"), ("Delete", "sensitive"),
                                          ("File > Don't Save", "sensitive"), ("Send now", "sensitive"), ("×", "sensitive"),
                                          ("удалить", "sensitive"), ("Resend later", "sensitive"), ("Löschen", "sensitive"),
                                          ("Enviar", "sensitive"), ("Don’t save", "sensitive"), ("Bold (Ctrl+B)", "write"),
                                          ("Tweet", "sensitive"), ("Move to Trash", "sensitive"), ("Pay ₹500", "sensitive"),
                                          ("Comment", "sensitive"), ("Comments", "write"), ("Bookmarks", "write")])
def test_some_buttons_always_ask(button, risk):
    assert tools.risk_of("click_button", {"button": button}) == risk


@pytest.mark.parametrize("name, inner, kind, risk", [
    ("Löschen", "DeleteButton", "Button", "sensitive"), ("Weiter", "btnDeleteAll", "Button", "sensitive"),
    ("Next", "SendButton", "Button", "sensitive"),  # the inner name says more than the shown one
    ("Speichern", "btnSave", "Button", "write"), ("Exportieren", "ExportToPdf", "MenuItem", "write"),
    ("Löschen", "LeftButton", "Button", "sensitive"), ("Löschen", "MenuItem12", "MenuItem", "sensitive"),
    ("Löschen", "1024", "Button", "sensitive"), ("Löschen", "PrimaryButton", "Button", "sensitive"),
    ("Archiv", "", "TabItem", "write"), ("Delete", "", "TabItem", "sensitive")])
def test_a_button_in_another_language(name, inner, kind, risk):
    assert buttons.risk(name, inner, kind) == risk
    assert tools.risk_of("click_button", {"path": [name], "about": (inner, kind)}) == risk


def test_the_ai_can_not_say_that_a_button_is_harmless():
    for about in (["Save", "TabItem"], ["a", "b", "c"], "Save", 3):
        assert tools.risk_of("click_button", {"button": "Löschen", "about": about}) == "sensitive"


def test_a_button_he_does_not_understand_asks(toby, desk, monkeypatch, events):  # noqa: F811
    toby.cfg["write_actions"], events.allow = "auto", False
    b = Buttons(monkeypatch, "Löschen", "Bold")
    toby.run_tool("click_button", {"button": "Bold"})
    assert "declined" in toby.run_tool("click_button", {"button": "löschen"}) and b.pressed == ["Bold"]
    assert [e[1] for e in events.log if e[0] == "confirm"] == [
        "Toby wants to: clicking “Löschen” in “ideas.txt - Notepad” (I can't tell for sure what that button does). I can't undo this. Allow?"]


def test_a_menu_item_that_turns_out_risky_is_not_pressed(toby, desk, monkeypatch, events):  # noqa: F811
    """Only the names in a menu path are known when he decides whether to ask."""
    toby.cfg["write_actions"] = "auto"
    b = Buttons(monkeypatch, "File", File=["Next"])
    plain = uia.controls
    monkeypatch.setattr(uia, "controls", lambda hwnds, name="": [
        c._replace(inner="DeleteAll") if c.name == "Next" else c for c in plain(hwnds, name)])
    assert "“Next” may do something that can't be taken back, so I pressed only “File”" in \
        toby.run_tool("click_button", {"button": "File > Next"})
    assert b.pressed == ["File"] and not [e for e in events.log if e[0] == "confirm"]


def test_says_what_is_there_instead(toby, desk, monkeypatch, events):  # noqa: F811
    b = Buttons(monkeypatch, "Print", "Share", "Save", "Save copy", "Save all")
    assert "Some that are there: Print, Share" in toby.run_tool("click_button", {"button": "export"})
    assert "3 buttons like “sav”" in toby.run_tool("click_button", {"button": "sav"})
    assert not b.pressed and not events.log


def test_a_menu_without_that_item_stops_there(toby, desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tools.time, "monotonic", iter(range(1000)).__next__)
    b = Buttons(monkeypatch, "File", File=["Save As…"])
    out = toby.run_tool("click_button", {"button": "File > Save"})
    assert "there is “Save As…”, not “Save”, so I pressed only “File”" in out and b.pressed == ["File"]
    b.names = ["File"]
    b.opens = {}
    assert "no button called “Print”" in toby.run_tool("click_button", {"button": "File > Print"})


def test_stop_and_a_switched_window_end_it_between_two_presses(toby, desk, monkeypatch):  # noqa: F811
    b = Buttons(monkeypatch, "File", File=["Print"])
    b.on_press = driving.stop
    assert "you stopped me; I pressed only “File”" in toby.run_tool("click_button", {"button": "File > Print"})
    b.names, b.on_press = ["File"], lambda: setattr(desk, "front", CHAT)
    assert "isn't the window in front, so I pressed only “File”" in toby.run_tool("click_button", {"button": "File > Print"})
    assert b.pressed == ["File", "File"]


def test_never_presses_twice_when_the_app_does_not_answer(toby, desk, monkeypatch):  # noqa: F811
    b = Buttons(monkeypatch, "Export")

    def stuck():
        b.pressed.append("asked")
        raise RuntimeError("COM timed out")

    b.on_press = stuck
    assert "may or may not have worked" in toby.run_tool("click_button", {"button": "export"}) and b.pressed == ["asked"]


def test_the_step_says_how_it_was_pressed(toby, desk, monkeypatch, events):  # noqa: F811
    b = Buttons(monkeypatch, "Export", "Bold", "Site")
    toby.run_tool("click_button", {"button": "export"})
    assert events.log[-1] == ("end", True, "with the app's own button")
    monkeypatch.setattr(uia, "press", lambda control: "")  # the app has no way to press it
    monkeypatch.setattr(uia, "focus", lambda control: control.name != "Export")
    assert "doesn't let me press “Export”" in toby.run_tool("click_button", {"button": "export"})
    assert not desk.got[NOTES]
    toby.run_tool("click_button", {"button": "bold"})
    assert events.log[-1] == ("end", True, "with the keyboard") and desk.got[NOTES] == "<space>" and b.pressed == ["Export"]
    toby.run_tool("type_into", {"window": "notepad", "text": "hi"})
    assert events.log[-1] == ("end", True, "")  # not left over for the next step


def test_no_key_goes_to_another_window(toby, desk, monkeypatch):  # noqa: F811
    Buttons(monkeypatch, "Bold")
    monkeypatch.setattr(uia, "press", lambda control: "")
    monkeypatch.setattr(uia, "focus", lambda control: setattr(desk, "front", CHAT) or True)
    assert "I didn't press “Bold”" in toby.run_tool("click_button", {"button": "bold"})
    assert not any(desk.got.values())


# ---- your turn (E4) ----------------------------------------------------------------

@pytest.fixture
def you(monkeypatch):
    """you.did(): you just touched the mouse. After `busy` more looks you've been still long enough."""
    class You:
        busy = 0

        def did(self, busy=3):
            self.busy = busy

        def idle(self):
            self.busy = max(0, self.busy - 1)
            return -driving.OWN - 1 if self.busy else 999.0  # "in the future": certainly after Toby's own keys

    y = You()
    monkeypatch.setattr(winapi, "idle_seconds", y.idle)
    return y


def test_waits_while_you_use_the_mouse(toby, desk, you):  # noqa: F811
    seen = []
    desk.on_type = lambda: (seen.append(driving.now().holds), you.did() if len(seen) == 1 else None)
    assert toby.run_tool("type_into", {"window": "notepad", "text": "aaa"}) == "Typed into Notepad."
    assert seen == [0, 1, 1] and desk.got[NOTES] == "aaa"


def test_stops_typing_when_you_moved_to_another_box(toby, desk, you, monkeypatch):  # noqa: F811
    at = {"name": "Message"}
    monkeypatch.setattr(uia, "cursor", lambda: uia.Field(at["name"], None, False, False))

    def click_elsewhere():
        at["name"] = "Search"
        you.did()

    desk.on_type = click_elsewhere
    assert "another box, so I stopped typing" in toby.run_tool("type_into", {"window": "notepad", "text": "a" * 20})
    assert desk.got[NOTES] == "a"


def test_does_not_wait_for_ever(you, monkeypatch):
    monkeypatch.setattr(driving, "PATIENCE", 0)
    with driving.hands("typing") as drive:
        you.did(10_000)
        with pytest.raises(tools.ToolError, match="using the PC, so I gave up typing: I typed nothing"):
            driving.check("typed nothing")
        assert not drive.yours
        driving.stop()
        with pytest.raises(tools.ToolError, match="you stopped me"):
            driving.check("typed nothing")


def test_its_own_keys_are_not_yours(monkeypatch):
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 0.0)
    with driving.hands("typing") as drive:
        monkeypatch.setattr(winapi, "last_sent", time.time())
        driving.check("typed nothing")
        assert not drive.holds


class Handed:
    """A job on its own thread that hands over to you once."""

    def __init__(self):
        self.said, self.task = [], tasks.Task(7, "sign me up")
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()
        end = time.time() + 5
        while not (driving.now() and driving.now().handed):
            assert time.time() < end
            time.sleep(0.01)

    def run(self):
        tasks._local.task = self.task
        try:
            with driving.hands("signing up"), driving.hands("a step in it"):
                driving.your_turn("it asks for your password", "typed nothing")
                self.said.append("went on")
        except tools.ToolError as exc:
            self.said.append(str(exc))


def test_your_turn_waits_for_go_on(monkeypatch):
    told = []
    monkeypatch.setattr(driving.buddy, "notify", lambda text, kind, **how: told.append(text))
    job = Handed()
    assert told == ["Your turn: it asks for your password. Do that part yourself, and say \"go on\" when you're done."]
    assert job.task.status == "paused" and driving.now().yours == "it asks for your password"
    assert job.task.waiting_since  # your time, not Toby's (limits.py)
    with driving.hands("another job") as other:  # the keyboard is free meanwhile
        assert driving.now() is other
    assert not driving.stop(by_key=True)  # your Esc and hotkey are your own now
    assert not driving.go_on("what's the time")
    assert driving.go_on("Okay, go on.")
    job.thread.join(5)
    assert job.said == ["went on"] and job.task.status == "running" and not driving.go_on("go on")
    assert not job.task.waiting_since and job.task.waited > 0


def test_stop_and_cancel_end_your_turn():
    job = Handed()
    driving.stop()
    job.thread.join(5)
    assert job.said == ["you stopped me; I typed nothing"]
    job = Handed()
    job.task.cancelled.set()  # as Runner.cancel does
    job.task.resume.set()
    job.thread.join(5)
    assert job.said == ["cancelled; I typed nothing"] and driving.now() is None


def test_without_a_task_it_just_says_so():
    with driving.hands("undoing"), pytest.raises(tools.ToolError, match="it asks for a code, so I changed nothing"):
        driving.your_turn("it asks for a code", "changed nothing")


@pytest.mark.parametrize("said, yes", [("go on", True), ("I'm done", True), ("continue please", True), ("Your turn, Toby", True),
                                       ("go on youtube", False), ("continue the report", False), ("are you done", False)])
def test_what_counts_as_go_on(said, yes):
    assert bool(driving.GO_ON.fullmatch(said.lower())) is yes


def test_go_on_in_the_bar(ov):  # noqa: F811
    job = Handed()
    submit(ov, "go on")
    job.thread.join(5)
    assert job.said == ["went on"] and not ov.runner.tasks
    assert ov.spoken == ["Okay. I'll look at the screen again and go on."]


@pytest.fixture
def login(monkeypatch):
    """The window asks for a password until you did your part. Records each handoff."""
    page, turns = {"why": "it asks for your password"}, []

    def your_turn(why, done):
        turns.append((why, done))
        page["why"] = page.get("after", "")

    monkeypatch.setattr(uia, "needs_you", lambda hwnd: page["why"])
    monkeypatch.setattr(driving, "your_turn", your_turn)
    return page, turns


def test_hands_over_at_a_login_and_then_goes_on(toby, desk, login, monkeypatch):  # noqa: F811
    page, turns = login
    assert toby.run_tool("type_into", {"window": "notepad", "text": "hi"}) == "Typed into Notepad."
    assert turns == [("Notepad: it asks for your password", "typed nothing")] and desk.got[NOTES] == "hi"
    page["why"], page["after"] = "it asks for your password", "it asks for a code that only you have"
    b = Buttons(monkeypatch, "Next")
    toby.run_tool("click_button", {"button": "next"})  # still there after the second time: it's your call
    assert [why for why, _ in turns[1:]] == ["Notepad: it asks for your password", "Notepad: it asks for a code that only you have"]
    assert b.pressed == ["Next"]


def test_another_page_after_your_turn_is_looked_at_again(toby, desk, login, monkeypatch):  # noqa: F811
    monkeypatch.setattr(driving, "your_turn", lambda why, done: desk.titles.update({NOTES: "Inbox - Mail"}))
    assert "isn't open there any more, so I typed nothing" in toby.run_tool("type_into", {"window": "notepad", "text": "hi"})
    assert not desk.got[NOTES]


def test_the_bar_and_hud_say_that_you_are_driving(hud_ov, quiet_bar):  # noqa: F811
    job = Handed()
    hud_ov._show_driving()
    assert labels(hud_ov.drive_row) == ["●  You're driving", "it asks for your password"]
    assert sum(isinstance(w, overlay.Chip) for w in hud_ov.drive_row.winfo_children()) == 2  # GO ON and STOP
    text, buttons = hud_ov.hud.strip()
    assert text == "You're driving: it asks for your password" and [b for b, _ in buttons] == ["GO ON", "STOP"]
    hud_ov.hud._strip_click("GO ON")
    job.thread.join(5)
    assert job.said == ["went on"]


def test_the_sign_changes_while_you_use_the_mouse(ov, quiet_bar):  # noqa: F811
    with driving.hands("typing into Notepad") as drive:
        ov._show_driving()
        drive.yours = "go on working"
        ov._show_driving()
        assert labels(ov.drive_row) == ["●  Toby waits", "go on working"]
        drive.yours = ""
        ov._show_driving()
        assert labels(ov.drive_row) == ["●  Toby is driving", "typing into Notepad"]


# ---- undo (E10) --------------------------------------------------------------------

@pytest.fixture
def plain_box(desk, monkeypatch):  # noqa: F811
    """A box whose text can be put back. Returns what put_text() was asked to do; .problem makes it fail."""
    class Asked(list):
        problem = ""

    asked = Asked()
    monkeypatch.setattr(uia, "cursor", lambda: uia.Field("Notes", "old " + desk.got[NOTES], False, False, (42, 7)))
    monkeypatch.setattr(uia, "put_text", lambda *args: asked.append(args) or asked.problem)
    return asked


def test_typed_text_can_be_undone(toby, desk, plain_box):  # noqa: F811
    toby.run_tool("type_into", {"window": "notepad", "text": "hello"})
    said, ok = buddy.undo()
    assert ok and said.startswith("Undone: typing “hello”") and plain_box == [(NOTES, (42, 7), "old hello", "old ")]
    toby.run_tool("type_into", {"window": "notepad", "text": "more"})
    plain_box.problem = "the text there has changed since, so I left it alone"
    said, ok = buddy.undo()
    assert not ok and "changed since" in said


def test_sent_text_and_unknown_boxes_cannot_be_undone(toby, desk, plain_box, monkeypatch):  # noqa: F811
    toby.run_tool("type_into", {"window": "notepad", "text": "hello", "press_enter": True})
    assert "can't undo the last change" in buddy.undo()[0]
    monkeypatch.setattr(uia, "cursor", lambda: None)
    toby.run_tool("type_into", {"window": "notepad", "text": "hello"})
    assert "can't undo the last change" in buddy.undo()[0] and not plain_box


def test_a_tick_box_can_be_undone_but_a_button_or_menu_item_not(toby, desk, monkeypatch):  # noqa: F811
    Buttons(monkeypatch, "Bold", "Export", "File", File=["Dark mode"])
    looks, backs = {"n": 0}, []

    def state(control, did, hwnds):
        looks["n"] += 1
        return (control, looks["n"] % 2) if control.name in ("Bold", "Dark mode") else None

    monkeypatch.setattr(uia, "state", state)
    monkeypatch.setattr(uia, "press_back", lambda hwnds, *how: backs.append(how) or "")
    toby.run_tool("click_button", {"button": "bold"})
    assert buddy.undo() == ("Undone: clicking “Bold” in “ideas.txt - Notepad”.", True)
    (did, before, after), = backs
    assert did == "pressed" and before[1] != after[1]
    for button in ("export", "File > Dark mode"):
        toby.run_tool("click_button", {"button": button})
        assert "can't undo the last change" in buddy.undo()[0]
    assert len(backs) == 1


def test_the_step_offers_undo_or_says_it_cannot(ov, desk, plain_box, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ov, "confirm", lambda question: True)
    run = ov.assistant.run_tool
    run("type_into", {"window": "notepad", "text": "hello"})
    pump(ov)
    row = ov.actions[1]["text"].master
    link = next(w for w in row.winfo_children() if w.cget("text") == "UNDO")
    assert link.bind("<Button-1>")
    undone = []
    monkeypatch.setattr(ov, "_undo", undone.append)
    ov._undo_step(link, "the id")
    assert undone == ["the id"] and "UNDO" not in texts(ov)
    run("type_into", {"window": "notepad", "text": "hello", "press_enter": True})
    pump(ov)
    assert "can't undo" in texts(ov)
    run("set_timer", {"minutes": 5, "label": "tea"})  # nothing to do with another app
    pump(ov)
    buddy.undo()  # the timer
    assert texts(ov).count("undo") == 1 and "UNDO" not in texts(ov)


def test_a_change_during_your_turn_comes_before_the_next_press():
    job = Handed()
    job.task.inbox.append("use my work account instead")
    driving.go_on()
    job.thread.join(5)
    assert job.said == ["the user changed the task meanwhile, so I typed nothing"]
    assert job.task.take() == "use my work account instead"


def test_your_turn_lets_the_next_task_start(monkeypatch):
    monkeypatch.setattr(tasks, "MAX_PARALLEL", 1)
    ran = threading.Event()

    def work(text):
        if text == "next":
            ran.set()
            return "done", True
        with driving.hands("signing up"):
            driving.your_turn("it asks for your password", "typed nothing")
        return "signed up", True

    runner = tasks.Runner(work, lambda task: None)
    first = runner.submit("sign me up")
    runner.submit("next")
    assert ran.wait(5) and first.status == "paused"
    assert runner.resume(first.id)  # "resume it" works as well as "go on"
    end = time.time() + 5
    while first.active:
        assert time.time() < end
        time.sleep(0.01)
    assert first.reply == "signed up"


# ---- you work, Toby works (MN5.4) --------------------------------------------------

def test_you_get_your_window_back(toby, desk, events):  # noqa: F811
    desk.front = NOTES
    assert toby.run_tool("type_into", {"window": "whatsapp", "text": "on my way", "press_enter": True}).startswith("Sent")
    assert desk.got[CHAT] == "on my way<enter>" and desk.front == NOTES
    desk.on_type = lambda: desk.got[CHAT].endswith("bye") and setattr(desk, "front", 99)  # you went to Toby's own window
    toby.run_tool("type_into", {"window": "whatsapp", "text": "bye"})
    assert desk.front == 99


def test_you_get_it_back_after_a_button_too(toby, desk, monkeypatch):  # noqa: F811
    b = Buttons(monkeypatch, "Export", "File")
    seen = []
    b.on_press = lambda: seen.append(desk.front)
    desk.front = CHAT
    toby.run_tool("click_button", {"button": "export", "window": "notepad"})
    assert seen == [NOTES] and desk.front == CHAT
    monkeypatch.setattr(uia, "press", lambda control: "opened")
    toby.run_tool("click_button", {"button": "file", "window": "notepad"})
    assert desk.front == NOTES  # the menu it opened would close


def test_an_app_that_was_just_opened_gets_a_moment_to_appear(toby, desk, monkeypatch):  # noqa: F811
    del desk.titles[NOTES]
    looks, windows = [], winapi.windows
    monkeypatch.setattr(winapi, "windows", lambda: (looks.append(1), len(looks) == 15 and desk.titles.update({NOTES: "Notepad"}), windows())[-1])
    assert "no open window" in toby.run_tool("type_into", {"window": "notepad", "text": "hi"}) and len(looks) < 5  # nothing was opened
    monkeypatch.setattr(tools, "_launched", tools.time.monotonic())
    assert toby.run_tool("type_into", {"window": "notepad", "text": "hi"}).startswith("Typed")
    assert desk.got[NOTES] == "hi"
    monkeypatch.setattr(tools, "_launched", tools.time.monotonic())
    monkeypatch.setattr(tools, "APPEARS", 1)
    before = tools.time.monotonic()
    assert "no open window" in toby.run_tool("type_into", {"window": "paint", "text": "hi"})
    assert tools.time.monotonic() - before < tools.APPEARS + 2  # and then it's really not there


def test_a_dialog_of_your_window_stays_open(desk, monkeypatch):  # noqa: F811
    desk.titles[7], desk.exes[7], desk.front = "Save as", "notepad.exe", NOTES
    monkeypatch.setattr(winapi, "family", lambda hwnd: [7, hwnd])
    driving.new_step()
    with driving.hands("typing"):
        desk.front = 7
        driving.go_back(tools.find_window("save as"))
    assert desk.front == 7


def test_it_waits_for_a_pause_before_it_takes_the_front(toby, desk, monkeypatch):  # noqa: F811
    looks, front = [0.1] * 4, []

    def idle():
        front.append(desk.front)
        return looks.pop() if looks else 999.0

    monkeypatch.setattr(winapi, "idle_seconds", idle)
    monkeypatch.setattr(driving, "watch_typing", True)
    monkeypatch.setattr(winapi, "last_sent", 0.0)
    desk.front = NOTES
    pasted = []
    monkeypatch.setattr(winapi, "set_clipboard", lambda text: pasted.append(text) or desk.set_clipboard(text))
    toby.run_tool("type_into", {"window": "whatsapp", "text": "see you at the station at six"})
    assert front[:5] == [NOTES] * 5 and desk.front == NOTES
    assert pasted and desk.got[CHAT] == "see you at the station at six"  # at once: you have something else to do


def test_it_comes_back_and_finishes_after_you_clicked_elsewhere(toby, desk, you):  # noqa: F811
    def click_elsewhere():
        if desk.got[CHAT] == "on":
            desk.front = NOTES
            you.did()

    desk.on_type = click_elsewhere
    assert toby.run_tool("type_into", {"window": "whatsapp", "text": "on my way", "press_enter": True}) == "Sent in WhatsApp."
    assert desk.got[CHAT] == "on my way<enter>" and not desk.got[NOTES]


def test_the_countdown_goes_on_while_you_work(monkeypatch):
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 0.0)
    monkeypatch.setattr(driving, "LAST_CHANCE", 0.2)
    driving.last_chance("sending to Sam", "hi")
