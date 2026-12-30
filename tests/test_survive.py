"""After a crash: look what is really done, go on with safe steps, ask about the rest (survive.py)."""

import time

import pytest
from test_journal import desktop, killed_at, rows, states  # noqa: F401  (desktop: a fixture)
from test_overlay import hud_ov, ov  # noqa: F401  (fixtures)

from toby import buddy, chat, journal, private, survive, tasks, tools
from toby.connectors import calendar, gmail

SENDING = "send an email to sam@example.com"


def restarted(monkeypatch, status="running", steps=(), **task):
    """A task from an earlier start, with steps (tool, args, what, state)."""
    t = tasks.Task(1, "write a report", **task)
    journal.begin(t)
    for tool, args, what, state in steps:
        n = journal.wants(t, tool, args, what, survive.limits.reaches_out(tool, args))
        if state != "asked":
            journal.doing(n, survive.before(tool, args), False)
        if state not in ("asked", "doing"):
            journal.over(n, state)
    if status != "running":
        journal.status(t, status)
    monkeypatch.setattr(journal, "RUN", "the next start")
    return t


@pytest.fixture(autouse=True)
def pc_was_on(monkeypatch):
    monkeypatch.setattr(survive.psutil, "boot_time", lambda: 0.0)


# ---- a real kill, then a new start ---------------------------------------------------------------

def outbox(folder):
    box = folder / "outbox.txt"
    return box.read_text().splitlines() if box.exists() else []


@pytest.mark.parametrize("spot, asks_first, sent", [
    ("thinking", False, 1), ("saved 1", False, 1), ("writing", False, 1), ("written", False, 1), ("noted 1", False, 1), ("asking", False, 1),
    ("saved 2", True, 0), ("sent", True, 1), ("over 2", True, 1), ("noted 2", False, 1)])
def test_killed_and_started_again(tmp_path, spot, asks_first, sent):
    killed_at(tmp_path, spot)
    killed_at(tmp_path, "back", "DONE")
    assert (tmp_path / "desktop" / "report.txt").read_text().strip() == "the new report"
    assert len(outbox(tmp_path)) == sent  # "saved 2": he can't know that it never went out, so he doesn't send it
    asked = (tmp_path / "questions.txt").read_text("utf-8") if (tmp_path / "questions.txt").exists() else ""
    assert ("Toby wants to: go on with" in asked) == asks_first == ("without doing this again: " + SENDING in asked)


# ---- looking ---------------------------------------------------------------------------------------

def test_he_looks_at_the_file(desktop, monkeypatch):  # noqa: F811
    file = desktop / "a.txt"
    file.write_text("old")
    step = ("desktop_doc", {"action": "append", "name": "a.txt", "text": "x"}, "adding to 'a.txt'", "doing")
    restarted(monkeypatch, steps=[step])
    (row,) = journal.left()
    assert survive.look(row["steps"][0]) == "not"
    file.write_text("old\nx")
    (back,) = survive.come_back()
    assert back.changed == ["adding to 'a.txt'"] and not back.ask


def test_he_looks_at_moved_files(desktop, monkeypatch):  # noqa: F811
    pairs = [(desktop / n, desktop / "Documents" / n) for n in ("a.txt", "b.txt")]
    for old, _ in pairs:
        old.write_text(old.name)
    step = {"state": "doing", "at": 0, "seen": survive.before("tidy_folder", {"moves": pairs})}
    assert survive.look(step) == "not"
    (desktop / "Documents").mkdir()
    pairs[0][0].rename(pairs[0][1])
    assert survive.look(step) == "changed"
    pairs[1][0].rename(pairs[1][1])
    assert survive.look(step) == "done"


@pytest.mark.parametrize("found, says", [([{"id": "1"}], "done"), ([], "unsure"), (ConnectionError("offline"), "unsure"),
                                         (tools.ToolError("not on Auto"), "unsure")])
