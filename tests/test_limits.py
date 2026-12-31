"""What a task costs, and stopping it at a limit."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import time
from types import SimpleNamespace as NS

import pytest
from test_overlay import hud_ov, ov  # noqa: F401  (fixtures)

from toby import details, hud, limits, tasks


@pytest.fixture
def task(monkeypatch):
    t = tasks.Task(1, "x", status="running", started=time.time())
    monkeypatch.setattr(tasks._local, "task", t, raising=False)
    return t


@pytest.fixture
def clock(monkeypatch):
    """clock[0] is the time, for limits."""
    now = [time.time()]
    monkeypatch.setattr(limits, "time", NS(time=lambda: now[0]))
    return now


def test_only_tobys_own_time_counts(task, clock, assistant, events, monkeypatch):
    def slowly(question):
        clock[0] += 500  # you were getting coffee
        assert limits.worked(task) == pytest.approx(20)  # the card's clock stands still too
        return True

    monkeypatch.setattr(events, "confirm", slowly)
    clock[0] = task.started + 20
    assistant.run_tool("close_app", {"name": "spotify"})
    assert limits.worked(task) == pytest.approx(20)
    task.finished = task.started + 530
    clock[0] += 9999
    assert limits.worked(task) == pytest.approx(30)
    assert limits.worked(tasks.Task(2, "queued")) == 0


def test_ai_usage_is_counted_for_the_task_that_asked(task, cfg, events):
    from toby import brain

    b = brain.Brain(cfg, None, events)
    choice = NS(message=NS(content="hi", tool_calls=None), finish_reason="stop")
    b._call = lambda *a, **k: NS(usage=NS(total_tokens=120), choices=[choice])
    b.ask("hello")
    b.aside("x", {}, 10)
    assert task.tokens == 240
    limits.count(None, 5)  # outside a task: only the daily count


@pytest.mark.parametrize("said, left, seconds, tokens", [
    ("Find me a flight, give up after 10 minutes.", "Find me a flight", 600, 0),
    ("give up after half an hour and find Sam's mail", "find Sam's mail", 1800, 0),
    ("sort my notes and spend at most 5 min on it", "sort my notes", 300, 0),
    ("sum up my mail, use at most 5,000 tokens", "sum up my mail", 0, 5000),
    ("sum up my mail; use no more than 5k tokens, give up after two minutes", "sum up my mail", 120, 5000),
    ("give up after 1.5 hours", "", 5400, 0)])
def test_limits_in_a_request(said, left, seconds, tokens):
    t = tasks.Task(1, said)
    assert limits.take(t, said).rstrip(".") == left and (t.max_seconds, t.max_tokens) == (seconds, tokens)


@pytest.mark.parametrize("said", ["play lofi and stop after 10 minutes", "set a 10 minute timer", "why do people give up?",
                                  "remind me to take at least 5 minutes", "what are 5000 tokens?"])
def test_these_are_no_limits(said):
    t = tasks.Task(1, said)
    assert limits.take(t, said) == said and not t.max_seconds and not t.max_tokens


def ai(assistant, monkeypatch, calls):
    """An AI that keeps opening things; each answer costs 1,000 tokens."""
    def call(model, messages, **k):
        calls.append(1)
        tool = NS(id="1", type="function", function=NS(name="open_app", arguments='{"name": "spotify"}'))
        return NS(usage=NS(total_tokens=1000), choices=[NS(message=NS(content="", tool_calls=[tool]), finish_reason="tool_calls")])

    monkeypatch.setattr(assistant.brain, "_call", call)
    monkeypatch.delitem(assistant.brain.__dict__, "ask")


def test_it_really_stops(task, clock, assistant, monkeypatch):
    calls = []
    ai(assistant, monkeypatch, calls)
    task.steps.append(["opening Spotify", True, ""])
    said, ok = assistant.handle("arrange my whole desk somehow, use at most 2k tokens")
    assert not ok and said == "I gave up after 2,000 tokens, as you asked. Done so far: opening Spotify." and len(calls) == 2
    task.max_tokens, task.steps = 0, []
    monkeypatch.setattr(assistant.brain, "_call", lambda *a, **k: clock.__setitem__(0, clock[0] + 700))
    clock[0] += 700
    said, ok = assistant.handle("arrange my whole desk somehow, give up after 10 minutes")
    assert not ok and said == "I gave up after 10 minutes, as you asked. Nothing is done yet."


def test_a_limit_for_the_task_that_is_going(task, assistant, events):
    other = tasks.Task(4, "find a flight", status="running", started=time.time())
    events.runner = NS(active=lambda: [other, task])
    assert assistant.handle("give up after 10 minutes") == ("Okay, task 4 gets 10 minutes.", True)
    assert other.max_seconds == 600 and not task.max_seconds
    events.runner = NS(active=lambda: [task])
    assert assistant.handle("give up after 10 minutes")[0] == "Nothing else is running."


def test_a_limit_as_a_change_to_a_task(task, assistant):
    task.inbox.append("use at most 500 tokens")
    assert assistant.run_tool("open_app", {"name": "spotify"}).startswith(tasks.CHANGED) and task.max_tokens == 500


def test_a_change_at_the_last_moment_counts_too(assistant, monkeypatch):
    done = []

    def work(text):
        mine = tasks.current()
        mine.tokens = 600
        details.ok_rest(mine, "desktop_doc")
        runner.redirect(1, "use at most 500 tokens")  # while the answer is being written
        return "Sent to Kim.", True

    monkeypatch.setattr(assistant.brain, "ask", lambda text: limits.check(tasks.current()) or "it went on")
    runner = tasks.Runner(work, done.append, again=assistant.go_on)
    runner.submit("mail Kim")
    end = time.time() + 5
    while not done and time.time() < end:
        time.sleep(0.01)
    assert done[0].reply.startswith("Sent to Kim.") and "I gave up after 600 tokens" in done[0].reply
    assert done[0].max_tokens == 500 and not done[0].allowed


def test_the_card_shows_what_it_costs(hud_ov, clock):
    t = tasks.Task(3, "find a flight", status="running", started=clock[0], tokens=1234)
    hud_ov.runner.tasks.append(t)
    clock[0] += 130
    h = hud_ov.hud
    h.set_page("tasks")

    def seen():
        h._frame()
        return {h.c.itemcget(i, "text"): h.c.itemcget(i, "fill") for i in h.c.find_all() if h.c.type(i) == "text"}

    assert "2m · 1.2K tokens" in seen()
    t.max_seconds, t.max_tokens = 600, 1500
    assert seen()["2m of 10m · 1.2K of 1.5K tokens"] == hud.AMBER  # nearly there
    t.status, t.finished, t.max_tokens = "done", clock[0], 0
    clock[0] += 999
    assert "2m of 10m · 1.2K tokens" in seen()  # it stops counting when it's finished
