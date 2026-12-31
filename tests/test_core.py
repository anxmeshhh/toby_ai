"""The assistant: local quick commands and running tools safely."""

import functools
import threading
import time

import groq
import httpx
import pytest
from test_brain import FakeGroq, answer, limited, tool_call

from toby import config, core, memory, recipes, tasks, tools, winapi


@pytest.mark.parametrize("text", ["what time is it", "Hey Toby, what's the time?", "time"])
def test_time_is_local(assistant, text):
    reply, ok = assistant.handle(text)
    assert ok and reply.startswith("It's ")


def test_date_is_local(assistant):
    assert assistant.handle("what's the date")[0].startswith("Today is ")


def test_lock_is_local(assistant, pc):
    assert assistant.handle("lock my pc") == ("Locked.", True)
    assert pc.locked == 1


@pytest.mark.parametrize("text, url", [
    ("open youtube", "https://www.youtube.com"),
    ("please open github.com", "https://github.com"),
])
def test_open_site_is_local(assistant, pc, text, url):
    assert assistant.handle(text)[1]
    assert pc.browser == [url]


def test_open_app_is_local(assistant, pc, events):
    assert assistant.handle("open spotify") == ("Opening Spotify.", True)
    assert pc.launched and ("end", True, "") in events.log


def test_a_website_is_opened_with_that_skill(assistant, pc):
    """So turning websites off in Permissions also counts when an app isn't installed."""
    assert assistant.handle("open slack") == ("Slack isn't on this PC, so I opened its website.", True)
    assert pc.browser == ["https://app.slack.com"]
    tools.set_permission("open_web", "off", assistant.cfg)
    assert "turned off open web" in assistant.handle("open notion")[0] and len(pc.browser) == 1


def test_an_app_meant_by_its_description_follows_the_same_rule(cfg, events, pc, monkeypatch):
    from toby import intents

    monkeypatch.setattr(intents, "match", lambda t: ("open_app", {"name": "discord"}, "Opening Discord.", 0.9))
    assert core.Assistant(cfg, events).handle("open the chat with my friends")[1]
    assert pc.browser == ["https://discord.com/channels/@me"] and not pc.launched


@pytest.mark.parametrize("text", [
    "can you please open spotify", "open up spotify", "open spotify for me please", "okay open spotify now", "so we open Spotify",
    "I want to open spotify", "go to spotify"])
def test_open_app_in_everyday_words_is_local(assistant, pc, text):
    assert assistant.handle(text) == ("Opening Spotify.", True) and len(pc.launched) == 1


@pytest.mark.parametrize("text", ["go to sleep", "open up about my day", "we start tomorrow"])
def test_other_uses_of_those_words_go_to_the_ai(cfg, events, pc, text):
    a = core.Assistant(cfg, events)
    a.brain.ask = lambda text: "from the AI"
    assert a.handle(text) == ("from the AI", True) and not pc.launched


def test_open_folder_is_local(assistant, pc):
    assistant.handle("open downloads")
    assert pc.opened and pc.opened[0].lower().endswith("downloads")


@pytest.mark.parametrize("text", ["Open Spotify and message Sam hi.", "open spotify then open chrome",
                                  "open spotify, then lock my pc", "open spotify and play lofi, then lock my pc"])
def test_two_jobs_in_one_go_to_the_ai(cfg, events, pc, monkeypatch, text):
    from toby import intents

    monkeypatch.setattr(intents, "match", lambda t: ("open_app", {"name": "spotify"}, "Opening Spotify.", 0.81))
    a = core.Assistant(cfg, events)
    a.brain.ask = lambda text: "from the AI"
    assert a.handle(text) == ("from the AI", True) and not pc.launched


def test_unsure_app_goes_to_the_ai(cfg, events):
    a = core.Assistant(cfg, events)
    a.brain.ask = lambda text: "from the AI"
    assert a.handle("open that thing I used yesterday") == ("from the AI", True)


def test_brain_errors_become_replies(cfg, events):
    a = core.Assistant(cfg, events)

    def fail(text):
        raise core.BrainError("I can't reach Groq.")

    a.brain.ask = fail
    assert a.handle("tell me a joke") == ("I can't reach Groq.", False)


def test_risky_tool_declined(cfg, pc):
    from conftest import FakeEvents

    ev = FakeEvents(allow=False)
    a = core.Assistant(cfg, ev)
    result = a.run_tool("power", {"action": "shutdown"})
    assert result.startswith("error: the user declined")
    assert pc.popen == [] and "start" not in ev.kinds()


