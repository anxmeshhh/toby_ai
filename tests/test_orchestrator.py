"""The orchestrator: which messages steer a running task, which are new, and never guessing."""

import json
import threading
import time
from types import SimpleNamespace

import pytest
from test_overlay import hud_ov, ov, submit, texts, wait_until  # noqa: F401  (hud_ov and ov are fixtures)

from toby import buddy, driving, hud, hud_pages, orchestrator, tasks, tools
from toby.orchestrator import route


@pytest.fixture
def runner():
    """1 mail and 2 notes running, 3 weather queued. Their work waits until the test ends."""
    gate = threading.Event()
    r = tasks.Runner(lambda text: (gate.wait(60), ("ok", True))[1], lambda t: None)
    tasks_max, tasks.MAX_PARALLEL = tasks.MAX_PARALLEL, 2
    for text in ("Read my mail and reply to them", "Write a document about foxes", "check the weather"):
        r.submit(text)
    yield r
    tasks.MAX_PARALLEL = tasks_max
    for t in r.tasks:
        t.resume.set()
    gate.set()


@pytest.fixture
def idle():
    return tasks.Runner(lambda text: ("ok", True), lambda t: None)


@pytest.mark.parametrize("text", ["what are you working on?", "Hey Toby, what are you doing right now", "status",
                                  "what's running", "What’s running?", "show my tasks", "task 2: status"])
def test_status_comes_from_the_task_table(runner, text):
    runner.tasks[1].status = "waiting"
    assert route(text, runner) == ("status", "Working on task 1, Read my mail and reply to them. "
                                   "Needs your OK: task 2, Write a document about foxes. "
                                   "Queued: task 3, check the weather.")


def test_status_when_idle_paused_and_cancelled(runner, idle):
    assert route("what are you working on", idle) == ("status", "Nothing running right now.")
    runner.pause(1)
    runner.cancel(2)  # still winding down, but no longer something Toby is working on
    assert route("status", runner)[1] == ("Working on task 3, check the weather. "  # it got the free place
                                          "Paused: task 1, Read my mail and reply to them.")


@pytest.mark.parametrize("text, task_id", [
    ("cancel task 2", 2), ("stop 2", 2), ("Stop #2.", 2), ("cancel task two please", 2), ("cancel the mail one", 1),
    ("stop the email task", 1), ("abort the one about foxes", 2), ("cancel the doc one", 2), ("stop the weather", 3)])
def test_cancel(runner, text, task_id):
    kind, reply = route(text, runner)
    assert kind == "cancel" and reply.startswith(f"Cancelled task {task_id},")
    assert [t.id for t in runner.tasks if t.cancelled.is_set()] == [task_id]


@pytest.mark.parametrize("text", ["wait stop", "wait, stop it", "no, cancel it now", "oh no stop"])
def test_stop_after_a_wait_or_a_no(runner, text):
    runner.cancel(2)
    runner.cancel(3)
    assert route(text, runner)[0] == "cancel" and runner.get(1).cancelled.is_set()


@pytest.mark.parametrize("text, task_id", [("stop the first one", 1), ("cancel first one", 1), ("cancel the second task", 2),
                                           ("wait, stop the third one", 3)])
def test_the_first_one_is_the_first_in_the_list(runner, text, task_id):
    assert route(text, runner)[1].startswith(f"Cancelled task {task_id},")
    assert [t.id for t in runner.tasks if t.cancelled.is_set()] == [task_id]


def test_the_second_one_counts_in_what_toby_just_named(runner):
    runner.submit("delete old mail")
    assert route("cancel the mail one", runner)[0] == "ask"  # task 1 or task 4?
    assert route("cancel the second one", runner)[1].startswith("Cancelled task 4,")
    assert route("cancel the second one", runner)[1].startswith("Cancelled task 2,")  # that question is over
    assert route("cancel the third one", runner)[0] == "ask"  # only two are left


def test_a_task_about_the_first_of_something_is_meant_by_that_word(runner):
    runner.submit("read the first chapter")
    assert route("cancel the first one", runner)[1].startswith("Cancelled task 4,")


def test_stop_everything(runner, idle):
    assert route("stop everything", runner)[0] == "cancel"
    assert all(t.cancelled.is_set() for t in runner.tasks)
    assert route("cancel all tasks", idle) == ("cancel", "Nothing running right now.")