def test_he_looks_in_the_sent_mail(monkeypatch, found, says):
    asked = []

    def look(query):
        asked.append(query)
        if isinstance(found, Exception):
            raise found
        return found

    monkeypatch.setattr(gmail, "look", look)
    seen = survive.before("gmail_send", {"to": "Sam <sam@example.com>", "subject": 'The "big" report', "body": "secret"})
    assert "secret" not in str(seen)
    assert survive.look({"state": "doing", "at": 1000.0, "seen": seen}) == says
    assert asked == ['in:sent to:sam@example.com subject:"The big report" after:940']


def test_he_looks_in_the_calendar_only_if_he_may(monkeypatch):
    seen = survive.before("calendar_add", {"title": "Dentist", "start": "2026-12-31T10:00"})
    step = {"state": "doing", "at": 0, "seen": seen}
    event = {"summary": "Dentist", "start": {"dateTime": "2026-12-31T10:00:00"}, "end": {"dateTime": "2026-12-31T11:00:00"}}
    monkeypatch.setattr(calendar, "_events", lambda start, end: [event])
    assert survive.look(step) == "unsure"  # not connected
    monkeypatch.setitem(tools.TOOLS, "calendar_agenda", calendar.CONNECTOR.tools["calendar_agenda"])
    assert survive.look(step) == "done"
    event["summary"] = "Something else"
    assert survive.look(step) == "unsure"


# ---- going on by himself, or asking ----------------------------------------------------------------

DONE = ("desktop_doc", {"name": "a.txt"}, "creating 'a.txt'", "done")
WHO_KNOWS = ("message_contact", {"to": "Sam", "text": "hi"}, "sending “hi” to Sam", "doing")


@pytest.mark.parametrize("how, ask", [
    ({"steps": [DONE]}, False), ({"steps": [WHO_KNOWS]}, True), ({"steps": [("set_timer", {"minutes": 5}, "setting a timer", "doing")]}, True),
    ({"status": "paused"}, True), ({"status": "closed"}, True)])
def test_when_he_asks_first(desktop, monkeypatch, how, ask):  # noqa: F811
    restarted(monkeypatch, **how)
    (back,) = survive.come_back()
    assert back.ask == ask


def test_he_asks_when_it_is_long_ago_or_the_pc_was_restarted_or_it_failed_before(monkeypatch):
    t = restarted(monkeypatch)
    now = time.time()
    monkeypatch.setattr(survive.time, "time", lambda: now + 3600)
    assert survive.come_back()[0].ask
    monkeypatch.setattr(survive.time, "time", lambda: now)
    monkeypatch.setattr(survive.psutil, "boot_time", lambda: now + 5)
    assert survive.come_back()[0].ask
    monkeypatch.setattr(survive.psutil, "boot_time", lambda: 0.0)
    assert not survive.come_back()[0].ask
    journal.begin(t)  # he goes on, and stops halfway again
    monkeypatch.setattr(journal, "RUN", "the third start")
    assert survive.come_back()[0].ask


def test_what_you_stopped_and_a_restart_of_the_pc_stay_ended(monkeypatch):
    restarted(monkeypatch, status="cancelled")
    monkeypatch.setattr(journal, "RUN", "x")
    restarted(monkeypatch, steps=[("power", {"action": "restart"}, "restart", "doing")])
    assert survive.come_back() == [] and rows("task") == []


def test_a_rule_and_a_request_with_a_secret_are_only_told(monkeypatch):
    restarted(monkeypatch, work=lambda _: None)
    (back,) = survive.come_back()
    assert back.ends and "Ask me again" in survive.words([back]) and rows("task") == []
    t = tasks.Task(2, "log in with password hunter2")
    journal.begin(t)
    monkeypatch.setattr(journal, "RUN", "x")
    (back,) = survive.come_back()
    assert back.ends and "hunter2" not in survive.words([back])


def test_nothing_is_said_off_the_record(monkeypatch):
    restarted(monkeypatch)
    chat.record("just between us")
    assert survive.come_back() == [] and len(rows("task")) == 1  # it waits


def run(assistant, back, answer=True):
    done, told = [], []
    assistant.brain.ask = lambda text: told.append(text) or "All done."
    assistant.events.allow = answer
    runner = tasks.Runner(assistant.handle, done.append)
    runner.submit(back.text, back=back)
    end = time.time() + 5
    while not done and time.time() < end:
        time.sleep(0.01)
    return done[0], told


