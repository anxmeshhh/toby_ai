"""A chat and a job at the same time: what belongs to the job that's going, what is a new one, and what is only talk."""

import threading
import time

import pytest

from toby import buddy, chat, orchestrator, plans, tasks


@pytest.fixture
def one(monkeypatch):
    """One job is going: a presentation about the moon."""
    hold = threading.Event()
    r = tasks.Runner(lambda text: (hold.wait(5) and "done", True), lambda task: None)
    r.submit("make a ppt about the moon")
    yield r
    for t in r.active():
        r.cancel(t.id)
    hold.set()


@pytest.mark.parametrize("text", [
    "and a table at the end", "with a table at the end too", "oh and in Hindi", "one more thing: add a summary", "can you also add a summary?",
    "wait, use blue instead", "not too long please", "5 slides are enough", "use the blue one", "the title should be Moon",
    "aur ek table bhi daal do", "could you make it 5 slides", "please also mention the deadline", "also open it when you're done"])
def test_this_belongs_to_the_job(one, text):
    kind, said = orchestrator.route(text, one)
    assert kind == "redirect" and "task 1" in said and one.tasks[0].inbox


@pytest.mark.parametrize("text", [
    "also make a ppt about space", "and then open spotify", "and tell me a joke", "also remind me at 5 to call mom", "and message Alex that it's coming",
    "also what's the weather", "and in mumbai?", "can you also open spotify?", "how are you", "haha nice", "i had a bad day", "ok", "thanks",
    "what do you think about mars?", "use the internet to find a recipe?", "forget that"])
def test_this_is_something_new(one, text):
    assert orchestrator.route(text, one) == ("new", None) and not one.tasks[0].inbox


def test_half_a_sentence_is_only_about_what_you_asked_last(one):
    one.submit("what's the weather in delhi").status = "done"
    assert orchestrator.route("and the one in mumbai", one)[0] == "new"  # not a wish for the presentation


def test_are_you_done_yet(one):
    task = one.tasks[0]
    task.steps = [["finding pictures", True, ""], ["writing the slides", None, ""]]
    task.plan = plans.Plan([plans.Step("x", {}, "saving", [])])
    for text in ("are you done yet?", "how long will it take", "is it ready?", "ho gaya kya"):
        kind, said = orchestrator.route(text, one)
        assert kind == "status" and said.endswith("Task 1: 1 step done, now writing the slides, 1 to go.")
    one.cancel(1)
    assert orchestrator.route("is it ready?", tasks.Runner(None, None))[0] == "new"


def test_never_mind_stops_it_but_not_when_he_just_asked_you(one, monkeypatch):
    monkeypatch.setattr(buddy, "question_open", lambda: True)
    assert orchestrator.route("never mind", one)[0] == "new" and not one.tasks[0].cancelled.is_set()
    monkeypatch.setattr(buddy, "question_open", lambda: False)
    assert orchestrator.route("oh never mind", one)[0] == "cancel" and one.tasks[0].cancelled.is_set()


@pytest.mark.parametrize("text, talk", [
    ("how are you?", True), ("haha that's a good one", True), ("I'm so tired today", True), ("tell me a joke", True), ("Thanks, Toby!", True),
    ("What do you think about Mars?", True), ("i'm tired, open spotify", False), ("open spotify", False), ("that's wrong, send it again", False),
    ("what's the weather", False)])
def test_what_is_only_talk(text, talk):
    assert chat.is_talk(text) == talk


def test_a_chat_doesnt_wait_behind_three_long_jobs():
    hold, answered = threading.Event(), []

    def work(text):
        tasks.need_ai()
        if text.startswith("job"):
            hold.wait(10)
        else:
            answered.append(text)
        return "done", True
    r = tasks.Runner(work, lambda task: None, ahead=True)
    try:
        for n in range(tasks.MAX_PARALLEL):
            r.submit(f"job {n}")
        r.submit("find me a long article")
        r.submit("i had a really bad day")
        end = time.monotonic() + 5
        while "i had a really bad day" not in answered and time.monotonic() < end:
            time.sleep(0.01)
        assert answered == ["i had a really bad day"]  # the other one still waits its turn
    finally:
        hold.set()
        for t in r.active():
            r.cancel(t.id)
