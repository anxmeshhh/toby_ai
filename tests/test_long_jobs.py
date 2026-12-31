"""Long jobs: as many steps as needed, a clear end, and nothing done twice. The AI and what it uses are pretend."""

import json
import threading
import time

import pytest
from test_brain import FakeGroq, answer, limited, make, tool_call  # noqa: F401  (make: a fixture)

from toby import brain, core, plans, tasks, tools


def step(name, **args):
    return answer(calls=[tool_call(name, json.dumps(args))])


@pytest.fixture
def toby(cfg, events, monkeypatch):
    """.posted: what went out. post and look are pretend skills; one more post named "bad" never works."""
    a = core.Assistant(cfg, events)
    a.posted = []

    def post(text):
        if text == "bad":
            raise tools.ToolError("that one is refused")
        a.posted.append(text)
        return "posted"

    text = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}
    base = {**tools.TOOLS["system_status"], "params": text, "describe": lambda a: f"posting {a.get('text', '')}"}
    monkeypatch.setitem(tools.TOOLS, "post", {**base, "fn": post, "risk": "write"})
    monkeypatch.setitem(tools.TOOLS, "look", {**base, "fn": lambda text: f"saw {text}", "risk": "read", "describe": lambda a: "looking"})
    monkeypatch.setattr(core.time, "sleep", lambda s: None)
    return a


def test_a_job_with_twelve_steps_gets_finished(toby):
    script = [step("post", text=str(n)) for n in range(12)]
    script.insert(5, step("post", text="bad"))  # that way doesn't work, so it goes on another way
    toby.brain.client = FakeGroq(*script, answer("All twelve are posted."))
    assert toby.handle("post the numbers up to twelve, one by one, and check each of them") == ("All twelve are posted.", True)
    assert toby.posted == [str(n) for n in range(12)]


def test_a_job_that_gets_nowhere_ends_soon(make):  # noqa: F811
    b = make(*[step("look", text="x") for _ in range(brain.MAX_STEPS)])
    with pytest.raises(brain.BrainError, match="stuck"):
        b.ask("keep looking")
    assert len(b.ran) == brain.STUCK + 1  # the first one was new


def test_after_the_limit_he_says_what_is_done(toby, monkeypatch):
    monkeypatch.setattr(brain, "MAX_STEPS", 3)
    toby.brain.client = FakeGroq(*[step("post", text=str(n)) for n in range(9)])
    said, ok = toby.handle("post the numbers up to nine, one by one, and tell me about it")
    assert not ok and "3 rounds" in said and "Already done: posting 0; posting 1; posting 2." in said and '"do the rest"' in said


def test_do_the_rest_never_posts_twice(toby):
    toby.brain.client = FakeGroq(step("post", text="one"), limited("500"), limited("500"), limited("500"),
                                 step("post", text="one"), step("post", text="two"), limited("500"), limited("500"), limited("500"),
                                 step("post", text="two"), step("post", text="three"), answer("Now all three are posted."))
    said, ok = toby.handle("post one, two and three for me, one after the other please")
    assert not ok and "Already done: posting one." in said
    said, ok = toby.handle("do the rest")  # the AI tries the first one again
    assert not ok and "Already done: posting two." in said
    toby.handle("mute")  # something else in between doesn't matter
    assert toby.handle("okay, go on please") == ("Now all three are posted.", True)
    assert toby.posted == ["one", "two", "three"]
    asked = toby.brain.client.requests[-1]["messages"]
    assert any("Already done, don't repeat: posting one; posting two." in (m.get("content") or "") for m in asked)


def test_the_next_job_may_post_the_same_again(toby):
    toby.brain.client = FakeGroq(step("post", text="one"), limited("500"), limited("500"), limited("500"),
                                 step("post", text="one"), answer("Posted again."))
    toby.handle("post one and tell me something about it please")
    toby.handle("please post one once more, I really want it there twice")
    assert toby.posted == ["one", "one"]


def test_he_says_what_is_left_of_the_plan(toby, monkeypatch):
    task = tasks.Task(1, "x")
    task.plan = plans.Plan([plans.Step("post", {"text": "a"}, "posting a", [], "done"), plans.Step("post", {"text": "b"}, "posting b", [])])
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    toby._did.done = ["posting a"]
    assert "Already done: posting a. Still to do: posting b." in toby._stopped(core.BrainError("Groq is away."), "post a and b")[0]


def test_old_results_get_short_and_the_newest_stays_whole():
    long = "first" + "x" * 5000 + "last"
    convo = [{"role": "user", "content": "do it"}]
    for n in range(5):
        convo += [{"role": "assistant", "content": "", "tool_calls": [
            {"id": str(n), "type": "function", "function": {"name": "type_into", "arguments": json.dumps({"window": "notes", "text": long})}}]},
            {"role": "tool", "tool_call_id": str(n), "content": long}]
    before = json.dumps(convo)
    sent = brain._fit(convo)
    assert json.dumps(convo) == before  # the conversation itself keeps everything
    assert sent[-1]["content"] == long and json.loads(sent[-2]["tool_calls"][0]["function"]["arguments"])["text"] == long
    assert "first" in sent[2]["content"] and "last" in sent[2]["content"] and len(sent[2]["content"]) < 500 and sent[0] == convo[0]
    first = json.loads(sent[1]["tool_calls"][0]["function"]["arguments"])
    assert first["window"] == "notes" and len(first["text"]) < 400
    assert brain._fit(convo[:3]) == convo[:3]  # there's room for that


def test_halfway_he_waits_a_minute_and_stop_ends_the_wait(make, monkeypatch, events):  # noqa: F811
    b = make()
    waits = {"m": (60.0, True)}
    with pytest.raises(brain.GroqAway):  # nothing is done yet: he says so at once
        b._hold_on(waits, False)
    b._mine.working = True
    task = tasks.Task(1, "x")
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    threading.Timer(0.1, task.cancelled.set).start()
    start = time.monotonic()
    with pytest.raises(brain.BrainError, match="Cancelled"):  # and Groq isn't asked again
        b._hold_on(waits, False)
    assert time.monotonic() - start < 5
    with pytest.raises(brain.GroqAway):
        b._hold_on({"m": (400.0, True)}, False)


@pytest.mark.parametrize("text, wanted", [("do the rest", True), ("ok, finish it", True), ("continue please", True), ("carry on with it", True),
                                          ("do what's left", True), ("continue the music", False), ("go on youtube", False), ("the rest", False)])
def test_what_means_the_rest(text, wanted):
    assert bool(core.REST.fullmatch(text)) == wanted