@pytest.mark.parametrize("text, held", [
    ("pause everything except the mail one", [2, 3]), ("hold all but task 2", [1, 3]),
    ("pause all my tasks except for 1 and 3 please", [2])])
def test_everything_except(runner, text, held):
    assert route(text, runner)[0] == "pause"
    assert [t.id for t in runner.tasks if not t.resume.is_set()] == held


def test_everything_except_never_guesses(runner):
    assert route("cancel everything except the banana one", runner)[0] == "ask"
    assert route("stop everything except the music", runner) == ("new", None)
    assert route("cancel all but task 9", runner)[1].startswith("Task 9 isn't running")
    assert not any(t.cancelled.is_set() for t in runner.tasks)
    assert route("pause all but 1, 2 and 3", runner)[1] == "There's nothing else to pause."


def test_pause_and_resume(runner):
    assert route("pause task 3", runner)[1].startswith("Paused task 3")
    assert runner.get(3).status == "paused"
    assert route("hold the mail one", runner)[1].startswith("Paused task 1")
    assert route("pause 1", runner)[1] == "That's already paused."
    assert route("continue the mail one", runner)[1].startswith("Carrying on with task 1")
    assert route("resume", runner)[1].startswith("Carrying on with task 3")  # the only paused one
    assert route("resume 2", runner)[1] == "That isn't paused."


@pytest.mark.parametrize("text, note", [
    ("task 1: don't answer them, just summarise for Sam.", "don't answer them, just summarise for Sam"),
    ("for the mail one, don't reply to Sam", "don't reply to Sam"),
    ("Task one don't answer them", "don't answer them")])
def test_redirect_keeps_the_note_as_written(runner, text, note):
    kind, reply = route(text, runner)
    assert kind == "redirect" and "task 1" in reply
    assert runner.get(1).inbox == [note]


@pytest.mark.parametrize("note, kind", [
    ("also CC Sam", "add"), ("CC Sam too", "add"), ("add a table", "add"), ("And also Kim.", "add"),
    ("skip the PDF", "drop"), ("actually, don't send it", "drop"), ("leave out the prices", "drop"),
    ("make it blue", "change"), ("skip the PDF, send a link instead", "change"), ("use the May one", "change"),
    ("don't answer them, just summarise", "change"), ("actually send it to Kim", "change")])
def test_a_change_adds_drops_or_corrects(runner, note, kind):
    route(f"task 1: {note}", runner)
    assert [(c["kind"], c["seen"]) for c in runner.get(1).changes] == [(kind, False)]


ASIDES = [("Also CC Sam.", "add"), ("hey Toby, also cc sam", "add"), ("cc Kim too", "add"), ("also send it to Kim", "add"),
          ("add a table as well", "add"), ("actually skip the PDF", "drop"), ("skip the PDF", "drop"),
          ("oh wait, don't attach the photos", "drop"), ("Actually, make it shorter", "change"),
          ("no wait, use the May report", "change"), ("send it to Kim instead", "change"),
          ("make it shorter", "change"), ("make it 200 words", "change"), ("keep it short", "change"),
          ("change it to snow", "change"), ("add a table also", "add"), ("also open it", "add"),
          ("also tell them I'm out on Friday", "add"), ("no wait, open the May one", "change"),
          ("also send them a message that I'm out", "add"), ("also open the report when it is done", "add"), ("actually open the May report instead", "change")]


@pytest.mark.parametrize("text, kind", ASIDES)
def test_a_change_without_naming_the_task(runner, text, kind):
    runner.cancel(2)
    runner.cancel(3)
    assert route(text, runner)[0] == "redirect"
    change, = runner.get(1).changes
    assert change["kind"] == kind and change["note"] in text


@pytest.mark.parametrize("text, kind", ASIDES)
def test_with_several_tasks_it_asks_which(runner, idle, text, kind):
    said, reply = route(text, runner)
    assert said == "ask" and "task 1," in reply and "task 2," in reply and "task 1: " in reply
    assert not any(t.changes for t in runner.tasks)
    assert route(text, idle) == ("new", None)  # nothing is going: it's about what you said before