def test_going_on_tells_the_ai_what_is_done(assistant, monkeypatch):
    t = restarted(monkeypatch, steps=[DONE])
    t.changes = [{"kind": "change", "note": "make it short", "seen": True}]
    journal.changed(t)
    (back,) = survive.come_back()
    task, (told,) = run(assistant, back)
    assert told.startswith("write a report\n") and "don't repeat: creating 'a.txt'" in told and "make it short" in told
    assert task.reply == "All done." and "confirm" not in assistant.events.kinds() and rows("task") == []


@pytest.mark.parametrize("yes", [True, False])
def test_your_answer_counts(assistant, monkeypatch, yes):
    restarted(monkeypatch, steps=[DONE, WHO_KNOWS])
    (back,) = survive.come_back()
    task, told = run(assistant, back, yes)
    assert bool(told) == yes and (yes or task.reply == "Okay, I left it there.")
    assert "without doing this again: sending “hi” to Sam" in assistant.events.log[0][1]
    assert [r[4] for r in rows()] == ["sending “hi” to Sam"]  # he still knows that this one may have gone out


def test_closing_toby_is_no_crash(monkeypatch):
    t = tasks.Task(1, "write a report")
    journal.begin(t)
    journal.closing()
    monkeypatch.setattr(journal, "RUN", "x")
    (back,) = survive.come_back()
    assert back.closed and survive.words([back]).startswith("You closed me while I was busy.")


# ---- "this is where we were" -------------------------------------------------------------------------

def test_the_words_are_short_and_say_it_all(monkeypatch):
    restarted(monkeypatch, steps=[DONE, WHO_KNOWS])
    said = survive.words(survive.come_back())
    assert said == ("I stopped halfway and started again. This is where we were:\n“write a report”. Done: creating 'a.txt'. I can't tell whether "
                    "this happened: sending “hi” to Sam. I won't do that again by myself. I'll ask you before I go on.")
    many = survive.Back("k", "long " * 50, time.time(), [], done=[f"step {n} " + "x" * 200 for n in range(9)], ask=False)
    assert len(survive.words([many])) < 450 and survive.words([]) == ""


def test_the_bar_says_it_and_goes_on(hud_ov, monkeypatch):  # noqa: F811
    said, went = [], []
    monkeypatch.setattr(buddy, "notify", lambda text, *a, **k: said.append(text))
    monkeypatch.setattr(hud_ov.runner, "submit", lambda text, back=None, **k: went.append(back))
    restarted(monkeypatch, steps=[DONE])
    backs = survive.come_back()
    hud_ov._on_back(backs)
    assert "This is where we were" in said[0] and went == backs
    hud_ov._on_back([])
    assert len(said) == 1


# ---- never twice -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("spot, sent", [("noted 1", 1), ("asking", 1), ("saved 2", 0), ("sent", 1), ("over 2", 1), ("noted 2", 1)])
def test_a_mail_never_goes_twice_even_when_the_ai_insists(tmp_path, spot, sent):
    killed_at(tmp_path, spot)
    killed_at(tmp_path, "back, stubborn", "DONE")
    assert len(outbox(tmp_path)) == sent


@pytest.fixture
def mail(monkeypatch):
    sent = []

    def send(to, subject, body, cc="", bcc=""):
        sent.append(to)
        return f"sent to {to}"

    monkeypatch.setitem(tools.TOOLS, "gmail_send", {**gmail.CONNECTOR.tools["gmail_send"], "fn": send})
    return sent


MAIL = {"to": "sam@example.com", "subject": "Report", "body": "Here it is"}


def test_asked_for_again_he_says_that_it_may_have_gone_out(assistant, mail, monkeypatch):
    restarted(monkeypatch, steps=[("gmail_send", MAIL, "send an email to sam@example.com", "doing")])
    assert assistant.run_tool("gmail_send", dict(MAIL)).startswith("sent")  # your own new request
    assert "I may have done this already: send an email to sam@example.com." in assistant.events.log[0][1]
    assistant.run_tool("gmail_send", {**MAIL, "to": "kim@example.com"})  # someone else
    assert "already" not in [e[1] for e in assistant.events.log if e[0] == "confirm"][1]


