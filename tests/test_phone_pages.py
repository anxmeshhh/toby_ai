"""The nine pages on the phone: real data, nothing private without your yes, and never a key."""

import datetime as dt
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_door import bar, gate, heard, let_in, ov, stub_window_manager, texts, wait  # noqa: F401  (fixtures)

from toby import (
    automations,
    buddy,
    coding,
    config,
    connectors,
    door,
    living,
    memory,
    overlay,
    phone_pages,
    phones,
    recipes,
    reminders,
    setups,
    tasks,
    tools,
)
from toby.connectors import vault


@pytest.fixture
def page(cfg):
    """page("Jobs", done jobs) -> its rows, checked: each fits what docs/learn/phone.md says."""
    def go(name, *done, muted=False):
        rows = phone_pages.rows(name, cfg, list(done), muted)
        assert all(isinstance(r["in"], str) and isinstance(r["text"], str) and isinstance(r["note"], str) for r in rows)
        json.dumps(rows)
        return rows
    return go


def under(rows, where):
    return [r for r in rows if r["in"] == where]


# ---- jobs, schedule, log ---------------------------------------------------------------------

def test_the_jobs_page(page, monkeypatch):
    monkeypatch.setattr(tasks.watches, "all", [tasks.Watch(1, "the download to finish", None, 9, None),
                                               tasks.Watch(2, "something secret", None, 9, None, private=True)])
    monkeypatch.setattr(living, "items", lambda: [
        {"name": "Trip plan", "source": "page", "what": "example.com", "note": "", "last": 5.0, "paused": False}])
    rule = {"id": "1", "trigger": "app_opens", "value": "code", "does": "play lofi", "paused": True, "steps": []}
    monkeypatch.setattr(automations, "rules", lambda: [rule])
    monkeypatch.setattr(coding, "states", lambda: [{"branch": "dark-mode", "gone": False, "active": 0, "commits": 2, "path": r"C:\made\up"}])
    rows = page("Jobs")
    assert [(r["in"], r["text"]) for r in rows] == [
        ("Watching", "the download to finish"), ("Kept up to date", "Trip plan"), ("Automatic", automations.words(rule)), ("Claude Code", "dark-mode")]
    assert rows[1]["on"] and rows[1]["note"] == "the page example.com" and not rows[2]["on"] and rows[3]["note"].endswith("2 commits")
    assert "made" not in json.dumps(rows)


def test_a_watch_from_off_the_record_knows_it(monkeypatch):
    monkeypatch.setattr(tasks._local, "task", tasks.Task(1, "x", private=True), raising=False)
    watches = tasks.Watches()
    watches.thread = True  # none is started
    assert watches.add("a mail", lambda: None, 9, print).private
    monkeypatch.setattr(tasks._local, "task", None)
    assert not watches.add("a mail", lambda: None, 9, print).private


def test_the_schedule_page(page, monkeypatch):
    now = time.time()
    timers = [SimpleNamespace(id="a", label="Tea", ends=now + 60, total=600), SimpleNamespace(id="b", label="secret", ends=now + 90, total=600)]
    monkeypatch.setattr(reminders, "timers", lambda: timers)
    monkeypatch.setattr(reminders, "saved", lambda: [{"id": "c", "at": now + 30, "text": "call Sam"}])
    monkeypatch.setitem(reminders._names, "b", "secret")
    clock = time.strftime("%H:%M", time.localtime(now + 7200))
    monkeypatch.setattr(automations, "rules", lambda: [{"id": "1", "trigger": "time", "value": clock, "does": "tidy Downloads", "paused": False}])
    rows = page("Schedule", tasks.Task(1, "open notes", status="done", finished=now))
    assert [r["text"] for r in rows] == ["call Sam", "Tea", "a timer from private mode", "tidy Downloads", "open notes"]
    assert rows[1]["ends"] == now + 60 and rows[1]["total"] == 600 and rows[4]["note"] == "done" and rows[4]["when"] == now