@pytest.mark.parametrize("text", ["also open spotify", "also, what's the weather?", "actually, how are you", "skip this song",
                                  "also remind me at 5", "play jazz instead", "do that too?", "add milk to my list",
                                  "also message mom that I'll be late", "also remind me that I have a call at 5",
                                  "Also send Sam a message that it's raining", "also tell Alex that the exam is on Monday",
                                  "also find my resume and open it", "actually open chrome", "actually play Halo",
                                  "add a reminder for 5 pm too", "make it louder", "make it a bit brighter", "make it full screen",
                                  "keep it up"])
def test_a_separate_request_stays_separate(runner, text):
    runner.cancel(2)
    runner.cancel(3)
    assert route(text, runner) == ("new", None) and not runner.get(1).changes


def test_a_rule_that_runs_is_not_changed(runner):
    for t in runner.tasks:
        t.work = lambda _: ("", True)
    assert route("also cc sam", runner) == ("new", None)


def test_a_command_as_the_note_is_the_command(runner):
    assert route("task 2: stop", runner)[0] == "cancel"
    assert runner.get(2).cancelled.is_set() and not runner.get(2).inbox


def test_priority(runner):
    runner.submit("find my resume")
    for text, task_id in (("task 4 is urgent", 4), ("do task 3 first", 3), ("do the resume one first", 4)):
        assert route(text, runner)[0] == "priority"
        assert max(runner.tasks, key=lambda t: t.priority).id == task_id
    assert route("do task 1 first", runner)[1].startswith("Already on it")


def test_first_wakes_a_paused_task(runner):
    runner.submit("find my resume")
    runner.pause(1)
    runner.pause(4)
    assert route("do task 4 first", runner)[1].startswith("I'll do this one next: task 4")
    assert runner.get(4).status == "queued" and runner.line()[0].id == 4
    assert route("task 1 is urgent", runner)[1].startswith("Carrying on with task 1")
    assert runner.get(1).resume.is_set()


@pytest.mark.parametrize("text, order", [
    ("do task 5 before task 3", [5, 3, 4]), ("put the resume one ahead of the weather one", [4, 3, 5]),
    ("move task 3 after task 4", [4, 3, 5]), ("do the weather one last", [4, 5, 3]), ("move 3 to the end", [4, 5, 3]),
    ("do 5 after 3", [3, 5, 4])])
def test_reorder_what_is_waiting(runner, text, order):
    runner.submit("find my resume")
    runner.submit("make a poster")
    kind, reply = route(text, runner)
    assert kind in ("before", "after", "last") and reply.startswith("Okay, task")
    runner.submit("a later request")
    assert [t.id for t in runner.line()] == [*order, 6]  # new requests still go to the back


def test_reorder_says_so_when_it_cannot(runner):
    assert "has already started" in route("do task 3 before task 1", runner)[1]
    assert "has already started" in route("do task 2 last", runner)[1]
    assert route("do task 3 before task 3", runner)[1] == "That's the same task."
    assert route("do task 3 before task 9", runner)[1].startswith("Task 9 isn't running.")
    assert route("do task 3 before the holiday one", runner)[0] == "ask"
    assert [t.priority for t in runner.tasks] == [0, 0, 0]


@pytest.mark.parametrize("text", ["cancel it", "stop", "cancel the banana one", "the holiday one: skip it",
                                  "pause the last one"])
def test_unclear_asks_and_changes_nothing(runner, text):
    kind, reply = route(text, runner)
    assert kind == "ask" and all(f"task {i}," in reply for i in (1, 2, 3))
    assert not any(t.cancelled.is_set() or t.inbox or not t.resume.is_set() for t in runner.tasks)


def test_two_matches_ask_between_those_two(runner):
    runner.submit("delete old mail")
    kind, reply = route("cancel the mail one", runner)
    assert kind == "ask" and "task 1," in reply and "task 4," in reply and "task 2," not in reply


def test_finished_or_unknown_numbers(runner, idle):
    done = idle.submit("a")
    while done.active:
        time.sleep(0.01)
    assert route("cancel task 1", idle) == ("cancel", "Task 1 isn't running.")
    assert route("task 9: use blue", runner)[1].startswith("Task 9 isn't running.")


@pytest.mark.parametrize("text", [
    "open spotify", "hello", "what's up", "pause the music", "resume the song", "stop the timer", "hold on",
    "cancel my mail subscription", "continue the story", "do my homework first", "do my homework last", "put the vase before the lamp", "stop 5 alarms",
    "summarise today's mail into a doc", "how's my battery", "remember that task lists help me", "system status"])