def test_the_doubt_ends_when_it_is_sent_again(assistant, mail, monkeypatch):
    restarted(monkeypatch, steps=[("gmail_send", MAIL, "send an email", "unsure")])
    journal.finish(tasks.Task(9, "x", key=rows("task")[0][0], saved=True))
    t = tasks.Task(2, "send it again")
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    journal.begin(t)
    assistant.run_tool("gmail_send", dict(MAIL))
    journal.finish(t)
    assert rows() == []


def test_a_lost_connection_counts_as_maybe_sent(assistant, mail, monkeypatch):
    t = tasks.Task(1, "mail Sam the report")
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    journal.begin(t)

    def lost(to, subject, body, cc="", bcc=""):
        raise tools.ToolError("lost the connection to Google, so it may or may not have gone through. Check before trying again")

    monkeypatch.setitem(tools.TOOLS["gmail_send"], "fn", lost)
    assistant.run_tool("gmail_send", dict(MAIL))
    assistant.run_tool("gmail_send", dict(MAIL))
    first, second = [e[1] for e in assistant.events.log if e[0] == "confirm"]
    assert "already" not in first and "I may have done this already" in second


def test_after_a_restart_other_words_for_the_same_step_ask(assistant, monkeypatch):
    """On Auto a calendar event doesn't ask. After a restart one that looks new may be the old one."""
    assistant.cfg["write_actions"] = "auto"
    made = []
    monkeypatch.setitem(tools.TOOLS, "calendar_add", {**calendar.CONNECTOR.tools["calendar_add"],
                                                      "fn": lambda title, start, end="", location="", details="": made.append(title) or "added"})
    t = restarted(monkeypatch, steps=[("calendar_add", {"title": "Dentist", "start": "2026-12-31"}, "add Dentist", "done")])
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    assistant.events.allow = False
    assert "declined" in assistant.run_tool("calendar_add", {"title": "Visit the dentist", "start": "2026-12-31"})
    assert "Before the restart I did this: add Dentist." in assistant.events.log[0][1] and not made
    assert "It is not done again" in assistant.run_tool("calendar_add", {"title": "Dentist", "start": "2026-12-31"})


def test_your_own_words_do_not_skip_the_question_then(assistant, monkeypatch):
    """A message in your own words goes out after a countdown. Not when it may have gone out already."""
    from toby import trust

    assistant.cfg["write_actions"] = "auto"
    ready = {"to": "Sam", "text": "hi", "app": "WhatsApp", "alone": True, "draft": ""}
    monkeypatch.setitem(tools.TOOLS["message_contact"], "prepare", lambda a: dict(ready))
    monkeypatch.setitem(tools.TOOLS["message_contact"], "fn", lambda to, text, app="", alone=False, draft="": "sent")
    monkeypatch.setattr(trust, "your_message", lambda *a: True)
    restarted(monkeypatch, steps=[WHO_KNOWS])
    assistant.events.allow = False
    assistant._did.by_ai = True
    assistant._did.said = "message Sam hi"
    assert "declined" in assistant.run_tool("message_contact", {"to": "sam", "text": "hi"})


def test_a_calendar_title_is_saved_without_its_secret():
    seen = survive.before("calendar_add", {"title": "Call the bank, PIN 4821", "start": "2026-12-31"})
    assert "4821" not in str(seen) and "Call the bank" in seen["event"]


# ---- a step that didn't work, a refusal, and private mode ----------------------------------------------

FILE_STEP = ("desktop_doc", {"action": "append", "name": "a.txt", "text": "x"}, "adding to 'a.txt'", "missed")