def test_the_log_page(page):
    buddy.record("opening Spotify")
    buddy.record("sending a mail to sam@example.com", allowed="you", tool="gmail_send")
    config.add_decision({"asked": 1, "answered": 2.0, "ok": True, "question": "Toby wants to: message Sam. Allow?", "tool": "message_contact"})
    rows = page("Log")
    assert under(rows, "Today")[0]["text"].startswith("Today I did 2 things")
    did = under(rows, "What he did")
    assert [d["text"] for d in did] == ["sending a mail to (a mail address)", "opening Spotify"] and did[0]["note"] == "You said yes" and did[0]["how"] == "done"
    assert under(rows, "Your last answers") == [{"in": "Your last answers", "text": "Message Sam", "note": "You said yes", "when": 2.0}]


# ---- permissions, memory, skills ---------------------------------------------------------------

def test_the_permissions_page_only_offers_what_is_stricter(page, cfg):
    cfg["permissions"] = {"notes": "ask", "clips": "off"}
    rows = {r["skill"]: r for r in page("Permissions")}
    assert set(rows) == set(tools.names(cfg))
    assert rows["open_app"]["now"] == "auto" and rows["open_app"]["can"] == ["ask", "off"]
    assert rows["notes"]["can"] == ["off"] and rows["clips"]["can"] == [] and rows["power"]["in"].startswith("Sensitive")


def test_the_memory_page_has_no_answers(page, monkeypatch):
    monkeypatch.setattr(memory, "facts", lambda: [{"fact": "Likes tea", "section": "Likes and dislikes", "added": "2030-01-01", "said": "I like tea"},
                                                  {"fact": "Writes from sam@example.com", "section": "Basics"}])
    monkeypatch.setattr(memory, "chats", lambda: [{"text": "You said: read my notes\nToby answered: the whole file", "added": "2030-01-02"}])
    rows = page("Memory")
    assert [(r["in"], r["text"], r.get("number")) for r in rows] == [
        ("Likes and dislikes", "Likes tea", 1), ("Basics", "Writes from (a mail address)", 2), ("Earlier chats", "read my notes", None)]
    assert "whole file" not in json.dumps(rows)


def test_the_skills_page(page, monkeypatch):
    monkeypatch.setattr(recipes, "saved", lambda: {"a": {"text": "open notes and add the date", "steps": [["notes", {}]], "worked": 3, "failed": 1, "last": 5.0}})
    monkeypatch.setattr(setups, "saved", lambda: {"study": {"name": "Study mode", "windows": []}})
    rows = page("Skills")
    assert under(rows, "Try one") and under(rows, "Jobs he learned")[0]["note"] == "worked 3 of 4 times"
    assert under(rows, "Your window setups")[0]["text"] == "Study mode" and any(r["text"] == "Set timer" for r in under(rows, "All skills"))


def test_stricter_works_from_the_phone_and_looser_never(bar):  # noqa: F811
    bar.phone.send(t="do", what="permission", skill="open_app", to="ask")
    rows = heard(bar, "page", name="Permissions")["rows"]
    assert next(r for r in rows if r.get("skill") == "open_app")["now"] == "ask" and config.load()["permissions"] == {"open_app": "ask"}
    assert phones.did()[-1]["what"] == "set open app to ask"
    for skill, to in (("open_app", "auto"), ("power", "auto"), ("nothing", "off"), ("open_app", "always"), ("", "")):
        bar.phone.send(t="do", what="permission", skill=skill, to=to)
        assert "only you can do it at the PC" in heard(bar, "error")["text"]
        assert heard(bar, "page")
    assert bar.cfg["permissions"] == {"open_app": "ask"}
    bar.phone.send(t="do", what="permission", skill="open_app", to="off")
    assert heard(bar, "page") and tools.permission("open_app", bar.cfg) == "off"


@pytest.mark.parametrize("message", [{}, {"what": "unmute"}, {"what": ["permission"]}, {"what": "reset"}])
def test_nothing_else_can_be_done(gate, let_in, message):  # noqa: F811
    phone = let_in("ask")
    phone.send(t="do", **message)
    assert "can't do that" in phone.until("error")["text"] and not gate.posted


