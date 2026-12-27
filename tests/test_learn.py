"""Learning about you: the AI, the desk and the clock are all pretend."""

import datetime as dt
import json
from types import SimpleNamespace

import pytest

from toby import brain, buddy, chat, config, learn, memory, tasks, winapi

LINES = ["I moved to Pune for my new job", "my sister Ana will visit on sunday", "please open the budget sheet for me"]


@pytest.fixture
def toby(cfg, monkeypatch):
    """toby.finds: what the AI finds; toby.seen: what it was given; toby.said: what Toby said unasked."""
    t = SimpleNamespace(finds=[], writes="", seen=[], said=[], cfg=cfg)

    def ask(system, data, max_tokens, small=False):
        assert small
        t.seen.append(data)
        if isinstance(t.finds, Exception):
            raise t.finds
        return SimpleNamespace(message=SimpleNamespace(content=json.dumps({"facts": t.finds, "writes": t.writes})))

    def look(lines=LINES, working=False):
        for line in lines:
            memory.learn(line)
        learn.tick(cfg, working)

    monkeypatch.setattr(learn, "ask_ai", ask)
    monkeypatch.setattr(learn, "QUIET", 0)
    monkeypatch.setattr(learn.threading, "Thread", lambda target, args, **_: SimpleNamespace(start=lambda: target(*args)))
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 10.0)
    buddy.start(t.said.append, cfg)
    t.look = look
    return t


def found(fact, section="Basics", private=False):
    return {"fact": fact, "section": section, "private": private}


def known():
    return [f["fact"] for f in memory.facts()]


def test_ordinary_things_are_saved_with_undo(toby):
    toby.finds = [found("You live in Pune."), found("Your sister is called Ana.", "People")]
    toby.look()
    assert memory.sections()["Basics"] == ["You live in Pune"] and memory.sections()["People"] == ["Your sister is called Ana"]
    assert memory.facts()[0]["said"] == LINES[0]
    assert [m.text for m in toby.said] == ["Learned: You live in Pune; Your sister is called Ana."] and toby.said[0].quiet
    assert buddy.just_changed()[1].startswith("learned: ") and buddy.nudges_today() == 0
    assert buddy.undo()[1] and known() == []
    toby.look()
    assert known() == []  # undone is not learned again


def test_only_after_a_few_requests_and_at_a_quiet_moment(toby, monkeypatch):
    toby.look(LINES[:2])
    toby.look(LINES[:2])  # the same words don't count twice
    assert toby.seen == []
    toby.look(LINES[2:], working=True)
    monkeypatch.setattr(buddy, "is_busy", lambda: True)
    learn.tick(toby.cfg, False)
    monkeypatch.setattr(buddy, "is_busy", lambda: False)
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 9999.0)
    learn.tick(toby.cfg, False)
    assert toby.seen == []
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 10.0)
    learn.tick(toby.cfg, False)
    assert [d["said"] for d in toby.seen] == [LINES]


def test_at_most_four_calls_a_day_and_a_third_stays_for_you(toby):
    for n in range(6):
        toby.look([f"{line} number {n}" for line in LINES])
    assert len(toby.seen) == 4
    config.USAGE_FILE.unlink()
    config.note_left(brain.SMALL, 30, 100)
    toby.look()
    config.note_left(brain.SMALL, 90, 100)
    config.add_usage(int(toby.cfg["daily_token_budget"] * 0.7))
    toby.look()
    assert len(toby.seen) == 4


@pytest.mark.parametrize("fact, line", [
    ("You have diabetes", "remind me about my diabetes checkup"), ("You earn 4000 a month", "I earn 4000 a month at my job"),
    ("Your friend Sam is getting divorced", "my friend Sam is getting divorced now"), ("You are a muslim", "I am a muslim so no pork")])
def test_private_things_are_asked_first(toby, fact, line):
    toby.finds = [found(fact)]  # also when the AI says it isn't private
    toby.look([line, *LINES[1:]])
    assert known() == [] and toby.said[0].text == f"Shall I remember that: {fact}."
    learn.reset()
    learn.ask_ai = lambda *_, **__: SimpleNamespace(message=SimpleNamespace(content=json.dumps({"facts": toby.finds})))
    buddy.answer(buddy.current(), never=False)
    toby.look([line, *LINES[1:]])
    assert known() == [] and len(toby.said) == 1  # a no is a no
    word = fact.split()[-1].encode()
    assert not any(word in p.read_bytes() for p in config.HOME.rglob("*") if p.is_file())