@pytest.mark.parametrize("text", ["x", "x, in other words"])
def test_a_step_that_did_not_work_is_not_repeated_by_itself(assistant, desktop, monkeypatch, text):  # noqa: F811
    (desktop / "a.txt").write_text("old")
    assistant.cfg["write_actions"] = "auto"
    t = restarted(monkeypatch, steps=[FILE_STEP])
    (back,) = survive.come_back()
    assert back.ask and back.missed == ["adding to 'a.txt'"] and not back.changed
    assert "This didn't work: adding to 'a.txt'. I won't try it again by myself." in survive.words([back])
    assert "without doing this again: adding to 'a.txt'" in survive._question(back)
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    assistant.events.allow = False
    result = assistant.run_tool("desktop_doc", {**FILE_STEP[1], "text": text})  # the AI insists
    assert result.startswith("error") and (desktop / "a.txt").read_text() == "old"
    asked = [e for e in assistant.events.log if e[0] == "confirm"]
    assert len(asked) == (text != "x")


def test_a_failed_check_is_saved_as_that(assistant, desktop, monkeypatch):  # noqa: F811
    from toby import verify

    t = tasks.Task(1, "write it")
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    journal.begin(t)
    for tool, args in (("desktop_doc", {"action": "create", "name": "a.txt", "text": "x"}), ("message_contact", {"to": "Sam", "text": "hi"})):
        monkeypatch.setitem(tools.TOOLS[tool], "prepare", None)
        monkeypatch.setitem(tools.TOOLS[tool], "fn", lambda action="", name="", text="", to="", app="": verify.later(lambda: False) or "done")
        assert "didn't work" in assistant.run_tool(tool, args)
    assert [s for _, s in states()] == ["missed", "missed"]
    journal.finish(t)
    assert [t for t, _ in states()] == ["message_contact"]  # it may have reached Sam all the same
    assert "I may have done this already" in journal.twin(None, "message_contact", {"to": "Sam", "text": "hi"})[0]


def test_a_refusal_stays_one(assistant, mail, monkeypatch):
    t = tasks.Task(1, "mail Sam the report")
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    journal.begin(t)
    assistant.events.allow = False
    assistant.run_tool("gmail_send", dict(MAIL))
    assistant.events.allow = True

    def on_its_way(to, subject, body, cc="", bcc=""):
        private.go()
        with private.out("a mail"):
            raise AssertionError

    for stop in (on_its_way, lambda to, subject, body, cc="", bcc="": (_ for _ in ()).throw(tools.ToolError(private.NO))):
        private.leave()
        monkeypatch.setitem(tools.TOOLS["gmail_send"], "fn", stop)
        assistant.run_tool("gmail_send", dict(MAIL))
    private.leave()
    monkeypatch.setattr(assistant.events, "confirm", lambda question: private.go() and True)  # you go private while he asks
    assistant.run_tool("gmail_send", dict(MAIL))
    assert [s for _, s in states()] == ["refused"] * 4
    private.leave()
    monkeypatch.setattr(journal, "RUN", "the next start")
    (back,) = survive.come_back()
    assert len(back.refused) == 4 and not back.unsure and not back.done and not back.missed


def test_nothing_of_private_mode_is_kept_or_told(assistant, desktop, monkeypatch):  # noqa: F811
    (desktop / "a.txt").write_text("SECRET before")
    private.go()
    t = tasks.Task(1, "write the SECRET down")
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    journal.begin(t)
    assistant.cfg["write_actions"] = "auto"
    assistant.run_tool("desktop_doc", {"action": "append", "name": "a.txt", "text": "SECRET"})
    private.leave()  # the task was private, so it stays that way to its end
    assistant.run_tool("desktop_doc", {"action": "append", "name": "a.txt", "text": "SECRET too"})
    assert "SECRET too" in (desktop / "a.txt").read_text()
    assert not rows("task") and not rows() and not rows("copy") and not rows("undo")
    monkeypatch.setattr(tasks._local, "task", None)
    monkeypatch.setattr(journal, "RUN", "the next start")
    assert survive.come_back() == [] and buddy.undo()[1] and "SECRET too" not in (desktop / "a.txt").read_text()


def test_what_was_going_before_private_mode_waits(monkeypatch):
    restarted(monkeypatch)
    private.go()
    assert survive.come_back() == []
    private.leave()
    assert len(survive.come_back()) == 1
