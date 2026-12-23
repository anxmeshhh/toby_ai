"""Ready-made recipes: clear requests that need no AI. No real app is touched."""

import pytest

from toby import core, tools
from toby.apps import ready


def steps(text, cfg):
    found = ready.find(text, cfg)
    return found and found["steps"]


@pytest.mark.parametrize("text, to, said", [
    ("Hey Toby, open WhatsApp, go to Mom and type I'll be late", "Mom", "I'll be late"),
    ("message Mom on WhatsApp that I'll be late.", "Mom", "I'll be late."),
    ("please text Priya Sharma on whatsapp: Lunch at 1: ok?", "Priya Sharma", "Lunch at 1: ok?"),
    ("open whatsapp and find Family group, then say see you all there", "Family group", "see you all there")])
def test_messages_keep_your_exact_words(cfg, text, to, said):
    assert steps(text, cfg) == [["message_contact", {"to": to, "text": said, "app": "WhatsApp"}]]


@pytest.mark.parametrize("text", [
    "message her on whatsapp that I'll be late", "message Mom on whatsapp something nice",
    "open whatsapp, go to Mom and write a birthday wish", "open whatsapp", "play it on spotify", "open that in vs code",
    "message Mom on whatsapp that I'm late and then open spotify", "email sam in outlook about lunch",
    "open my project folder in vs code", "what can I play on spotify?", "how do I open a project in vs code"])
def test_anything_less_clear_goes_to_the_ai(cfg, text):
    assert ready.find(text, cfg) is None


@pytest.mark.parametrize("text, wanted", [
    ("email sam@x.com in Outlook about lunch saying see you at 1",
     ["compose", {"target": "outlook", "to": "sam@x.com", "subject": "lunch", "body": "see you at 1"}]),
    ("email sam@x.com in outlook about lunch", ["compose", {"target": "outlook", "to": "sam@x.com", "subject": "lunch"}]),
    ("play lofi beats on Spotify!", ["compose", {"target": "spotify", "subject": "lofi beats"}]),
    ("open my toby ai project in VS Code", ["vscode_open", {"target": "toby ai"}])])
def test_other_apps(cfg, text, wanted):
    assert steps(text.rstrip("!"), cfg) == [wanted]


def test_every_example_works(cfg, monkeypatch):
    monkeypatch.setattr(tools, "find_files", lambda name: f"C:\\{name}.xlsx")
    for r in ready.READY:
        if r.example:
            assert ready.find(r.example, cfg), r.example


def test_excel_opens_the_only_workbook_found(cfg, monkeypatch):
    found = ["C:\\budget.xlsx", "C:\\budget.pdf"]
    monkeypatch.setattr(tools, "find_files", lambda name: "\n".join(found))
    assert steps("open my budget sheet in excel", cfg) == [["open_path", {"path": "C:\\budget.xlsx"}]]
    found.append("C:\\budget old.csv")
    assert steps("open my budget sheet in excel", cfg) is None  # the AI asks which
    found.pop()
    tools.set_permission("find_files", "off", cfg)
    assert steps("open my budget sheet in excel", cfg) is None


@pytest.fixture
def toby(cfg, events, monkeypatch):
    a = core.Assistant(cfg, events)
    a.asked, a.did = [], []
    a.brain.ask = lambda text: a.asked.append(text) or "from the AI"
    a.answer = "ok"
    monkeypatch.setattr(a, "run_tool", lambda name, args: a.did.append(name) or a.answer)
    return a


ASK = "message Mom on WhatsApp that I'll be late"


def test_done_without_the_ai(toby):
    assert toby.handle(ASK) == ("Sent to Mom in WhatsApp.", True)
    assert toby.did == ["message_contact"] and not toby.asked


def test_the_ai_hears_why_it_did_not_work(toby):
    toby.answer = "error: several chats match “Mom”: Mom Work, Mom Home. Ask the user which one"
    assert toby.handle(ASK) == ("from the AI", True)
    assert "Mom Work, Mom Home" in toby.asked[0] and toby.asked[0].startswith(ASK)


def test_your_no_ends_it(toby):
    toby.answer = "error: the user declined. Do not try again unless they ask."
    assert toby.handle(ASK) == ("Okay, I won't.", True) and not toby.asked