def test_everything_else_is_a_new_task(runner, idle, text):
    assert route(text, runner) == ("new", None)
    assert route(text, idle) == ("new", None)


# ---- "undo that step" -----------------------------------------------------------------


@pytest.fixture
def changed(runner, tmp_path, monkeypatch):
    """Task 1 made two changes, task 2 none. Returns what was undone."""
    monkeypatch.setattr(buddy, "ACTIONS_FILE", tmp_path / "actions.json")
    monkeypatch.setattr(buddy, "_actions", None)
    monkeypatch.setattr(buddy, "_undos", {})
    back = []
    tasks._local.task = runner.get(1)
    buddy.record("creating 'Notes'", lambda: back.append("notes"))
    buddy.record("creating 'Summary'", lambda: back.append("summary"))
    tasks._local.task = None
    buddy.record("setting a timer", lambda: back.append("timer"))  # later, but not the task's
    return back


@pytest.mark.parametrize("text", ["undo that step", "Oops, undo the last step of task 1", "task 1: undo that",
                                  "undo the last step of the mail one"])
def test_undo_that_step(runner, changed, text):
    kind, reply = route(text, runner)
    assert reply is None and buddy.undo(kind[5:]) == ("Undone: creating 'Summary'.", True)
    orchestrator.undone(kind[5:], "creating 'Summary'", runner)
    assert changed == ["summary"]
    assert "creating 'Summary'" in runner.get(1).inbox[0] and runner.get(1).changes[0]["kind"] == "drop"
    assert not runner.get(2).inbox  # only the task that did it hears about it
    buddy.undo(route("undo that step", runner)[0][5:])
    assert changed == ["summary", "notes"]  # then the one before
    assert route("undo that step", runner)[0] == "ask"  # none left: which task do you mean?


def test_undo_a_step_of_a_task_that_changed_nothing(runner, idle, changed):
    assert route("undo the last step of task 2", runner) == (
        "undo", "There's nothing to undo in task 2, Write a document about foxes.")
    assert route("undo that step", idle) == ("undo", None)  # no task: the last change
    assert route("undo that", runner) == ("undo", None) and changed == []


# ---- through the bar ------------------------------------------------------------------


@pytest.fixture
def busy(ov, monkeypatch):  # noqa: F811
    """The bar with one task running until its gate opens; the AI must not be called again."""
    gate, calls = threading.Event(), []

    def ask(text):
        calls.append(text)
        gate.wait(60)
        return "All done."

    monkeypatch.setattr(ov.assistant.brain, "ask", ask)
    submit(ov, "read my mail")
    assert wait_until(ov, lambda: calls)
    ov.calls = calls
    yield ov
    gate.set()


def test_stop_means_the_typing_you_see(ov, monkeypatch):  # noqa: F811
    """With two tasks it used to ask which one, while Toby went on typing."""
    jobs = [tasks.Task(1, "write in notepad", status="running"), tasks.Task(2, "read my mail", status="running")]
    monkeypatch.setattr(ov.runner, "tasks", jobs)
    assert route("stop", ov.runner)[0] == "ask"
    monkeypatch.setattr(tasks._local, "task", jobs[0], raising=False)
    with driving.hands("typing"):
        assert route("cancel", ov.runner)[0] == "ask"
        assert route("stop", ov.runner) == ("cancel", "Stopped.")
    assert jobs[0].cancelled.is_set() and not jobs[1].cancelled.is_set()


def test_undo_tells_the_running_task(busy, changed):
    busy.runner.get(1).did.append(buddy.last_change())
    submit(busy, "undo that")
    assert wait_until(busy, lambda: changed == ["timer"] and busy.runner.get(1).changes)
    assert "setting a timer" in busy.runner.get(1).changes[0]["note"]
    assert wait_until(busy, lambda: busy.spoken == ["Undone: setting a timer."])


