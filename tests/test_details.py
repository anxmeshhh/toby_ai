"""What you see before you say yes, and an OK for the rest of a task."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import json

import pytest

from toby import connectors, details, tools, winapi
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
    win = winapi.Window(*[{"title": "Family - WhatsApp"}.get(f, 0) for f in winapi.Window._fields])
    assert details.rows("type_into", {"window": "whats", "text": "on my way", "press_enter": True, "win": win}) == [
        ("Window", "Family - WhatsApp"), ("Text", "on my way"), ("Button", "Enter, which sends it in most apps")]
    reply = {"text": "ok", "chat": "Sam", "win": win, "app": "WhatsApp", "to": "", "draft": "half a"}
    rows = dict(details.rows("reply_here", reply))
    assert rows["To"].startswith("Sam (you said so") and rows["Already in the box"] == "half a" and rows["Button"] == "Send"
    assert dict(details.rows("reply_here", {**reply, "to": "Family"}))["To"] == "Family"
    assert "Button" not in dict(details.rows("reply_here", {**reply, "text": "a\nb", "send": False}))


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