def test_risky_tool_allowed(cfg, pc, events):
    a = core.Assistant(cfg, events)
    assert "asked Windows to shutdown" in a.run_tool("power", {"action": "shutdown"})
    assert events.kinds() == ["confirm", "start", "end"]


def test_tool_error_is_reported_not_raised(cfg, events):
    a = core.Assistant(cfg, events)
    assert a.run_tool("open_app", {"name": "xyzzy"}).startswith("error:")
    assert events.log[-1][:2] == ("end", False)


def test_crashing_tool_does_not_kill_toby(cfg, events, monkeypatch):
    def boom():
        raise RuntimeError("kaboom")

    monkeypatch.setitem(tools.TOOLS["system_status"], "fn", boom)
    a = core.Assistant(cfg, events)
    assert a.run_tool("system_status", {}) == "error: kaboom"
    assert events.log[-1] == ("end", False, "kaboom")


def test_unknown_tool(cfg, events):
    assert core.Assistant(cfg, events).run_tool("teleport", {}).startswith("error")


def test_greeting_uses_name(cfg):
    assert "Tester" in core.greeting(cfg)


@pytest.mark.parametrize("exc, words", [
    (PermissionError("denied"), "admin rights"),
    (FileNotFoundError(2, "nope", "C:/x.txt"), "couldn't find C:/x.txt"),
    (TimeoutError(), "took too long"),
    (OSError(22, "x", None, 1155), "no app is set up"),
    (OSError(22, "x", None, 1223), "cancelled"),
    (RuntimeError("plain"), "plain"),
])
def test_friendly_errors(exc, words):
    assert words in core.friendly(exc)


@pytest.mark.parametrize("text", ["how's my system", "system status", "how's my battery", "check my laptop"])
def test_system_status_is_local(assistant, text):
    reply, ok = assistant.handle(text)
    assert ok and "CPU" in reply


@pytest.mark.parametrize("text, minutes, said", [
    ("set a 5 minute timer", 5, "5 minutes"),
    ("10-minute timer for tea", 10, "10 minutes"),
    ("timer for 30 seconds", 0.5, "30 seconds"),
    ("set a 1 hour timer", 60, "1 hour"),
])
def test_timers_are_local(assistant, monkeypatch, text, minutes, said):
    got = []
    monkeypatch.setitem(tools.TOOLS["set_timer"], "fn", lambda minutes, label="timer": got.append(minutes) or "ok")
    reply, ok = assistant.handle(text)
    assert ok and reply == f"Timer set for {said}." and got == [minutes]


@pytest.mark.parametrize("hour, part", [(0, "night"), (4, "night"), (5, "morning"), (13, "afternoon"),
                                        (19, "evening"), (23, "night")])
def test_greeting_time_of_day(cfg, monkeypatch, hour, part):
    import datetime as dt

    class FakeNow(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 1, 1, hour, 0)

    monkeypatch.setattr(core.dt, "datetime", FakeNow)
    assert core.greeting(cfg).startswith(f"Good {part}")


@pytest.mark.parametrize("text, starts", [
    ("hiii there toby", "Hi, Tester!"),
    ("hello", "Hi, Tester!"),
    ("hey toby", "Yes?"),
    ("thanks toby", "Anytime."),
    ("good morning", "Good "),
    ("how are you", "All systems"),
    ("who are you", "I'm Toby"),
    ("what can you do", "Try:"),
])
def test_small_talk_is_local(assistant, text, starts):
    reply, ok = assistant.handle(text)
    assert ok and reply.startswith(starts)


def test_real_questions_still_go_to_the_ai(cfg, events):
    a = core.Assistant(cfg, events)
    a.brain.ask = lambda text: "AI"
    for text in ("hi, can you open my last project", "thanks, now close chrome", "help me write an email"):
        assert a.handle(text) == ("AI", True)


def test_invalid_arguments_go_back_to_the_ai_without_running(assistant, events):
    result = assistant.run_tool("set_timer", {"minutes": "soon"})
    assert result.startswith("error: invalid arguments: minutes must be a number")
    assert "start" not in events.kinds()