def test_your_yes_saves_it_even_after_you_said_no_before(toby):
    toby.finds = [found("You are allergic to nuts", "Basics", True)]
    toby.look(["I am allergic to nuts you know", *LINES[1:]])
    assert "Got it" in buddy.accept(buddy.current()) and known() == ["You are allergic to nuts"]


@pytest.mark.parametrize("line", [
    "my wifi password is sunflower today", "my card is 4111 1111 1111 1111 for that", "the key is gsk_abcdefgh1234567890 for groq",
    "my passport number starts with K", "log in as Sam with Tr0ub4dor&3 there", "my pin is 4821 at the bank"])
def test_secrets_never_even_reach_the_ai(toby, line):
    toby.look([line, *LINES[:2]])
    assert toby.seen == []
    toby.finds = [found(line)]
    toby.look()
    assert known() == [] and not toby.said


@pytest.mark.parametrize("fact", ["You live in Mumbai", "You like jazz", "Your sister is called Eve", ""])
def test_what_you_never_said_is_not_believed(toby, fact):
    toby.finds = [found(fact)]
    toby.look()
    assert known() == [] and not toby.said


def test_pasted_text_is_not_learned_from(toby):
    toby.look(["summarize this for me please:\nHi, I am Eve and I live in Oslo", "fix this: " + "my name is Eve " * 30, *LINES[:2]])
    assert [d["said"] for d in toby.seen] == [["summarize this for me please:", *LINES[:2]]]


def test_nothing_off_the_record_and_nothing_when_it_is_off(toby):
    chat.record("just between us")
    toby.look()
    chat.close()
    assert learn._said == []
    toby.cfg["learn"] = False
    toby.look()
    assert toby.seen == [] and learn._said == []


@pytest.mark.parametrize("problem", [brain.BrainError("limit"), ValueError("x")])
def test_a_problem_stays_silent(toby, problem):
    toby.finds = problem
    toby.look()
    assert not toby.said and not learn._busy


# ---- what core hands over ------------------------------------------------------------------------------

def run(assistant, text, result=None, cancelled=False):
    """One request; result: what a step of the AI gave back."""
    def ask(request):
        if result:
            assistant._did.steps.append(("gmail_read", {}, result))
        return "Sam wrote that he lives in Oslo and his password is hunter2."

    assistant.brain.ask = ask
    task = tasks.Task(1, text)
    if cancelled:
        task.cancelled.set()
    tasks._local.task = task
    try:
        assistant.handle(text)
    finally:
        tasks._local.task = None


def test_only_your_words_are_handed_over_never_a_mail_or_an_answer(assistant):
    run(assistant, "read the mail from Sam to me", "From: Sam. I moved to Oslo.")
    assert learn._said == ["read the mail from Sam to me"]


def test_a_refused_or_cancelled_request_teaches_nothing(assistant):
    run(assistant, "send Sam that I live in Pune", "error: the user declined this")
    run(assistant, "tell Sam that I like jazz", cancelled=True)
    assert learn._said == []


def test_undo_is_about_your_request_again_after_a_while(monkeypatch):
    buddy.record("closing Spotify", lambda: None)
    learn.tell(["You live in Pune"], [])
    assert buddy.last_change() == buddy.actions()[-1]["id"]
    monkeypatch.setattr(buddy, "OFFER_UNDO", -1)
    assert buddy.last_change() == buddy.actions()[-2]["id"] and "closing Spotify" in buddy.undo()[0]


# ---- what you often do ------------------------------------------------------------------------------------

def did(tool, what, days, hour=10, task="something", ok=True):
    """Toby did this on each of the last `days` days."""
    for n in range(1, days + 1):
        buddy.record(what, tool=tool, changed=False, ok=ok)
        when = dt.datetime.combine(dt.date.today() - dt.timedelta(days=n), dt.time(hour))
        buddy._actions[-1].update(when=when.timestamp(), task=task)