@pytest.mark.parametrize("size", [(1920, 1080), (1536, 864)])
def test_steering_on_the_tasks_page(runner, hud_ov, monkeypatch, size):  # noqa: F811
    monkeypatch.setattr(hud_ov, "runner", runner)
    runner.submit("find my resume")
    h, clicks = hud_ov.hud, {}
    monkeypatch.setattr(h, "_bind_once", clicks.__setitem__)

    def draw():
        clicks.clear()
        h.page, h.size = "tasks", (*size, False, "tasks")
        h.c.delete("all")
        h._static(*size)
        hud_pages.live_tasks(h, 0)
        return [h.c.itemcget(i, "text") for i in h.c.find_withtag("live") if h.c.type(i) == "text"]

    before = draw()
    assert "steer_RESUME ALL" not in clicks and "steer_first:3" not in clicks  # 3 is first already
    clicks["steer_first:4"]()
    assert [t.id for t in runner.line()] == [4, 3]
    shown = draw()
    assert shown.index("find my resume") < shown.index("check the weather")  # listed in the order they'll start
    clicks["steer_PAUSE:1"]()
    draw()
    assert not runner.get(1).resume.is_set()
    pausing = next(h.c.bbox(i) for i in h.c.find_withtag("live") if h.c.type(i) == "text" and h.c.itemcget(i, "text") == hud.spaced("PAUSING"))
    assert h.c.bbox("steer_STOP:1")[2] < pausing[0]
    clicks["steer_RESUME:1"]()
    assert runner.get(1).resume.is_set()
    clicks["steer_PAUSE ALL"]()
    assert not any(t.resume.is_set() for t in runner.tasks)
    draw()
    assert "steer_PAUSE ALL" not in clicks
    clicks["steer_RESUME ALL"]()
    assert all(t.resume.is_set() for t in runner.tasks)
    assert "also CC Sam" not in before
    for note in ("too old to show", "also CC Sam", "skip the PDF", "use the May report " * 9):
        route(f"task 1: {note}", runner)
    shown = draw()
    assert "also CC Sam" in shown and "skip the PDF" in shown and "too old to show" not in shown
    assert [shown[shown.index(n) - 1] for n in ("also CC Sam", "skip the PDF")] == ["+", "–"]
    runner.get(2).status = "waiting"  # for your OK: nothing to pause, but you can stop it
    draw()
    assert "steer_STOP:2" in clicks and "steer_PAUSE:2" not in clicks
    x1, y1, x2, y2 = h.pbox["board"]
    for tag in ("steer_PAUSE ALL", "steer_PAUSE:1", "steer_STOP:1", "steer_STOP:2"):
        box = h.c.bbox(tag)
        assert x1 < box[0] and box[2] < x2 and y1 < box[1] and box[3] <= y2, (tag, box)
    clicks["steer_STOP:2"]()
    assert runner.get(2).cancelled.is_set() and hud.spaced("STOPPING") in draw() and "steer_STOP:2" not in clicks


def test_steering_through_the_bar_makes_no_task_and_no_ai_call(busy):
    stopped = []
    busy.voice = type("V", (), {"stop": lambda self: stopped.append(1)})()
    submit(busy, "what are you working on?")
    assert wait_until(busy, lambda: busy.typing is None)
    assert "Working on task 1, read my mail." in texts(busy) and busy.spoken == ["Working on task 1, read my mail."]
    busy._on_heard("Cancel task 1.")  # by voice
    assert busy.runner.tasks[0].cancelled.is_set() and stopped == [1, 1]
    assert len(busy.runner.tasks) == 1 and busy.calls == ["read my mail"]


@pytest.mark.parametrize("words, told", [("cancel task 1", "cancelled"), ("task 1: skip that", "skip that")])
def test_steering_a_task_that_is_asking_never_allows_it(ov, monkeypatch, words, told):  # noqa: F811
    ran, heard = [], []
    monkeypatch.setitem(tools.TOOLS["run_command"], "fn", lambda command: ran.append(command))

    def ask(text):
        heard.append(ov.assistant.run_tool("run_command", {"command": "dir"}))
        return "ok"

    monkeypatch.setattr(ov.assistant.brain, "ask", ask)
    submit(ov, "list my files")
    assert wait_until(ov, lambda: ov.pending_confirm)
    submit(ov, words)  # the Enter key also means Allow, but not when you typed something
    assert wait_until(ov, lambda: heard and not ov.pending_confirm)
    assert not ran and told in heard[0]


