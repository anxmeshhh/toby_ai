"""How do you know that? Where a fact is from, how sure Toby is, and what belongs together."""

import datetime as dt

import pytest

from toby import buddy, history, memory, reminders, sources, tools, work

DAY = dt.date.today()


@pytest.fixture
def known(monkeypatch):
    memory.remember("You live in Pune", said="Remember that I live in Pune")
    memory.remember("You're learning the guitar", said="ugh my guitar lesson was long")
    memory.observe("music", "You listen to jazz while you work", "Habits")


def test_where_he_knows_it_from_and_how_sure(known, assistant):
    said = assistant.handle("How do you know where I live?")[0]
    assert said == "You live in Pune. You told me today: “Remember that I live in Pune”. I'm sure: those are your words."
    assert "in my own words" in assistant.handle("how do you know about my guitar")[0]
    assert "a guess from what you often do" in assistant.handle("how do you know that I like jazz")[0]


def test_that_is_what_he_just_said(known, assistant):
    assistant.brain.ask = lambda text: "It's 31 degrees, as you live in Pune."
    assistant.handle("what should I wear outside")
    assert assistant.handle("how do you know that?")[0].startswith("You live in Pune. You told me today")
    assistant.brain.ask = lambda text: "The moon is 384,000 km away."
    assistant.handle("how far is the moon")
    assistant.brain.ask = lambda text: "From my training."
    assert assistant.handle("how do you know that?")[0] == "From my training."  # not from the memory, so the AI's turn


def test_until_when(monkeypatch):
    past, old = (DAY - dt.timedelta(days=9)).isoformat(), (DAY - dt.timedelta(days=500)).isoformat()
    assert "so it's over" in sources.sure({"fact": "x", "on": past, "added": past})
    assert "may have changed" in sources.sure({"fact": "x", "added": old, "said": "remember that x"})
    monkeypatch.setattr(memory, "facts", lambda: [{"fact": "Your exam is on Friday", "section": "Basics", "on": past, "added": past}])
    assert memory.for_prompt() == f"- Your exam is on Friday (that was for {past}, so it's over)"


def test_everything_about_one_person(assistant, monkeypatch):
    memory.remember("Sam is your brother", said="Sam is my brother")
    monkeypatch.setattr(reminders, "saved", lambda: [{"id": "1", "at": dt.datetime(2030, 3, 5, 9, 0).timestamp(), "text": "call Sam"},
                                                     {"id": "2", "at": 1.0, "text": "the same thing"}])
    monkeypatch.setattr(work, "_all", lambda: {"C:\\x\\band": [{"started": 1e9, "goal": "a demo for Sam", "decided": ["two songs"], "next": "mix it"}]})
    monkeypatch.setattr(tools, "_notes", lambda: ["- 2030-01-01 10:00 Sam likes blue"])
    monkeypatch.setattr(history, "past", lambda: [{"text": "find Sam's address"}, {"text": "samosa recipe"}])
    said = assistant.handle("Tell me everything about Sam")[0].splitlines()
    assert said[0] == "I know: Sam is your brother." and said[1] == "Reminders: 05 Mar 09:00 call Sam."
    assert "goal: a demo for Sam. decided: two songs. next: mix it" in said[2] and "Sam likes blue" in said[3] and said[4:] == ["You asked me: find Sam's address."]


def test_questions_about_the_world_go_to_the_ai(assistant):
    assistant.brain.ask = lambda text: "AI"
    for text in ("what do you know about Mars", "tell me everything about black holes", "how do you know that the earth is round"):
        assert assistant.handle(text)[0] == "AI"


def test_forgetting_also_clears_the_conversations_and_undo_brings_them_back(assistant, monkeypatch):
    kept = [{"text": "You said: gift for Sam\nToby answered: a book", "kind": "chat"}, {"text": "You said: samosa\nToby answered: yum", "kind": "chat"}]
    monkeypatch.setattr(memory, "chats", lambda: list(kept))
    monkeypatch.setattr(memory, "forget_chats", lambda text: kept.remove(next(k for k in kept if k["text"] == text)))
    monkeypatch.setattr(memory, "_index_later", kept.extend)
    memory.remember("Sam is your brother")
    assert assistant.handle("forget Sam")[0] == "Forgotten: Sam is your brother; 1 earlier conversation about it."
    assert [k["text"][10:16] for k in kept] == ["samosa"]
    assert buddy.undo()[1] and len(kept) == 2 and memory.facts()[0]["fact"] == "Sam is your brother"


def test_take_it_with_you(known, assistant, monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path)
    for _ in range(2):
        assert "Saved" in assistant.handle("export your memory")[0]
    first, second = sorted(tmp_path.glob("Toby memory*.md"), key=lambda p: len(p.name))
    text = first.read_text("utf-8")
    assert "- You live in Pune\n  - You told me today" in text and "## Habits" in text and second.name.endswith("(2).md")