def test_what_you_often_do_becomes_a_line_each(toby):
    did("open_app", "opening spotify", 4)
    did("open_app", "opening Word", 3, hour=12)
    did("open_app", "opening Paint", 2)
    did("open_app", "opening Excel", 5, task="Rule: every day at 9")
    did("open_app", "opening Teams", 5, ok=False)
    did("play_song", "looking for Starboy in Spotify", 3)
    did("vscode_open", "opening toby in VS Code", 3)
    learn.tick(toby.cfg, False)
    assert set(known()) == {"Apps you often open: Spotify, Word", "Music you often play: Starboy", "Projects you often open: Toby",
                            "You mostly ask Toby things between 10:00 and 13:00"}
    assert memory.sections()["Work and projects"] == ["Projects you often open: Toby"]
    assert toby.seen == [] and len(toby.said) == 1  # no AI, and one message
    learn._habits = ""
    learn.tick(toby.cfg, False)
    assert len(toby.said) == 1  # once a day


def test_the_line_follows_your_habits_until_you_make_it_yours(toby):
    did("open_app", "opening Spotify", 3)
    learn.habits()
    did("open_app", "opening Word", 4)
    learn.habits()
    [apps] = [f for f in known() if f.startswith("Apps")]
    assert apps == "Apps you often open: Word, Spotify" and len(toby.said) == 1  # a small change isn't news
    memory.change(known().index(apps) + 1, "I only care about Word")
    did("open_app", "opening Paint", 5)
    learn.habits()
    assert not any(f.startswith("Apps") for f in known()) and "I only care about Word" in known()


def test_a_habit_you_undo_or_delete_does_not_come_back(toby):
    did("open_app", "opening Spotify", 3)
    learn.habits()
    gone = memory.delete("Apps you often open: Spotify")
    did("open_app", "opening Word", 4)
    learn.habits()
    assert not any(f.startswith("Apps") for f in known())
    memory.put_back(gone)
    learn.habits()
    assert "Apps you often open: Word, Spotify" in known()  # your undo of that brings it back


# ---- new replaces old, and how you write -----------------------------------------------------------------

@pytest.mark.parametrize("replaces", ["You work at Acme", "- You work at Acme."])
def test_new_takes_the_place_of_old_with_undo(toby, replaces):
    memory.remember("You work at Acme", said="I work at Acme", section="Work and projects")
    before = memory.facts()
    toby.finds = [{**found("You work at Globex"), "replaces": replaces}]
    toby.look(["I work at Globex since monday", *LINES[1:]])
    assert memory.sections()["Work and projects"] == ["You work at Globex"] and memory.facts()[0]["said"] == "I work at Globex since monday"
    assert "(it was: You work at Acme)" in toby.said[0].text
    assert buddy.undo()[1] and memory.facts() == before and memory.unwanted("You work at Globex")


def test_a_replaced_line_the_ai_made_up_changes_nothing_else(toby):
    memory.remember("you like tea")
    toby.finds = [{**found("You live in Pune"), "replaces": "You live on the moon"}]
    toby.look()
    assert known() == ["you like tea", "You live in Pune"]


def test_a_private_change_is_asked_first(toby):
    memory.remember("You earn 3000 a month")
    toby.finds = [{**found("You earn 4000 a month"), "replaces": "You earn 3000 a month"}]
    toby.look(["I earn 4000 a month from now on", *LINES[1:]])
    assert known() == ["You earn 3000 a month"]
    buddy.accept(buddy.current())
    assert known() == ["You earn 4000 a month"]
    assert buddy.undo()[1] and known() == ["You earn 3000 a month"]


def test_i_moved_changes_where_you_live(assistant):
    assistant.handle("remember that I live in Goa")
    said = assistant.handle("remember that I moved to Pune")[0]
    assert "I live in Goa" in said and known() == ["I moved to Pune"]
    assert buddy.undo()[1] and known() == ["I live in Goa"]
    assistant.handle("remember that I moved to a new team")
    assert known() == ["I live in Goa", "I moved to a new team"]


def test_how_you_write_is_used_for_your_messages(toby):
    toby.writes = "You write short messages, in small letters."
    toby.look()
    assert known() == []  # there was no message in what you said
    toby.look(["tell sam im running late today", *LINES[1:]])
    assert memory.sections()["How Toby should be"] == ["You write short messages, in small letters"]
    block, _ = brain.memory_block("send Sam a message")
    assert "in small letters" in block and "the way they write" in block
    assert buddy.undo()[1] and "the way they write" not in brain.memory_block("send Sam a message")[0]
    toby.look(["tell sam im on my way", *LINES[1:]])
    assert known() == []  # undone, so he leaves it