def test_stop_cuts_speech_even_when_something_new_is_said_at_once(monkeypatch):
    import comtypes.client

    from toby.voice import SVSF_PURGE, Voice

    said, purged, speaking = [], [], threading.Event()

    class Speech:
        Rate = 0
        Voice = type("T", (), {"GetDescription": lambda self: "Fake"})()

        def GetVoices(self):
            return type("Tokens", (), {"Count": 0})()

        def Speak(self, text, flags):
            if flags & SVSF_PURGE:
                purged.append(said[-1])
            else:
                said.append(text)
                speaking.set()

        def WaitUntilDone(self, ms):
            time.sleep(0.01)
            return said[-1] != "long story"  # never finishes by itself

    monkeypatch.setattr(comtypes.client, "CreateObject", lambda name: Speech())
    v = Voice()
    v.say("long story")
    assert speaking.wait(3)
    v.say("queued")
    v.stop()
    v.say("Cancelled.")
    v.wait()
    v.close()
    assert said == ["long story", "Cancelled."] and purged == ["long story"]


# ---- the plan's example, end to end: real brain loop, scripted AI, fake tools ---------


def test_the_mail_example(ov, monkeypatch, pc):  # noqa: F811
    done, sent, together = [], [], threading.Barrier(3)  # B's and C's tools meet the test here, while A runs
    fetched, change_made = threading.Event(), threading.Event()
    monkeypatch.setattr(tools, "TOOLS", dict(tools.TOOLS))  # the stand-ins below vanish after the test

    @tools.tool("Read mail", risk="read")
    def fake_read_mail():
        done.append("read")
        return "Sam: lunch? Ann: invoice?"

    @tools.tool("Reply to a mail", {"to": {"type": "string"}}, ["to"], risk="read")
    def fake_reply(to):
        sent.append(to)
        return "sent"

    @tools.tool("Write a doc", {"text": {"type": "string"}}, ["text"], risk="read")
    def fake_make_doc(text):
        together.wait(5)
        done.append("doc")
        return "saved"

    @tools.tool("Open VS Code", {"path": {"type": "string"}}, ["path"], risk="read")
    def fake_vscode(path):
        together.wait(5)
        done.append(f"code {path}")
        return "opened"

    def say(content="", *calls):
        return SimpleNamespace(content=content, tool_calls=[
            SimpleNamespace(id=f"c{i}", function=SimpleNamespace(name=name, arguments=json.dumps(args)))
            for i, (name, args) in enumerate(calls)])

    asked, told = [], []

    def complete(convo):
        start = max(i for i, m in enumerate(convo) if m["role"] == "user")
        request, results = convo[start]["content"], [m["content"] for m in convo[start:] if m["role"] == "tool"]
        asked.append(request)
        if request == A:
            if not results:
                return say("", ("fake_read_mail", {}))
            if len(results) == 1:
                fetched.set()
                change_made.wait(5)  # the AI is still thinking when you change your mind
                return say("", ("fake_reply", {"to": "Sam"}), ("fake_reply", {"to": "Ann"}))
            told.extend(results)
            return say("I kept both mails and answered nobody.")
        if not results:
            return say("", ("fake_make_doc", {"text": "summary"}) if request == B else ("fake_vscode", {"path": "xyz"}))
        return say("Summary saved." if request == B else "VS Code is open.")

    A, B, C = ("read my mail and reply to them", "summarise today's mail into a doc on my Desktop",
               "open VS Code at xyz")
    ov.assistant.brain.client = object()
    monkeypatch.setattr(ov.assistant.brain, "_complete", complete)

    submit(ov, A)
    assert wait_until(ov, fetched.is_set)
    submit(ov, "task 1: don't answer them, just keep what you fetched")
    submit(ov, B)
    submit(ov, C)
    assert wait_until(ov, lambda: together.n_waiting == 2)  # B and C are both mid-step, and A is still going
    before = list(asked)
    submit(ov, "what are you working on?")
    assert ov.spoken[-1] == f"Working on task 1, {A}; task 2, {B}; task 3, {C}."
    assert asked == before and len(ov.runner.tasks) == 3  # no AI call, no extra task
    together.wait(5)
    change_made.set()

    assert wait_until(ov, lambda: not ov.runner.active())
    a, b, c = ov.runner.tasks
    assert sent == []  # not one of the replies went out
    assert "Sam: lunch?" in told[0] and "don't answer them, just keep what you fetched" in told[1]
    assert a.reply == "I kept both mails and answered nobody."
    assert (b.reply, c.reply) == ("Summary saved.", "VS Code is open.")
    assert sorted(done) == ["code xyz", "doc", "read"] and not pc.launched