def test_do_that_again(cfg, events):
    a = core.Assistant(cfg, events)
    asked = []
    a.brain.ask = lambda text: asked.append(text) or "ok"
    assert a.handle("again") == ("There's nothing to repeat yet.", True)
    a.handle("open my project folder in vs code")
    a.handle("do that again")
    a.handle("Toby, one more time!")
    assert asked == ["open my project folder in vs code"] * 3


@pytest.mark.parametrize("risk, setting, asks", [
    ("read", "ask", False), ("read", "auto", False),
    ("write", "ask", True), ("write", "auto", False), ("write", "typo", True),
    ("sensitive", "ask", True), ("sensitive", "auto", True),
])
def test_risk_level_decides_asking(cfg, events, monkeypatch, risk, setting, asks):
    monkeypatch.setitem(tools.TOOLS["system_status"], "risk", risk)
    monkeypatch.setitem(tools.TOOLS["system_status"], "fn", lambda: "ok")
    cfg["write_actions"] = setting
    assert not core.Assistant(cfg, events).run_tool("system_status", {}).startswith("error")
    assert ("confirm" in events.kinds()) == asks


def test_a_change_just_runs_unless_you_choose_ask(cfg, events, monkeypatch):
    cfg["write_actions"] = config.DEFAULTS["write_actions"]
    a = core.Assistant(cfg, events)
    for name in ("close_app", "run_command"):
        monkeypatch.setitem(tools.TOOLS[name], "fn", lambda name="", command="": "ok")
    assert a.run_tool("close_app", {"name": "notepad"}) == "ok" and "confirm" not in events.kinds()
    a.run_tool("run_command", {"command": "dir"})  # the serious ones still ask
    assert events.kinds().count("confirm") == 1


def test_changes_are_never_retried_even_on_auto(cfg, events, monkeypatch):
    calls = []

    def flaky():
        calls.append(1)
        raise ConnectionError("reset")

    monkeypatch.setitem(tools.TOOLS["system_status"], "risk", "write")
    monkeypatch.setitem(tools.TOOLS["system_status"], "fn", flaky)
    cfg["write_actions"] = "auto"
    assert core.Assistant(cfg, events).run_tool("system_status", {}).startswith("error")
    assert len(calls) == 1


def test_off_skill_is_refused_right_away(cfg, events, pc):
    a = core.Assistant(cfg, events)
    assert "asked Windows to open" in a.run_tool("open_app", {"name": "spotify"})
    tools.set_permission("open_app", "off", cfg)  # the same assistant, mid-session
    assert a.run_tool("open_app", {"name": "spotify"}) == "error: You turned off open app in Permissions."
    assert len(pc.launched) == 1


def test_turning_a_skill_off_while_it_asks_stops_it(cfg, events, pc):
    a = core.Assistant(cfg, events)
    events.confirm = lambda q: tools.set_permission("power", "off", cfg) or True
    assert "turned off" in a.run_tool("power", {"action": "shutdown"})
    assert pc.popen == []


@pytest.mark.parametrize("skill, text", [
    ("power", "lock my pc"), ("open_app", "open spotify"), ("open_web", "open youtube"),
    ("open_path", "open downloads"), ("system_status", "system status"), ("memory", "remember that I like tea"),
    ("memory", "forget tea"), ("memory", "what do you know about me"), ("set_timer", "set a 5 minute timer"),
])
def test_off_also_covers_commands_that_skip_the_ai(assistant, pc, skill, text):
    from toby import memory

    tools.set_permission(skill, "off", assistant.cfg)
    reply, ok = assistant.handle(text)
    assert ok and f"You turned off {skill.replace('_', ' ')} in Permissions" in reply
    assert not (pc.locked or pc.launched or pc.browser or pc.opened or memory.facts())


def test_ask_covers_commands_that_skip_the_ai(assistant, events):
    from toby import memory

    tools.set_permission("memory", "ask", assistant.cfg)
    events.allow = False
    assert assistant.handle("remember that I like tea")[0] == "Okay, I won't."
    assert "confirm" in events.kinds() and not memory.facts()


IN_USE = "error: you were using the PC, so I gave up finding Mom in WhatsApp: I wrote nothing"


