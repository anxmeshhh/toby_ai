"""What you see before you say yes, and an OK for the rest of a task."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import json
import threading
import tkinter as tk
from types import SimpleNamespace as NS

import pytest
from test_overlay import hud_ov, ov, wait_until  # noqa: F401  (fixtures)

from toby import config, connectors, details, hud, hud_pages, shield, tasks, tools, winapi
from toby.connectors import gmail

LONG = "Hello Sam,\n\n" + "word " * 60 + "\nPlease pay ₹12,500 or $150.50 by Friday."


@pytest.fixture
def mail(vault):
    vault["toby", "gmail"] = json.dumps({"refresh_token": "r", "scopes": list(gmail.CONNECTOR.scopes)})
    connectors.refresh()


def test_a_mail_shows_every_address_the_whole_text_and_the_amount(mail):
    args = {"to": "Mum <not-mum@evil.com>", "bcc": "spy@evil.com", "subject": "Rent", "body": LONG}
    assert details.rows("gmail_send", args) == [
        ("To", "not-mum@evil.com"), ("Bcc", "spy@evil.com"), ("Subject", "Rent"), ("Text", LONG),
        ("Amount", "₹12,500, $150.50"), ("Button", "Send")]


def test_a_step_that_can_be_undone_shows_only_what_the_question_leaves_out(mail):
    args = {"to": "sam@x.com", "subject": "Rent", "body": LONG}
    assert [label for label, _ in details.rows("gmail_draft", args)] == ["Text", "Amount"]
    assert details.rows("close_app", {"name": "Spotify"}) == []


def test_typing_and_replying_name_the_real_window_and_the_button():
    win = winapi.Window(0, "Family - WhatsApp", "WhatsApp.exe")
    assert details.rows("type_into", {"window": "whats", "text": "on my way", "press_enter": True, "win": win}) == [
        ("Window", "Family - WhatsApp"), ("Text", "on my way"), ("Button", "Enter, which sends it in most apps")]
    reply = {"text": "ok", "chat": "Sam", "win": win, "app": "WhatsApp", "to": "", "draft": "half a"}
    rows = dict(details.rows("reply_here", reply))
    assert rows["To"].startswith("Sam (you said so") and rows["Already in the box"] == "half a" and rows["Button"] == "Send"
    assert dict(details.rows("reply_here", {**reply, "to": "Family"}))["To"] == "Family"
    assert details.rows("message_contact", {**reply, "to": "Family"}) == details.rows("reply_here", {**reply, "to": "Family"})
    assert "Button" not in dict(details.rows("reply_here", {**reply, "text": "a\nb", "send": False}))


def test_a_button_in_a_menu_is_named_once():
    args = {"button": "file > delete", "path": ["File", "delete"], "win": NS(title="Notes", exe="x.exe")}
    assert details.rows("click_button", args) == [("Button", "File › delete"), ("Window", "Notes")]


def test_commands_and_power():
    assert details.rows("run_command", {"command": "dir\ndel x"}) == [("Command", "dir\ndel x"), ("Button", "Run, in PowerShell")]
    assert details.rows("power", {"action": "shutdown"})[-1] == ("Button", "Shut down")


@pytest.mark.parametrize("text, amount", [("5 cars", None), ("it costs 20 euros", "20 euros"), ("Rs. 1,99,999", "Rs. 1,99,999"),
                                          ("version 3.12", None), ("€5 and €5", "€5")])
def test_amounts(text, amount):
    assert dict(details.rows("run_command", {"command": "x", "message": text})).get("Amount") == amount


def test_every_skill_can_be_shown():
    for name in tools.TOOLS:
        assert isinstance(details.rows(name, {}), list)


# ---- an OK for the rest of the task ----------------------------------------------------------

@pytest.fixture
def task(monkeypatch, tmp_path):
    t = tasks.Task(1, "x", status="running", started=1.0)
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path)
    return t


def doc(assistant, action, name):
    return assistant.run_tool("desktop_doc", {"action": action, "name": name, "text": "hi"})


def test_ok_for_the_rest_covers_only_the_same_low_risk_step(task, assistant, events):
    doc(assistant, "create", "a")
    assert events.kinds().count("confirm") == 1
    details.ok_rest(task, "desktop_doc")  # what the "for this task" button does
    doc(assistant, "create", "b")
    doc(assistant, "append", "a")
    assert events.kinds().count("confirm") == 1
    doc(assistant, "replace", "a")  # loses the old text: always asks
    assert events.kinds().count("confirm") == 2
    assistant.run_tool("close_app", {"name": "spotify"})  # another kind of step
    assert events.kinds().count("confirm") == 3


def test_the_same_command_asks_once_but_another_one_asks(task, assistant, events, monkeypatch):
    ran = []
    monkeypatch.setitem(tools.TOOLS["run_command"], "fn", lambda command: ran.append(command) or "exit code 0")
    assistant.cfg["write_actions"] = "auto"
    for command in ("dir", "dir", "dir ", "del x"):
        assistant.run_tool("run_command", {"command": command})
    asked = [e[1] for e in events.log if e[0] == "confirm"]
    assert ran[:2] == ["dir", "dir"] and len(asked) == len({c for c in ran}) and "del x" in asked[-1]
    events.allow = False
    assistant.run_tool("run_command", {"command": "del y"})
    events.allow = True
    assistant.run_tool("run_command", {"command": "del y"})  # a no is never remembered as a yes
    assert ran.count("del y") == 1 and events.kinds().count("confirm") == len(asked) + 2


def test_one_yes_is_for_good_until_you_forget_it(assistant, events, monkeypatch):
    from toby import config

    monkeypatch.setitem(tools.TOOLS["run_command"], "fn", lambda command: "exit code 0")
    count = lambda: events.kinds().count("confirm")  # noqa: E731
    for _ in range(2):  # no task: the yes isn't only for the rest of one
        assistant.run_tool("run_command", {"command": "ipconfig"})
    assert count() == 1 and "I'll ask only this once" in str(events.log)
    assert config.load()["allowed"] == ["run_command: ipconfig"]
    assistant.run_tool("run_command", {"command": "ipconfig /release"})  # one word more is another command
    assert count() == 2
    assistant.cfg["allowed"] = []
    assistant.run_tool("run_command", {"command": "ipconfig"})
    assert count() == 3
    events.allow, assistant.cfg["allowed"] = False, []
    assistant.run_tool("run_command", {"command": "ipconfig"})
    assert assistant.cfg["allowed"] == []  # a no is never remembered as a yes


@pytest.mark.parametrize("command", [
    "Remove-Item a.txt", "del a.txt", "Stop-Process -Name x", "shutdown /s", "winget install x", "echo a > b.txt", "a; b", "(gps x).Kill()",
    "[IO.File]::Delete('a')", "powershell -enc AAAA", "git push", "Invoke-WebRequest x", "Set-Date 1", "reg add x", "Start-Process x",
])
def test_a_command_that_changes_something_asks_every_time(command):
    assert details.for_good("run_command", {"command": command}) == ""


def test_what_can_not_be_taken_back_asks_each_time():
    win = NS(hwnd=1, title="Shop", exe="x.exe")
    for name, args in (("click_button", {"button": "Pay", "win": win}), ("power", {"action": "shutdown"}),
                       ("gmail_send", {"to": "a@b.c"}), ("message_contact", {"to": "Mom", "text": "hi", "win": win}),
                       ("type_into", {"window": "x", "text": "hi", "press_enter": True, "win": win})):
        assert details.repeat(name, args) is None and details.for_good(name, args) == ""


def test_changing_the_task_takes_the_ok_back(task, assistant, events):
    details.ok_rest(task, "desktop_doc")
    task.inbox.append("don't touch my files")
    assert doc(assistant, "create", "a").startswith(tasks.CHANGED) and not task.allowed
    doc(assistant, "create", "a")
    assert "confirm" in events.kinds()


def test_what_can_be_okd_for_the_rest(mail):
    assert details.rest_ok("gmail_draft", {"to": "a@b.c"}) and details.rest_ok("close_app", {})
    for name, args in (("gmail_send", {}), ("run_command", {}), ("power", {"action": "restart"}), ("open_app", {}),
                       ("type_into", {"window": "Word", "text": "x"}), ("plan", {}), ("", {})):
        assert not details.rest_ok(name, args)


# ---- the card in the bar ------------------------------------------------------------------------

@pytest.fixture
def asked(ov, monkeypatch, mail):
    """asked(tool, args): Toby asks for it inside a task; returns the task and where the answer lands."""
    def ask(name, args):
        t = tasks.Task(7, "x", status="running", started=1.0, asking=(name, args))
        ov.runner.tasks.append(t)
        got = []

        def work():
            tasks._local.task = t
            got.append(ov.confirm("Toby wants to: do it. Allow?"))

        threading.Thread(target=work, daemon=True).start()
        assert wait_until(ov, lambda: ov.pending_confirm)
        return t, got

    return ask


def written(widget):
    """Everything on the bar, also in text boxes."""
    here = widget.get("1.0", "end").rstrip("\n") if isinstance(widget, tk.Text) else ""
    return [here] * bool(here) + [w for child in widget.winfo_children() for w in written(child)]


def chips(ov):
    return [c.itemcget(i, "text") for w in ov.pending_confirm[2].winfo_children() for c in [w] for i in c.find_all()
            if c.type(i) == "text"]


def test_the_card_shows_all_of_it(ov, asked):
    _, got = asked("gmail_send", {"to": "sam@x.com", "subject": "Rent", "body": LONG})
    shown = written(ov.feed)
    assert LONG in shown and "sam@x.com" in shown and "₹12,500, $150.50" in shown and "Send" in shown
    assert not any("this task" in c for c in chips(ov))  # can't be undone: never for the rest
    ov._on_escape()
    assert wait_until(ov, lambda: got == [False])


def test_allow_for_this_task(ov, asked):
    t, got = asked("desktop_doc", {"action": "create", "name": "a", "text": "hi"})
    assert "Allow for this task" in chips(ov)
    ov.allow_rest(ov.confirm_waiting[0])
    assert wait_until(ov, lambda: got == [True]) and [ok.skill for ok in t.allowed] == ["desktop_doc"]
    saved = config.decisions()[-1]
    assert saved["ok"] and "of" not in saved and saved["tool"] == "desktop_doc"


def test_a_plain_yes_is_only_for_this_step(ov, asked):
    t, got = asked("desktop_doc", {"action": "create", "name": "a", "text": "hi"})
    ov._answer_confirm(True)
    assert wait_until(ov, lambda: got == [True]) and not t.allowed


# ---- the big screen --------------------------------------------------------------------------------

def on_screen(h):
    h._frame()
    return [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]


def test_no_blind_yes_to_what_cannot_be_undone(hud_ov, asked):
    _, got = asked("gmail_send", {"to": "sam@x.com", "subject": "Rent", "body": "Hello Sam,\nPlease pay ₹12,500 or $150.50."})
    h = hud_ov.hud
    seen = on_screen(h)
    assert hud.spaced("REVIEW") in seen and hud.spaced("APPROVE") not in seen
    h.approve()  # Enter, before you could read it: shows it instead
    assert h.page == "approvals" and hud_ov.pending_confirm and not got
    seen = on_screen(h)
    assert "sam@x.com" in seen and "₹12,500, $150.50" in seen and "Hello Sam," in seen
    h.approve()
    assert wait_until(hud_ov, lambda: got == [True])


def test_a_long_text_comes_in_parts(hud_ov, asked):
    body = "\n".join(f"line {n}" for n in range(150))
    _, got = asked("gmail_send", {"to": "sam@x.com", "subject": "x", "body": body})
    h = hud_ov.hud
    h.set_page("approvals")
    seen, parts = [], 0
    while hud_ov.pending_confirm and parts < 50:
        page = on_screen(h)
        seen += page
        parts += 1
        h.approve()
    assert parts > 2 and all(f"line {n}" in seen for n in range(150))
    assert wait_until(hud_ov, lambda: got == [True])


def test_low_risk_steps_keep_the_quick_yes(hud_ov, asked):
    t, got = asked("desktop_doc", {"action": "create", "name": "a", "text": LONG})
    h = hud_ov.hud
    assert hud.spaced("APPROVE") in on_screen(h)
    h.set_page("approvals")
    assert hud.spaced("FOR THIS TASK") in on_screen(h)
    h.approve()
    assert wait_until(hud_ov, lambda: got == [True]) and not t.allowed


def test_never_a_yes_while_the_screen_is_shared(hud_ov, asked, monkeypatch):
    _, got = asked("close_app", {"name": "spotify"})
    monkeypatch.setattr(shield, "on", lambda cfg: True)
    hud_ov.hud.approve()
    assert hud_ov.pending_confirm and not got


def test_wrapping_loses_nothing(hud_ov):
    text = "a  b " + "x" * 300 + " end"
    lines = hud_pages.wrapped(hud_ov.hud, text, 10, 200)
    assert len(lines) > 3 and "".join(lines).replace(" ", "") == text.replace(" ", "")
    assert all(hud_ov.hud.measure(line, 10) <= 200 for line in lines)


def test_which_questions_need_a_look():
    ask = {"tool": "power", "args": {"action": "shutdown"}, "question": "Toby wants to: shutdown. I can't undo this. Allow?"}
    assert not details.must_read(ask)  # the question says it all
    assert details.must_read({"tool": "run_command", "args": {"command": "del x"}, "question": "Toby wants to: run X"})
    assert not details.must_read({"question": "Allow?"})