def test_a_phone_that_only_sees_changes_nothing(gate, let_in):  # noqa: F811
    phone = let_in("jobs", "private")
    phone.send(t="do", what="permission", skill="open_app", to="off")
    assert "may not" in phone.until("error")["text"] and not gate.posted


# ---- usage, connections, voice and brain -------------------------------------------------------

def test_the_usage_page(page, monkeypatch, cfg):
    monkeypatch.setattr(config, "usage_today", lambda: {"tokens": 9000, "calls": 3, "audio_seconds": 90.0, "models": {
        "openai/gpt-oss-120b": {"in": 8000, "out": 1000, "calls": 3, "left": 78, "limit": 100}}})
    yesterday = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    monkeypatch.setattr(config, "usage_history", lambda: {yesterday: {"tokens": 500}, "2001-01-01": {"tokens": 1}})
    rows = page("Usage")
    days = under(rows, "Tokens a day")
    assert len(days) == 14 and [d["used"] for d in days[-3:]] == [0, 500, 9000] and days[-2]["text"] == yesterday
    assert [(r["used"], r["most"]) for r in under(rows, "Limits")] == [(9000, cfg["daily_token_budget"]), (9000, 200_000), (1.5, 30)]
    model = under(rows, "By model, today")[0]
    assert model["text"] == "gpt-oss-120b" and "78 of 100 requests left" in model["note"]


def test_the_connections_page_never_says_which_account(page, monkeypatch):
    connector = connectors.every()[0]
    scope = next(iter(connector.scopes))
    vault.put(connector.name, json.dumps({"scopes": [scope], "email": "sam@example.com", "refresh_token": "made-up-token"}))
    monkeypatch.setattr(connectors, "granted", lambda name: [scope] if name == connector.name else [])
    phones.add("iPhone", ["jobs"])
    rows = page("Connections")
    mine = under(rows, connector.label)
    assert mine[0]["text"] == "Connected" and mine[1]["on"] and [r["text"] for r in under(rows, "Phones")] == ["iPhone"]
    assert under(rows, connectors.every()[1].label)[0]["text"] == "Not connected"
    said = json.dumps(rows)
    assert "example.com" not in said and "made-up" not in said and "sam" not in said


def test_the_voice_and_brain_page(page, cfg):
    cfg.update(voice=True, voice_rate=2)
    rows = {r["text"]: r for r in page("Voice and brain")}
    assert rows["Who thinks"]["now"] == cfg["brain"] and rows["Speed"]["note"] == "+2" and rows["Aloud at the PC"]["on"]
    assert not {r["text"]: r for r in page("Voice and brain", muted=True)}["Aloud at the PC"]["on"]


def test_the_phone_can_mute_him_and_only_the_pc_ends_it(bar):  # noqa: F811
    for _ in range(2):
        bar.phone.send(t="do", what="mute")
        rows = heard(bar, "page", name="Voice and brain")["rows"]
        assert bar.muted and next(r for r in rows if r["text"] == "Aloud at the PC")["on"] is False
    assert [d["what"] for d in phones.did()].count("muted him at the PC") == 1
    bar._toggle_mute()
    assert not bar.door.muted


def test_every_page_is_there(page):
    for name in ("Jobs", "Schedule", "Permissions", "Memory", "Log", "Skills", "Usage", "Connections", "Voice and brain"):
        assert isinstance(page(name), list)
    assert len(phone_pages.PAGES) == 9


# ---- what is never on a page, and who sees them --------------------------------------------------

def test_no_page_shows_a_key_or_a_mail_address_or_a_whole_book():
    assert phone_pages.clean("my key is gsk_" + "a" * 30 + " and sam.b+x@mail.example.com is me") == "my key is (a key) and (a mail address) is me"
    assert len(phone_pages.clean("word " * 5000)) == phone_pages.LONGEST