@pytest.mark.parametrize("ready_made", [True, False])
def test_it_says_itself_that_you_were_using_the_pc(cfg, events, monkeypatch, ready_made):
    a = core.Assistant(cfg, events)
    monkeypatch.setattr(a, "run_tool", lambda name, args: IN_USE)

    def ask(text):
        assert not ready_made, "the AI isn't needed for this"
        a.brain.run_tool("message_contact", {"to": "Mom", "text": "hi"})
        return "Which Robin 1 do you mean?"  # what the owner got on 2026-12-26

    a.brain.ask = ask
    said, ok = a.handle("message Mom on WhatsApp that hi" if ready_made else "let my mother know I said hi")
    assert said == "Y" + IN_USE.removeprefix("error: y") + ". Say \"do that again\" when you're ready." and not ok
    assert a.last_request  # so "do that again" works


def test_what_was_done_before_it_gave_up_is_not_done_again(assistant, monkeypatch):
    task = tasks.Task(1, "x", steps=[["sending “hi” to “Mom”", True, ""], ["finding Dad", False, "in use"]])
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    with pytest.raises(core.BrainError) as told:
        assistant._unless_in_use(IN_USE)
    assert "Already done: sending “hi” to “Mom”. Ask me for the rest" in str(told.value)
    assert "again" not in str(told.value)


GONE = [groq.APIConnectionError(request=httpx.Request("POST", "https://x"))] * 2


@pytest.mark.parametrize("problem, why", [([limited("500")] * 3, "limit"), (GONE, "I can't reach Groq")])
def test_groq_stops_halfway_and_nothing_is_done_twice(cfg, events, pc, monkeypatch, problem, why):
    monkeypatch.setattr(core.time, "sleep", lambda s: None)
    a = core.Assistant(cfg, events)
    a.brain.client = FakeGroq(answer(calls=[tool_call("open_app", '{"name": "Spotify"}')]), *problem, answer("The rest is done."))
    said, ok = a.handle("open spotify and tell me about my battery please")
    assert not ok and why in said and "Already done: opening Spotify." in said and '"do the rest"' in said
    assert a.handle("do the rest") == ("The rest is done.", True) and len(pc.launched) == 1
    sent = a.brain.client.requests[-1]["messages"]
    assert [m["role"] for m in sent] == ["system", "user", "assistant", "user"]
    assert "battery" in sent[1]["content"] and "Already done: opening Spotify" in sent[2]["content"]
    assert set(sent[2]) == {"role", "content"} and not recipes.saved()  # "do the rest" is something else next time


def test_nothing_done_yet_is_not_called_done(cfg, events):
    a = core.Assistant(cfg, events)
    a.brain.client = FakeGroq(answer(calls=[tool_call("open_app", '{"name": "nowhere"}')]), *[limited("500")] * 3)
    said, ok = a.handle("open nowhere and tell me about my battery please")
    assert not ok and "done" not in said.lower() and a.brain.history == []


# ---- a bare "yes" or "no" -------------------------------------------------------------------------

@pytest.fixture
def asking(cfg, events, monkeypatch):
    from toby import intents

    monkeypatch.setattr(intents, "match", lambda t: ("open_app", {"name": "spotify"}, "Opening Spotify.", 0.9)
                        if t.startswith(("yes", "no")) else None)
    a = core.Assistant(cfg, events)
    a.sent, a.reply = [], "Done."
    a.brain.ask = lambda text: a.sent.append(text) or a.reply
    return a


@pytest.mark.parametrize("said", ["Yes", "yes please!", "Yeah, do it", "ok", "No.", "nah", "Don’t"])
def test_a_bare_yes_or_no_never_starts_something(asking, pc, said):
    asking.handle("tidy my notes")  # the answer to this wasn't a question
    reply, ok = asking.handle(said)
    assert ok and "I did nothing" in reply and asking.sent == ["tidy my notes"] and not pc.launched


@pytest.mark.parametrize("question", ["Shall I delete the old ones?", "Let me know if you’d like me to open Spotify."])
def test_a_bare_yes_answers_the_last_question_once(asking, question):
    from toby import memory

    asking.reply = question
    asking.handle("tidy my notes")
    asking.reply = "Done."
    assert asking.handle("Yes") == ("Done.", True)
    assert asking.sent[-1].startswith("Yes\n") and question in asking.sent[-1]
    assert not any("You said: Yes" in it["text"] for it in memory.chats())
    assert asking.last_request == "tidy my notes"  # "do that again" is not "yes" again
    assert "I did nothing" in asking.handle("yes")[0]


def test_a_yes_after_something_else_or_much_later_is_not_an_answer(asking, monkeypatch):
    asking.reply = "Shall I delete the old ones?"
    asking.handle("tidy my notes")
    asking.handle("what time is it")
    assert "I did nothing" in asking.handle("yes")[0]
    asking.handle("tidy my notes")
    monkeypatch.setattr(core, "ANSWER_WITHIN", -1)
    assert "I did nothing" in asking.handle("yes")[0]


def test_another_task_that_ends_leaves_the_question_open(asking):
    """You ask for two things; the first one asks you something, and then the second one is done."""
    asked, go = threading.Event(), threading.Event()

    def ask(text):
        asking.sent.append(text)
        if text == "read my notes":
            go.wait(10)
            return "They're about foxes."
        return "Shall I open the newest?" if text == "find my resume" else "Opened."

    asking.brain.ask = ask
    runner = tasks.Runner(asking.handle, lambda t: asked.set() if t.text == "find my resume" else None)

    def done(task):
        end = time.time() + 10
        while task.active and time.time() < end:
            time.sleep(0.01)
        return task.reply

    slow = runner.submit("read my notes")
    time.sleep(0.05)
    runner.submit("find my resume")
    assert asked.wait(10)
    go.set()
    assert done(slow) == "They're about foxes."
    time.sleep(0.05)
    assert done(runner.submit("yes")) == "Opened." and "Shall I open the newest?" in asking.sent[-1]
    time.sleep(0.05)
    assert "I did nothing" in done(runner.submit("yes"))  # it was answered


def test_a_yes_from_before_the_question_is_not_the_answer(asking, monkeypatch):
    asking.reply = "Shall I delete the old ones?"
    asking.handle("tidy my notes")
    monkeypatch.setattr(tasks._local, "task", tasks.Task(9, "yes", created=time.time() - 5), raising=False)
    assert "I did nothing" in asking.handle("yes")[0] and asking.sent == ["tidy my notes"]
    monkeypatch.setattr(tasks._local, "task", None)
    asking.reply = "Deleted."
    assert asking.handle("yes")[0] == "Deleted."  # it's still open


def test_the_question_stays_open_when_the_ai_was_out_of_reach(asking):
    asking.reply = "Shall I delete the old ones?"
    asking.handle("tidy my notes")
    works = asking.brain.ask

    def offline(text):
        raise core.BrainError("I can't reach Groq.")

    asking.brain.ask = offline
    assert asking.handle("yes") == ("I can't reach Groq.", False)
    asking.brain.ask, asking.reply = works, "Deleted."
    assert asking.handle("yes") == ("Deleted.", True)


def test_a_yes_does_not_get_past_the_guard(asking, monkeypatch):
    asking.reply = "Shall I close Notepad?"
    asking.handle("tidy my screen")
    monkeypatch.setitem(tools.TOOLS["close_app"], "fn", lambda name: "asked it to close")

    def ask(text):
        asking.brain.run_tool("close_app", {"name": "notepad"})
        return "Notepad is closed."

    asking.brain.ask = ask
    said, ok = asking.handle("yes")
    assert ok and said.startswith("Notepad is closed.") and "couldn't check that it worked" in said


# ---- "it", "that one", "the second one" ---------------------------------------------------

@pytest.mark.parametrize("said, local", [
    ("open it", False), ("open that one", False), ("open the second one", False), ("open the other one instead", False),
    ("open the first file", False), ("open number two", False), ("open 3", False), ("open them", False),
    ("open notepad", True), ("open spotify", True), ("open youtube", True)])
def test_what_you_point_at_is_for_the_ai(assistant, monkeypatch, said, local):
    monkeypatch.setattr(assistant, "meaning_intent", lambda t: pytest.fail(f"guessed at {t}"))
    assert bool(assistant.quick_intent(said)) is local


def test_the_ai_hears_what_was_done_without_it(assistant):
    assistant.handle("open spotify")
    assistant.handle("what time is it")  # nothing you can point at
    assert [(m["role"], m["content"]) for m in assistant.brain.history] == [("user", "open spotify"), ("assistant", "Opening Spotify.")]


@pytest.mark.parametrize("said, tool, word", [
    ("play starboy", "play_song", "starboy"), ("message Sam on WhatsApp that I'll be late", "message_contact", "sam"),
    ("set a 10 minute timer for tea", "set_timer", "tea"), ("play", "media_keys", "play"), ("open downloads", "open_path", "downloads"),
    ("start my work", "click_button", "start my work"), ("coding mode", "window_setup", "coding")])