def test_the_door_shows_a_page_to_a_phone_that_may_see_it(gate, let_in, cfg):  # noqa: F811
    gate.cfg.update(cfg)
    hidden = SimpleNamespace(id=2, text="secret plan", status="done", last_step="", secret="", private=True, active=False, finished=5.0)
    gate.jobs += [SimpleNamespace(id=1, text="open notes", status="done", last_step="", secret="", private=False, active=False, finished=5.0), hidden]
    sees, asks = let_in("jobs"), let_in("ask")
    sees.send(t="page", name="Schedule")
    assert [r["text"] for r in sees.until("page", name="Schedule")["rows"]] == ["open notes"]
    asks.send(t="page", name="Schedule")
    assert "may not see jobs" in asks.until("error", id="Schedule")["text"]


@pytest.mark.parametrize("name", ["Log", "Memory"])
def test_log_and_memory_need_a_permission_of_their_own(gate, let_in, cfg, name):  # noqa: F811
    gate.cfg.update(cfg)
    phone = let_in("jobs", "ask", "files")
    phone.send(t="page", name=name)
    assert "may not see log and memory" in phone.until("error", id=name)["text"]
    gate.allow(phone.who, "private", True)
    phone.send(t="page", name=name)
    assert phone.until("page", name=name)


def test_a_permission_you_take_back_counts_for_a_page_on_its_way(gate, let_in, cfg, monkeypatch):  # noqa: F811
    gate.cfg.update(cfg)
    phone = let_in("jobs", "private")
    monkeypatch.setattr(phone_pages, "rows", lambda *a: (gate.allow(phone.who, "private", False), [])[1])
    phone.send(t="page", name="Log")
    with pytest.raises(TimeoutError):
        phone.until("page", 0.5)


@pytest.mark.parametrize("name", [None, 7, ["Log"], "", "Secrets", "x" * 5000])
def test_a_page_nobody_knows(gate, let_in, name):  # noqa: F811
    phone = let_in("jobs")
    phone.send(t="page", name=name)
    assert len(phone.until("error")["id"]) <= 64


def test_the_door_knows_every_message_of_the_example_and_of_the_docs(gate, let_in, cfg):  # noqa: F811
    root = Path(__file__).parent
    said = [json.loads(f["text"]) for f in json.loads((root / "phone_example.json").read_text("utf-8"))["phone_to_pc"]]
    docs = (root.parent / "docs/learn/phone.md").read_text("utf-8")
    assert {m["t"] for m in said} == set(door.HEARS) and all(f"\n| `{t}` |" in docs for t in door.HEARS)
    assert all(f"\n| `{name}` |" in docs for name in phone_pages.PAGES)
    gate.cfg.update(cfg)
    phone, gate.since = let_in(*phones.MAY), 0.0
    for message in said:
        if message["t"] in ("page", "do", "voice"):
            phone.send(**{**message, **({"at": time.time()} if "at" in message else {})})
    # the made-up sound is a millisecond long
    assert "too short" in phone.until("error")["text"] and phone.until("page") and wait(lambda: len(gate.posted) == 2)


def test_a_page_that_breaks_says_so(gate, let_in, monkeypatch):  # noqa: F811
    monkeypatch.setitem(phone_pages.PAGES, "Jobs", lambda *a: 1 / 0)
    phone = let_in("jobs")
    phone.send(t="page", name="Jobs")
    assert "couldn't read that page" in phone.until("error", id="Jobs")["text"]


def test_a_new_phone_never_gets_log_and_memory_while_it_connects(ov, monkeypatch):  # noqa: F811
    given, press, chip = [], [], overlay.Chip
    monkeypatch.setattr(ov, "_come_by", lambda: None)
    monkeypatch.setattr(overlay, "Chip", lambda parent, label, command, **how: press.append(command) or chip(parent, label, command, **how))
    ov._on_phone_new("iPhone", "0042", given.append)
    for command in press:
        command()
    assert given == [None, ["jobs"], ["jobs", "ask"], ["jobs", "ask", "files"]]
    ov.cfg["phone"] = True
    phones.add("iPhone", ["jobs"])
    ov._show_settings()
    assert "see log and memory" in texts(ov) and "see log and memory ✓" not in texts(ov)