def test_the_ai_hears_every_kind_of_shortcut(assistant, monkeypatch, said, tool, word):
    did = functools.wraps(tools.TOOLS[tool]["fn"])(lambda **a: "Did it.")  # with its real argument names
    look = (lambda a: {**a, "alone": True, "draft": ""}) if tool == "message_contact" else None
    monkeypatch.setitem(tools.TOOLS, tool, {**tools.TOOLS[tool], "fn": did, "prepare": look})
    monkeypatch.setattr(core.setups, "understand", lambda t: {"action": "restore", "name": "coding"} if t == "coding mode" else None)
    recipes.keep("start my work", [["click_button", {"button": "Export", "window": "word", "shown": True}]])
    assert assistant.handle(said)[1]
    assert word in str(assistant.brain.history).lower()


def test_what_is_off_the_record_is_never_told(assistant, monkeypatch):
    monkeypatch.setattr(core.chat, "off_record", lambda: True)
    monkeypatch.setattr(core.chat, "reply", lambda text, brain: "Okay.")
    assistant.handle("open spotify")
    assert not assistant.brain.history


def test_a_command_that_failed_is_not_told_as_done(assistant, monkeypatch):
    monkeypatch.setitem(tools.TOOLS["open_app"], "fn", lambda name: 1 / 0)
    assistant.brain.ask = lambda text: "Spotify didn't open."
    assistant.handle("open spotify")
    assert not assistant.brain.history


# ---- "no, I meant the other one" ----------------------------------------------------------

@pytest.mark.parametrize("said, corrects", [
    ("no, I meant the other one", True), ("I meant Firefox", True), ("no, the other one", True), ("No, not that one", True),
    ("not that one", True), ("wrong one", True), ("that's the wrong folder", True), ("that's not the right one, the blue one", True),
    ("no, I wanted the pdf", True), ("sorry, my second screen", True), ("oh no, I said Friday", True),
    ("I wanted to ask something", False), ("no thanks", False), ("the wrong folder is open", False), ("not that it matters", False),
    ("no", False), ("open the other one", False), ("actually, open spotify", False), ("notepad", False)])
def test_what_is_a_correction(said, corrects):
    assert bool(core.CORRECTS.fullmatch(core.normalize(said).replace("’", "'"))) is corrects


@pytest.fixture
def wrong(assistant):
    """Toby just opened Spotify for "open my music". wrong.steps: what the AI does next; wrong.asked: what it was told."""
    from types import SimpleNamespace

    wrong = SimpleNamespace(asked=[], steps=[], says="Opening Word.")

    def ask(text):
        wrong.asked.append(text)
        assistant._did.steps.extend(wrong.steps)
        return wrong.says

    assistant.brain.ask = ask
    assistant.handle("open my music")
    wrong.asked.clear()
    wrong.steps = [("open_app", {"name": "word"}, "opened"), ("message_contact", {"to": "Sam", "text": "secret"}, "sent")]
    return wrong


def test_a_correction_works_now_and_next_time(assistant, wrong):
    assert assistant.handle("No, I meant the other one") == ("Opening Word.", True)
    assert wrong.asked[0].startswith("No, I meant the other one\n") and '"open my music"' in wrong.asked[0]
    assert "secret" not in recipes.FIXES_FILE.read_text("utf-8")
    assert assistant.handle("open my music please")[1]
    assert "I told you: \"No, I meant the other one\"" in wrong.asked[1] and "word" in wrong.asked[1].lower()
    assert assistant.handle("what time is it")[0].startswith("It's ")  # the rest is as quick as before


def test_no_shortcut_for_what_you_corrected(assistant, wrong):
    assistant.handle("open spotify")
    assistant.handle("I meant the Spotify website")
    wrong.asked.clear()
    assistant.handle("open spotify")
    assert len(wrong.asked) == 1 and "Spotify website" in wrong.asked[0]


def test_when_toby_asks_back_your_answer_belongs_to_the_correction(assistant, wrong):
    wrong.says = "Which one do you mean?"
    assistant.handle("wrong one")
    assert not recipes.meant("open my music")
    wrong.says = "Opening Word."
    assistant.handle("the blue one")
    assert '"open my music"' in wrong.asked[1] and "wrong one / the blue one" in recipes.meant("open my music")


@pytest.mark.parametrize("first, then", [("open it", "I meant Word"), ("play something", "no, the other one")])
def test_nothing_is_kept_that_means_something_else_next_time(assistant, wrong, first, then):
    assistant.handle(first)
    wrong.steps = [] if first == "play something" else wrong.steps
    assistant.handle(then)
    assert not recipes.meant(first)


def test_a_correction_drops_the_wrong_recipe(assistant, wrong):
    steps = [["open_app", {"name": "spotify"}], ["open_app", {"name": "word"}]]
    recipes._save({recipes._key("start my work"): {"text": "start my work", "steps": steps, "worked": 1, "failed": 0, "last": 0}})
    assert "same way as last time" in assistant.handle("start my work")[0]
    assistant.handle("no, not Spotify")
    assert not recipes.saved()


def test_too_late_or_with_nothing_before_it_is_just_a_request(assistant, wrong):
    assistant._fixable = (*assistant._fixable[:2], 0.0)
    assistant.handle("I meant Firefox")
    assert wrong.asked == ["I meant Firefox"]


@pytest.mark.parametrize("bare", ["remember this", "Remember that.", "please remember it!", "Toby, remember this please"])
def test_remember_this_alone_asks_what(assistant, bare):
    assistant.brain.ask = lambda text: pytest.fail("no AI needed")
    said, ok = assistant.handle(bare)
    assert ok and said.startswith("What should I remember?") and memory.facts() == []


@pytest.mark.parametrize("said, fact", [
    ("can you remember my birthday?", None), ("could you please remember what I told you", None), ("can you remember that party?", None),
    ("remember when we met", None), ("remember me", None), ("can u remember that I like tea pls", "I like tea"),
    ("remember that the magic word is please", "the magic word is please"), ("bro remember I call him bro", "I call him bro")])
def test_only_a_fact_is_saved_and_all_of_it(assistant, said, fact):
    said = assistant.memory_intent(said)
    assert [f["fact"] for f in memory.facts()] == ([fact] if fact else []) and bool(said) == bool(fact)


@pytest.mark.parametrize("said", ["forget about toby", "forget this", "forget about", "forget that Sam called me bro"])
def test_forget_never_takes_what_you_did_not_name(assistant, said):
    facts = ["I care about privacy", "This laptop is new", "Sam called me yesterday"]
    for fact in facts:
        memory.remember(fact)
    assistant.memory_intent(said)
    assert sorted(f["fact"] for f in memory.facts()) == sorted(facts)


def test_remember_this_with_the_fact_after_it(assistant):
    assistant.handle("remember this: my locker is number 12")
    assert [f["fact"] for f in memory.facts()] == ["my locker is number 12"]


def test_a_yes_is_not_for_an_older_question_when_a_suggestion_came_after_it(asking, monkeypatch):
    from toby import buddy

    asking.reply = "Shall I delete the old ones?"
    asking.handle("tidy my notes")
    later = time.time() + buddy.NUDGE_SECONDS + 1
    monkeypatch.setattr(time, "time", lambda: later)
    buddy.start(lambda message: None, asking.cfg)
    assert buddy.notify("You promised Sam a call. Shall I remind you?", "promise", button=("Yes", lambda: "Okay."))
    assert "use its buttons" in asking.handle("yes")[0] and asking.sent == ["tidy my notes"]


@pytest.mark.parametrize("text, skill, args", [
    ("Close notepad", "close_app", {"name": "notepad"}), ("quit the spotify app please", "close_app", {"name": "spotify"}),
    ("minimize chrome", "window_control", {"action": "minimize", "name": "chrome"}), ("maximise this window", "window_control", {"action": "maximize", "name": "Notepad"}),
    ("take a note: Buy Milk", "notes", {"action": "add", "text": "Buy Milk"}), ("note: call Sam", "notes", {"action": "add", "text": "call Sam"}),
    ("close the deal with Sam", "", {}), ("close it", "", {}), ("note the time", "", {}), ("quit smoking tips", "", {})])
def test_simple_window_and_note_commands_need_no_ai(assistant, monkeypatch, text, skill, args):
    done = []
    monkeypatch.setattr(assistant, "run_tool", lambda name, a: done.append((name, a)) or "ok")
    monkeypatch.setattr(tools, "current_window", lambda: winapi.Window(1, "x - Notepad", "notepad.exe"))
    assistant.brain.ask = lambda text: "AI"
    said = assistant.handle(text)[0]
    assert (done, said != "AI") == (([(skill, args)], True) if skill else ([], False))
