"""Casual chat: the clock, the desktop and the AI are all pretend."""

import datetime as dt
import hashlib
import json
import queue
import re
import threading
import time
import uuid
from types import SimpleNamespace

import pytest
from test_overlay import hud_ov, ov, stub_window_manager, submit, texts, wait_until  # noqa: F401  (ov, hud_ov: fixtures)

from toby import buddy, chat, config, memory, orchestrator, semantic, winapi, wrap
from toby.brain import memory_block
from toby.overlay import find_related
from toby.tasks import Runner, Task

NOON = dt.datetime(2030, 3, 5, 12, 0)
MOMENTS = ("first", "back", "job", "quiet")
WANTS_LINES = chat._wants_lines  # conftest.py turns it off
ABOUT_YOU = chat._about_you  # off below, except in the tests about it


@pytest.fixture
def desk(monkeypatch):
    """desk.now is the time, desk.idle how long you haven't touched anything, desk.front the app you're in."""
    class Desk:
        now, idle, front, sharing = NOON, 10.0, "explorer.exe", False

        def later(self, seconds):
            self.now += dt.timedelta(seconds=seconds)

    desk = Desk()

    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return desk.now

    class Day(dt.date):
        @classmethod
        def today(cls):
            return desk.now.date()

    for module in (chat, buddy):
        monkeypatch.setattr(module.dt, "datetime", Clock)
        monkeypatch.setattr(module.dt, "date", Day)
        # only for this module: with the whole program's clock stopped, a wait would never end
        monkeypatch.setattr(module, "time", SimpleNamespace(time=lambda: desk.now.timestamp(), monotonic=time.monotonic))
    monkeypatch.setattr(winapi, "idle_seconds", lambda: desk.idle)
    monkeypatch.setattr(winapi, "front_window", lambda: winapi.Front(1, desk.front, False))
    monkeypatch.setattr(buddy, "sharing_screen", lambda: desk.sharing)
    return desk


@pytest.fixture(autouse=True)
def sat_down(monkeypatch, request):
    """You've been at the PC today already, except in the tests about sitting down."""
    if "sitting" not in request.keywords:
        monkeypatch.setattr(chat, "_first_today", lambda cfg: False)
    monkeypatch.setattr(chat, "_about_you", lambda cfg: [])


@pytest.fixture
def shown(cfg, desk):
    """What Toby said unasked, with chats switched on."""
    cfg["starts_talking"] = "often"
    seen = []
    buddy.start(seen.append, cfg)
    return seen


def job(cfg, desk, wait=10, working=False, took=120):
    """A job that took that long finishes, and `wait` seconds go by."""
    chat.job_done("sort my downloads.", took, cfg)
    for _ in range(wait):
        desk.later(1)
        chat.tick(cfg, working)


@pytest.fixture
def ai(monkeypatch):
    """ai.says(answer, …) queues the AI's answers; ai.seen is what it was given."""
    ai = SimpleNamespace(seen=[], answers=[])

    def says(say, **more):
        ai.answers.append(json.dumps({"say": say, "request": False, **more}))

    def aside(self, system, data, max_tokens, small=False):
        ai.seen.append(data)
        answer = ai.answers.pop(0)
        return SimpleNamespace(message=SimpleNamespace(content=answer() if callable(answer) else answer))

    monkeypatch.setattr("toby.brain.Brain.aside", aside)
    ai.says = says
    return ai


# ---- when Toby may start one ----------------------------------------------------------------

def test_an_old_off_and_its_early_evening_do_not_keep_him_silent(desk):
    config.ensure_home()
    config.CONFIG_FILE.write_text(json.dumps({"chattiness": "off", "quiet_from": "21:00", "quiet_to": "08:00"}), "utf-8")
    cfg, seen = config.load(), []
    buddy.start(seen.append, cfg)
    desk.now = NOON.replace(hour=22)
    job(cfg, desk)
    assert [m.kind for m in seen] == ["chat"] and chat.talking().mine


def test_often_by_default_and_your_own_choice_stays():
    assert config.load()["starts_talking"] == "often"
    config.save({**config.load(), "starts_talking": "off"})
    assert config.load()["starts_talking"] == "off"


def test_off_is_off(cfg, desk, shown):
    cfg["starts_talking"] = "off"
    job(cfg, desk, 100)
    assert shown == []


def test_only_after_a_job_or_when_you_come_back(cfg, desk, shown):
    for _ in range(600):
        desk.later(1)
        chat.tick(cfg, False)
    assert shown == []
    desk.idle = 400
    chat.tick(cfg, False)
    desk.idle = 5
    chat.tick(cfg, False)
    assert shown == []  # not the very second you sit down
    desk.later(10)
    chat.tick(cfg, False)
    assert [m.kind for m in shown] == ["chat"] and not shown[0].asked
    assert buddy.nudges_today() == 0  # the useful suggestions keep their own number


def seconds(cfg, desk, n):
    for _ in range(n):
        desk.later(1)
        chat.tick(cfg, False)


@pytest.mark.sitting
@pytest.mark.parametrize("hour, says", [(9, ("today", "Tuesday look like")), (14, ("so far", "left")), (21, ("Tuesday",))])
def test_when_you_sit_down_for_the_first_time_that_day(cfg, desk, shown, hour, says):
    desk.now = NOON.replace(hour=hour)
    seconds(cfg, desk, 20)
    assert len(shown) == 1 and any(s in shown[0].text for s in says)
    chat.reset()  # Toby starts again
    desk.later(4 * 3600)
    seconds(cfg, desk, 20)
    assert len(shown) == 1


@pytest.mark.sitting
def test_past_midnight_is_not_a_new_day(cfg, desk, shown):
    desk.now = NOON.replace(hour=0, minute=20)
    seconds(cfg, desk, 20)
    assert shown == []
    desk.now = NOON.replace(hour=8, minute=30)
    desk.front, desk.idle = "winword.exe", 1.0  # you start typing at once
    seconds(cfg, desk, 200)
    assert shown == []
    desk.idle = 8.0
    seconds(cfg, desk, 1)
    assert len(shown) == 1


@pytest.mark.parametrize("asked_him, says", [(False, 1), (True, 0)])
def test_after_hours_without_a_word_at_a_pause(cfg, desk, shown, asked_him, says):
    seconds(cfg, desk, 1)
    desk.later(chat.LONG_QUIET)
    seconds(cfg, desk, 20)
    assert shown == []  # you're in the middle of something
    if asked_him:
        chat.said_something_else()
    desk.idle = 70.0
    seconds(cfg, desk, 1)
    desk.idle = 1.0
    seconds(cfg, desk, 20)
    assert len(shown) == says


def test_welcome_back_after_a_long_time_away(cfg, desk, shown):
    seconds(cfg, desk, 1)
    desk.idle = 3600.0
    seconds(cfg, desk, 1)
    desk.idle = 1.0
    seconds(cfg, desk, 20)
    assert shown[0].text.startswith("Welcome back")


@pytest.mark.parametrize("bad", [
    {"front": "winword.exe", "idle": 1.0}, {"sharing": True}, {"idle": 500.0}, {"working": True}, {"focus": True},
    {"now": NOON.replace(hour=1)}, {"now": NOON.replace(hour=6)}])
def test_never_at_a_bad_moment(cfg, desk, shown, monkeypatch, bad):
    for key in ("front", "idle", "sharing", "now"):
        setattr(desk, key, bad.get(key, getattr(desk, key)))
    if bad.get("focus"):
        monkeypatch.setattr(buddy, "focus_until", desk.now.timestamp() + 3600)
    job(cfg, desk, 100, bad.get("working", False))
    assert shown == []
    if "idle" in bad and bad["idle"] > chat.AWAY:
        return  # coming back is a good moment
    desk.front, desk.idle, desk.sharing = "explorer.exe", 10.0, False  # and it isn't saved up for later
    desk.now = NOON.replace(hour=13)
    monkeypatch.setattr(buddy, "focus_until", 0.0)
    for _ in range(10):
        desk.later(1)
        chat.tick(cfg, False)
        buddy.pump(natural_break=True)
    assert shown == []


def test_waits_for_a_pause_right_after_the_job(cfg, desk, shown):
    desk.front, desk.idle = "winword.exe", 1.0
    job(cfg, desk, 20)
    assert shown == []
    desk.idle = 8.0
    desk.later(1)
    chat.tick(cfg, False)
    assert len(shown) == 1


@pytest.mark.parametrize("level, a_day", [("sometimes", 4), ("often", 10)])
def test_how_often(cfg, desk, shown, level, a_day, monkeypatch):
    cfg["starts_talking"] = level
    monkeypatch.setattr(chat, "reasons", lambda *a: [(90, chat.CURIOUS[0], [str(uuid.uuid4())])])
    monkeypatch.setattr(chat, "SAME_AGAIN", 0)
    monkeypatch.setitem(chat.BECAUSE, chat.CURIOUS[0], "test")
    for _ in range(18):  # a job every half hour, 12:00 to 21:00
        job(cfg, desk)
        chat.close()
        desk.later(1800)
    assert len(shown) == a_day
    desk.now = NOON + dt.timedelta(days=1)
    job(cfg, desk)
    assert len(shown) == a_day + 1


def test_never_counts_and_the_budget_for_suggestions_does_not(cfg, desk, shown):
    cfg["nudge_budget"], cfg["nudge_never"] = 0, ["chat"]
    job(cfg, desk)
    assert shown == [] and not chat.talking()
    cfg["nudge_never"] = []
    job(cfg, desk)
    assert len(shown) == 1


@pytest.mark.parametrize("start, end, hour, quiet", [
    ("21:00", "08:00", 23, True), ("21:00", "08:00", 7, True), ("21:00", "08:00", 8, False), ("12:00", "13:00", 12, True),
    ("12:00", "13:00", 13, False), ("09:00", "09:00", 9, False)])
def test_quiet_hours(desk, start, end, hour, quiet):
    desk.now = NOON.replace(hour=hour)
    assert chat.quiet_now({"chat_quiet_from": start, "chat_quiet_to": end}) is quiet


# ---- the conversation -------------------------------------------------------------------------

def test_you_can_answer_and_the_thread_goes_along(cfg, desk, shown, assistant, ai):
    job(cfg, desk)
    ai.says("Nice, enjoy it.")
    ai.says("Red, then.")
    assert assistant.handle("I'm painting my room") == ("Nice, enjoy it.", True)
    assert buddy.current() is None  # answered in words
    assert assistant.handle("which color?")[0] == "Red, then."
    assert [line["said"] for line in ai.seen[1]["chat"]] == [shown[0].text, "I'm painting my room", "Nice, enjoy it.",
                                                             "which color?"]
    desk.later(chat.OVER)
    assert not chat.talking()


def test_lets_chat_works_when_its_off(desk, assistant, ai):
    ai.says("Sure. What's on your mind?")
    assert assistant.handle("Let's chat!")[0] == "Sure. What's on your mind?"
    assert chat.talking() and not chat.talking().mine


def test_a_chat_never_does_things_unless_you_ask(desk, assistant, ai, pc):
    ai.says("Hi.")
    assistant.handle("let's chat")
    ai.says("Me too.")
    assert assistant.handle("I love it quieter in the morning")[0] == "Me too."  # not "turn the volume down"
    assert not pc.keys
    assert assistant.handle("open spotify")[0] == "Opening Spotify."  # plain commands still work
    ai.says("", request=True)
    assistant.brain.ask = lambda text: f"did: {text}"
    assert assistant.handle("find my resume from March")[0] == "did: find my resume from March"
    assert not chat.talking()


def test_a_request_in_a_chat_knows_what_the_chat_was_about(cfg, desk, shown, assistant, ai):
    job(cfg, desk, took=5)
    ai.says("Red suits a kitchen.")
    assistant.handle("I'm painting my kitchen red")
    ai.says("", request=True)
    assistant.brain.ask = lambda text: str([m["content"] for m in assistant.brain.history])
    said = assistant.handle("look up which color goes with that")[0]
    assert shown[0].text in said.replace("\\'", "'") and "painting my kitchen red" in said and "Red suits a kitchen." in said


def test_an_answer_without_json_is_still_an_answer(desk, assistant, ai):
    ai.answers += ["Hello there.", "{broken"]
    assert assistant.handle("let's chat")[0] == "Hello there."
    assert "lost my thread" in assistant.handle("so")[0]


def test_chat_counts_in_the_token_budget(desk, cfg, assistant, ai):
    config.add_usage(cfg["daily_token_budget"])
    said, ok = assistant.handle("let's chat")
    assert not ok and "token budget" in said and not ai.seen


def test_not_now_button_ends_it_and_settings(ov, desk, ai):  # noqa: F811
    ov.cfg["starts_talking"] = "off"
    buddy.start(ov._on_buddy, ov.cfg)
    ov._show_settings()
    ov._cycle_chat()
    assert config.load()["starts_talking"] == "sometimes" and "No chats" in texts(ov) and "up to 4 times" in texts(ov)
    ov._move_quiet("chat_quiet_from", 30)
    ov._move_quiet("chat_quiet_to", -30)
    assert (ov.cfg["chat_quiet_from"], ov.cfg["chat_quiet_to"]) == ("01:30", "07:30")
    job(ov.cfg, desk)
    assert chat.talking() and chat.talking().lines[0]["said"] in ov.spoken  # you hear him too
    ov._answer_nudge(buddy.current(), False)
    assert not chat.talking()
    ov._cycle_chat()
    ov._cycle_chat()
    assert ov.cfg["starts_talking"] == "off"


# ---- easy outs -----------------------------------------------------------------------------------

@pytest.mark.parametrize("said, answer", [
    ("not now", "Okay."), ("Sorry, not now!", "Okay."), ("having lunch now", "Enjoy."), ("I'm having lunch", "Enjoy."),
    ("back to work", "Okay."), ("ok, I have to get back to work", "Okay."), ("gotta go", "Okay."), ("bye toby", "Bye."),
    ("stop", "Okay."), ("I’m busy", "Okay."), ("no thanks", "Okay."), ("maybe later", "Okay.")])
def test_easy_outs_end_it_at_once(cfg, desk, shown, said, answer):
    job(cfg, desk)
    assert orchestrator.route(said, Runner(None, None)) == ("chat", answer)
    assert not chat.talking() and not buddy.current()
    chat.CHAT_FILE.unlink()
    desk.later(4 * 3600)
    job(cfg, desk)
    assert len(shown) == 1  # you didn't want to talk, so that was it for today


@pytest.mark.parametrize("said, more", [("gotta go", True), ("back to work", True), ("leave me alone", False)])
def test_a_goodbye_after_a_real_chat_is_just_that(cfg, desk, shown, assistant, ai, said, more):
    job(cfg, desk)
    ai.says("Nice.")
    assistant.handle("pretty good")
    orchestrator.route(said, Runner(None, None))
    desk.later(3600)
    job(cfg, desk)
    assert len(shown) == 1 + more


def test_leaving_a_chat_you_started_changes_nothing_else(cfg, desk, shown):
    chat.start("let's chat")
    orchestrator.route("back to work", Runner(None, None))
    job(cfg, desk)
    assert len(shown) == 1


@pytest.mark.parametrize("answers", [False, True])
def test_two_without_an_answer_are_a_not_now(cfg, desk, shown, assistant, ai, monkeypatch, answers):
    monkeypatch.setattr(chat, "SAME_AGAIN", 0)
    for _ in range(4):
        job(cfg, desk, took=5)
        if answers:
            ai.says("Nice.")
            assistant.handle("pretty good")
        desk.later(3600)
        chat.tick(cfg, False)
    assert [m.kind for m in shown] == (["chat"] * 4 if answers else ["chat", "remark", "chat", "remark"])
    if not answers:
        for _ in range(2):
            job(cfg, desk, took=300)
            desk.later(3600)
            chat.tick(cfg, False)
        assert [m.kind for m in shown[4:]] == ["remark"]  # and then he has nothing new to say
    desk.now = NOON + dt.timedelta(days=1)
    job(cfg, desk, took=300)
    assert shown[-1].kind == "chat"  # tomorrow is a new day


@pytest.fixture
def remark(cfg, desk, shown, monkeypatch):
    monkeypatch.setattr(chat, "reasons", lambda *a: [(90, "remark", ["All quiet here."])])
    job(cfg, desk)
    return shown[0]


def test_a_remark_needs_no_answer(cfg, desk, remark, assistant, ai):
    assert remark.kind == "remark" and remark.no == ""
    desk.later(chat.REMARK)
    chat.tick(cfg, False)
    assert not chat.talking() and "unanswered" in chat._state() and not chat._state()["unanswered"]
    assert chat._state()["ignored"] == 0


def test_but_you_can_answer_a_remark(cfg, desk, remark, assistant, ai):
    ai.says("Good.")
    assert assistant.handle("here too")[0] == "Good."
    desk.later(chat.REMARK)
    assert chat.talking()


@pytest.mark.parametrize("never, kind, says", [("chat", "remark", False), ("remark", "chat", True), ("remark", "remark", False)])
def test_never_to_a_chat_also_stops_the_remarks(cfg, shown, never, kind, says):
    cfg["nudge_never"] = [never]
    assert buddy.notify("Hello.", kind) is says


def test_a_remark_in_the_small_toby(hud_ov, monkeypatch):  # noqa: F811
    h = hud_ov.hud
    stub_window_manager(h, monkeypatch)
    h.toggle_mini()
    plain = h._mini_height()
    buddy.start(hud_ov._on_buddy, hud_ov.cfg)
    text = "That's twelve things we got done today, and it isn't even four o'clock on this very quiet Friday."
    buddy.notify(text, "remark")
    assert h._mini_height() == plain + 64 + h._line_height(11) * (len(h._strip_lines()) - 1) > plain + 64
    h._frame()
    assert text in " ".join(h.c.itemcget(i, "text") for i in h.c.find_withtag("live") if h.c.type(i) == "text")
    assert h.c.find_withtag("strip_NEVER") and not h.c.find_withtag("strip_NOT NOW") and not h.c.find_withtag("strip_")
    assert text in hud_ov.spoken and len(hud_ov.nudge_row.winfo_children()) == 1


@pytest.mark.parametrize("said", ["not now", "stop", "I'm busy painting", "later I went home", "work was fine",
                                  "I stopped by the shop"])
def test_only_an_out_is_an_out(desk, said):
    assert chat.leave(said) is None  # no chat open
    if said not in ("not now", "stop"):
        chat.start("let's chat")
        assert orchestrator.route(said, Runner(None, None)) == ("new", None) and chat.talking()


def test_good_night_keeps_its_own_answer(desk, assistant):
    chat.start("let's chat")
    assert orchestrator.route("good night", Runner(None, None)) == ("new", None)
    assert not chat.talking() and assistant.handle("good night")[0].startswith("Good night")


def test_an_answer_after_you_left_is_not_shown(ov, desk, ai):  # noqa: F811
    release = threading.Event()
    ai.answers.append(lambda: release.wait(5) and '{"say": "TOO LATE"}')
    submit(ov, "let's chat")
    assert wait_until(ov, lambda: ai.seen)
    submit(ov, "not now")
    assert not chat.talking()
    release.set()
    assert wait_until(ov, lambda: not ov.runner.active() and not ov.busy and ov.typing is None)
    assert "Okay." in texts(ov) and "TOO LATE" not in texts(ov) and "TOO LATE" not in ov.spoken


# ---- ask before remembering ---------------------------------------------------------------------

@pytest.fixture
def mentioned(ov, desk, ai):  # noqa: F811
    """You mentioned your sister in a chat; Toby answered, and asks."""
    buddy.start(ov._on_buddy, ov.cfg)
    ai.says("Say hi to her!", remember="Your sister is called Ana.")
    submit(ov, "let's chat")
    assert wait_until(ov, lambda: not ov.runner.active() and not ov.busy and ov.typing is None)
    return ov


def test_nothing_is_kept_before_you_say_yes(mentioned):
    assert "Say hi to her!" in texts(mentioned) and "Shall I remember that: Your sister is called Ana." in texts(mentioned)
    assert len(mentioned.nudge_row.winfo_children()) == 3 and buddy.current().no == "No"
    assert memory.facts() == [] and buddy.nudges_today() == 0  # a question in a chat you're having is free
    mentioned._accept_nudge(buddy.current())
    assert [f["fact"] for f in memory.facts()] == ["Your sister is called Ana"]
    assert buddy.undo()[1] and memory.facts() == []


def test_no_means_only_this_one_and_leaves_no_trace(mentioned, ai):
    mentioned._answer_nudge(buddy.current(), False)
    assert memory.facts() == [] and "I won't" in texts(mentioned)
    assert not any(b"Ana" in p.read_bytes() for p in config.HOME.rglob("*") if p.is_file())
    for fact, asks in (("Your sister is called Ana.", False), ("You have a cat.", True)):  # not the same one again
        ai.says("Nice.", remember=fact)
        submit(mentioned, "and another thing")
        assert wait_until(mentioned, lambda: not mentioned.runner.active() and mentioned.typing is None)
        assert bool(buddy.current()) is asks


def test_never_stops_the_asking(mentioned, ai):
    mentioned._answer_nudge(buddy.current(), True)
    ai.says("Nice.", remember="You have a cat.")
    submit(mentioned, "I have a cat")
    assert wait_until(mentioned, lambda: not mentioned.runner.active() and mentioned.typing is None)
    assert not buddy.current() and config.load()["nudge_never"] == ["remember"]


def test_what_toby_knows_is_not_asked_again(desk, shown, ai, assistant):
    memory.remember("Your sister is called Ana")
    ai.says("Hi.", remember="Your sister is called Ana.")
    assistant.handle("let's chat")
    chat.offer()
    assert shown == []


@pytest.mark.parametrize("said, kept, never", [
    ("yes", True, False), ("Yes please!", True, False), ("sure, remember that", True, False), ("no", False, False),
    ("no thanks", False, False), ("Don't.", False, False), ("never", False, True), ("no, never ask me again", False, True)])
def test_answer_by_typing_or_saying_it(mentioned, said, kept, never):
    submit(mentioned, said)
    assert not mentioned.runner.active() and not buddy.current()  # at once, without the AI
    assert bool(memory.facts()) is kept and mentioned.cfg["nudge_never"] == (["remember"] if never else [])
    assert chat.talking()  # the chat goes on


def test_yes_is_just_a_word_when_toby_did_not_ask(desk):
    chat.start("let's chat")
    assert orchestrator.route("yes", Runner(None, None)) == ("new", None) and memory.facts() == []


def test_the_ai_cannot_save_a_fact_by_itself(assistant, events):
    events.allow = False
    assert "declined" in assistant.run_tool("memory", {"action": "remember", "fact": "Sam likes tea"})
    assert memory.facts() == [] and "remembering: Sam likes tea" in events.log[0][1]
    assistant.run_tool("memory", {"action": "list"})
    assert events.kinds().count("confirm") == 1
    assert "Got it" in assistant.handle("remember that I like tea")[0] and events.kinds().count("confirm") == 1


def test_remember_when_and_forget_about_are_talk_in_a_chat(desk, assistant, ai):
    memory.remember("work starts at nine")
    ai.says("Hi.")
    assistant.handle("let's chat")
    for said in ("remember when we painted the kitchen", "I want to forget about work", "forget work"):
        ai.says("I bet.")
        assert assistant.handle(said)[0] == "I bet."
    assert len(memory.facts()) == 1
    assert "Got it" in assistant.handle("remember that my cat is called Tom")[0]


# ---- what Toby learned ----------------------------------------------------------------------------

def test_a_memory_keeps_when_and_what_you_said(mentioned):
    submit(mentioned, "yes")
    (fact,) = memory.facts()
    assert fact == {"fact": "Your sister is called Ana", "section": "People", "added": dt.date.today().isoformat(), "said": "let's chat"}


def test_remember_that_keeps_your_words_too(assistant):
    assistant.handle("Toby, remember that my cat is called Tom")
    assert memory.facts()[0]["said"] == "Toby, remember that my cat is called Tom"


def page_text(h):
    h.c.update_idletasks()
    return " | ".join(h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text")



def test_memory_page_shows_everything_and_deletes(hud_ov, monkeypatch):  # noqa: F811
    h, clicks = hud_ov.hud, {}
    monkeypatch.setattr(h, "_bind_once", clicks.setdefault)
    h.set_page("memory")
    h._frame()
    assert "Nothing yet" in page_text(h)
    memory.remember("your cat is called Tom", said="my cat Tom is asleep")
    memory.remember("you like tea & cake")
    h._frame()
    shown = page_text(h)
    assert "your cat is called Tom" in shown and "you said: my cat Tom is asleep" in shown and "you like tea & cake" in shown
    before = memory.facts()
    clicks["memdel_" + "your cat is called Tom".encode().hex()]()
    assert [f["fact"] for f in memory.facts()] == ["you like tea & cake"]
    assert "Tom" not in buddy.ACTIONS_FILE.read_text("utf-8")
    assert buddy.undo()[1] and sorted(memory.facts(), key=str) == sorted(before, key=str)  # with its date and your words


def test_the_page_has_your_headings_and_opens_the_file(hud_ov, monkeypatch, pc):  # noqa: F811
    h, clicks = hud_ov.hud, {}
    monkeypatch.setattr(h, "_bind_once", clicks.setdefault)
    aside = []
    monkeypatch.setattr(h, "step_aside", lambda: aside.append(1))
    h.set_page("memory")
    h._frame()
    clicks["memfile"]()  # also when there is nothing in it yet
    assert pc.opened == [str(memory.MEMORY_FILE)] and "## People" in memory.MEMORY_FILE.read_text("utf-8") and aside
    for fact in ("you like tea", "your cat is called Tom", "your sister is called Ana", "you like cake"):
        memory.remember(fact)
    h._frame()
    shown = page_text(h)
    order = [shown.index(t) for t in ("Basics", "your cat", "People", "your sister", "Likes and dislikes", "you like cake", "you like tea")]
    assert order == sorted(order) and "Habits" not in shown

    def nothing_for_md(path):
        raise OSError(0, "no app", None, 1155)

    monkeypatch.setattr("os.startfile", nothing_for_md)
    memory.open_file()
    assert pc.popen == [["notepad.exe", str(memory.MEMORY_FILE)]]


def test_a_hundred_long_facts_still_fit(hud_ov):  # noqa: F811
    h = hud_ov.hud
    for i in range(100):
        memory.remember(f"fact {i} " + "very long " * 60)
    h.set_page("memory")
    h._frame()
    x1, _y1, x2, y2 = h.c.bbox("live")
    assert x2 <= h.size[0] and y2 <= h.size[1] and "fact 99" in page_text(h)


def test_fix_a_memory_from_the_page(hud_ov, monkeypatch):  # noqa: F811
    h, clicks = hud_ov.hud, {}
    monkeypatch.setattr(h, "_bind_once", clicks.setdefault)
    memory.remember("your exam is on friday", said="my exam is on friday")
    memory.remember("you like tea")
    h.set_page("memory")
    h._frame()
    clicks["memfix_" + "your exam is on friday".encode().hex()]()
    assert h.page == "overview" and h.entry.get() == "fix memory 1: your exam is on friday"
    before = memory.facts()
    said, ok = hud_ov.assistant.handle("fix memory 1: your exam is on Monday")
    assert ok and "Monday" in said
    assert [f["fact"] for f in memory.facts()] == ["your exam is on Monday", "you like tea"]
    assert memory.facts()[0]["added"] == before[0]["added"]
    assert buddy.undo()[1] and memory.facts() == before


@pytest.mark.parametrize("said", ["fix memory 9: something", "fix memory 0: something", "fix memory 1: You like tea"])
def test_a_fix_that_cannot_be_done_changes_nothing(assistant, said):
    memory.remember("you like tea")
    before = memory.facts()
    assert "didn't change" in assistant.handle(said)[0] and memory.facts() == before


def test_earlier_conversations_can_be_deleted(hud_ov, monkeypatch, desk):  # noqa: F811
    h, clicks = hud_ov.hud, {}
    monkeypatch.setattr(h, "_bind_once", clicks.setdefault)
    monkeypatch.setattr("toby.hud_pages.time", SimpleNamespace(time=lambda: desk.now.timestamp()))
    memory.remember("you like tea")
    for said in ("plan my exam week", "find a pasta recipe", "what is a black hole"):
        memory.remember_chat(said, f"Sure.\nAbout {said}")
    h.set_page("memory")
    h._frame()
    assert "find a pasta recipe" in page_text(h) and "3 SAVED" in page_text(h).replace("\u200a", "").replace("\u2009", "")
    text = memory.chats()[1]["text"]
    clicks["chatdel_" + hashlib.sha1(text.encode()).hexdigest()]()
    assert len(memory.chats()) == 2 and "pasta" not in str(semantic.Index("memory").items)
    clicks["chatdel_all"]()
    assert len(memory.chats()) == 2  # one click isn't enough
    desk.later(10)
    clicks["chatdel_all"]()
    assert len(memory.chats()) == 2  # and it doesn't wait forever for the second
    clicks["chatdel_all"]()
    assert memory.chats() == [] and [f["fact"] for f in memory.facts()] == ["you like tea"]
    assert memory.related("you like tea", min_score=0.5)[0]["kind"] == "fact"


# ---- work and personal ------------------------------------------------------------------------------

@pytest.mark.parametrize("fact, box", [
    ("your boss is called Kim", "work"), ("your sister is called Ana", "personal"), ("you like tea", ""),
    ("you are off work for surgery", "personal"), ("your exam is on friday", "work"), ("you still like walking", "")])
def test_toby_guesses_the_box(fact, box):
    assert memory.box({"fact": fact}) == box


def test_you_change_the_box_on_the_page(hud_ov, monkeypatch):  # noqa: F811
    h, clicks = hud_ov.hud, {}
    monkeypatch.setattr(h, "_bind_once", clicks.setdefault)
    memory.remember("your boss is called Kim")
    h.set_page("memory")
    for label in ("BOX: WORK", "BOX: PERSONAL", "BOX: ANY", "BOX: WORK"):
        h._frame()
        assert label in page_text(h).replace("\u200a", "")
        clicks["membox_" + "your boss is called Kim".encode().hex()]()
    memory.change(1, "your boss is called Lee")
    assert memory.box(memory.facts()[0]) == "personal"  # a fix keeps your choice


@pytest.fixture
def know(cfg):
    for fact in ("your boss is called Kim", "you are allergic to nuts", "you like tea"):
        memory.remember(fact)


@pytest.mark.parametrize("request_, work, personal", [
    ("write a mail to my boss about nuts and tea", True, False), ("book a dentist, I ate nuts and tea", False, True),
    ("tell my boss I'm sick of nuts and tea", True, True)])
def test_a_request_gets_the_right_box(know, request_, work, personal):
    block, _ = memory_block(request_)
    assert ("Kim" in block, "nuts" in block, "tea" in block) == (work, personal, True)


def test_a_chat_gets_personal_memories_unless_its_about_work(desk, assistant, ai, know):
    ai.says("Hi.")
    ai.says("Tell me.")
    assistant.handle("let's chat")
    assistant.handle("so, my meeting was long")
    casual, work = (" ".join(seen["memories"]) for seen in ai.seen)
    assert "nuts" in casual and "tea" in casual and "Kim" not in casual
    assert "Kim" in work and "tea" in work and "nuts" not in work


def test_a_search_by_meaning_keeps_to_the_box(know):
    found = [it["text"] for it in memory.related("allergic to nuts", min_score=0.0, k=9, only={"", "work"})]
    assert "you like tea" in found and "you are allergic to nuts" not in found


def test_earlier_conversations_and_cards_keep_to_the_box():
    memory.remember_chat("find a doctor for my back", "Here are three.")
    memory.remember_chat("find a room for the meeting", "Room 4 is free.")
    work = [it["text"] for it in memory.related("find a", min_score=0.0, only=memory.boxes("find a file"))]
    assert len(work) == 1 and "Room 4" in work[0]
    for text, shows in (("find a doctor for my back please", True), ("find a room please", False)):
        inbox = queue.Queue()
        find_related(text, inbox)
        found = inbox.get_nowait()[1] if not inbox.empty() else []
        assert any("three" in card[1] for card in found) is shows


# ---- a reason, or silence --------------------------------------------------------------------------

def away_and_back(cfg, desk, worked):
    """You work that many minutes, leave for ten, and come back."""
    for idle in [5.0] * worked + [60.0 * i for i in range(1, 11)] + [5.0]:
        desk.later(60)
        desk.idle = idle
        chat.tick(cfg, False)
    desk.later(10)
    chat.tick(cfg, False)


def test_questions_and_remarks_take_turns(cfg, desk, shown):
    cfg["starts_talking"] = "sometimes"
    for _ in range(4):
        job(cfg, desk, took=5)
        chat.close()
        desk.later(2 * 3600)
    assert [m.kind for m in shown] == ["chat", "remark"] * 2


def test_a_remark_counts_what_got_done(desk, monkeypatch):
    monkeypatch.setattr(buddy, "done_today", lambda: [{}] * 4)
    assert chat._remarks() == ["That's 4 things we got done today."]


@pytest.mark.parametrize("worked, asks", [(100, True), (60, False)])
def test_a_break_after_long_work_is_a_reason(cfg, desk, shown, worked, asks):
    away_and_back(cfg, desk, worked)
    assert [("break" in m.text and "Tuesday" in m.text) for m in shown] == [asks]


def test_the_check_in_names_the_job_and_your_answer_can_be_a_new_request(cfg, desk, shown, assistant, ai):
    job(cfg, desk, took=300)
    assert '"sort my downloads"' in shown[0].text and shown[0].text.endswith("?")
    ai.says("", request=True)
    assistant.brain.ask = lambda text: f"did: {text}"
    assert assistant.handle("no, put the invoices in their own folder")[0].startswith("did: no, put the invoices")


@pytest.mark.parametrize("more, checks_in", [({}, True), ({"ok": False, "status": "failed"}, False), ({"waited": 290.0}, False),
                                             ({"steps": []}, False)])
def test_a_check_in_only_after_a_long_job_that_worked(ov, desk, monkeypatch, more, checks_in):  # noqa: F811
    asked = []
    monkeypatch.setattr(chat, "_start_moment", lambda *a: asked.append(chat._job and chat._job[0]))
    task = Task(1, "sort my downloads", **{"status": "done", "steps": [["sorting", True, "", True]], "reply": "Sorted.",
                                           "started": time.time() - 300, "finished": time.time(), **more})
    ov._on_task_done(task)
    assert ("sort my downloads" in asked) is checks_in


@pytest.mark.parametrize("gone, checks_in", [(3, True), (30, True), (90, False)])
def test_the_check_in_waits_until_you_are_back(cfg, desk, shown, gone, checks_in):
    chat.job_done("sort my downloads", 300, cfg)
    for minute in range(gone):
        desk.idle = 100.0 + 60 * minute
        desk.later(60)
        chat.tick(cfg, False)
    assert shown == []  # nobody there to read it
    desk.idle = 5.0
    chat.tick(cfg, False)
    assert shown == []
    desk.later(8)
    chat.tick(cfg, False)
    assert ["sort my downloads" in m.text for m in shown] == [checks_in]


def test_the_same_reason_twice_is_worth_less(cfg, desk, shown, monkeypatch):
    monkeypatch.setattr(chat, "_remarks", list)
    cfg["starts_talking"] = "sometimes"
    job(cfg, desk, took=5)
    chat.close()
    desk.later(3 * 3600)
    job(cfg, desk, took=5)
    assert len(shown) == 1  # curious again: silence
    desk.later(3600)
    job(cfg, desk, took=300)
    assert len(shown) == 2 and "sort my downloads" in shown[1].text


def test_never_the_same_twice(cfg, desk, shown, monkeypatch):
    monkeypatch.setattr(chat, "_remarks", list)
    for day in range(12):
        desk.now = NOON + dt.timedelta(days=2 * day)
        job(cfg, desk, took=5)
        chat.close()
    assert sorted(m.text for m in shown) == sorted(chat.CURIOUS)  # without the AI he runs out, and then he's silent


# ---- made for you ----------------------------------------------------------------------------------

@pytest.fixture
def writer(ai, cfg, monkeypatch):
    """The AI may write lines; it does so at once."""
    monkeypatch.setattr(chat, "_wants_lines", WANTS_LINES)
    monkeypatch.setattr(chat.threading, "Thread", lambda target, args=(), **k: SimpleNamespace(start=lambda: target(*args)))
    ai.writes = lambda **lines: ai.answers.append(json.dumps(lines))
    return ai


def test_what_he_says_is_made_for_you(cfg, desk, shown, writer, monkeypatch):
    memory.remember("you like hiking")
    memory.remember("your boss is called Kim")
    monkeypatch.setattr(buddy, "done_today", lambda: [{"task": "plan my trip"}, {"task": "Rule: every day at 9"}, {"task": ""}])
    writer.writes(curious=["Great question, isn't it?", "I missed you. How are you?", 7, "No question here.", "Any hiking plans this week?"],
                  remark=["Is this a remark?", "Tuesday noon, and the trip is planned."])
    job(cfg, desk, took=5)
    chat.close()
    desk.later(3600)
    job(cfg, desk, took=5)
    assert [(m.kind, m.text) for m in shown] == [("chat", "Any hiking plans this week?"), ("remark", "Tuesday noon, and the trip is planned.")]
    (asked,) = writer.seen  # one request for both
    assert asked["known"] == ["- you like hiking"] and asked["today"] == ["plan my trip"] and "first" not in asked["moments"]
    assert not any(b"hiking" in p.read_bytes() for p in (chat.CHAT_FILE, buddy.STATE_FILE))


def test_why_a_line_with_a_memory_and_then_the_memory_rests(cfg, desk, shown, writer, assistant):
    memory.remember("you like hiking")
    writer.writes(curious=["Any hiking plans this week?"])
    job(cfg, desk, took=5)
    assert "you like hiking" in assistant.handle("why did you ask that?")[0]
    chat.close()
    desk.later(6 * 3600)  # the evening
    writer.writes()
    job(cfg, desk, took=5)
    assert len(writer.seen) == 2 and writer.seen[1]["known"] == []


def test_a_deleted_memory_is_not_used_any_more(cfg, desk, shown, writer):
    memory.remember("you like hiking")
    writer.writes(curious=["Any hiking plans this week?"], remark=["The hills are green."])
    job(cfg, desk, took=5)
    chat.close()
    memory.forget("hiking")
    desk.later(3600)
    writer.writes(remark=["A calm Tuesday."])
    job(cfg, desk, took=5)
    assert shown[-1].text == "A calm Tuesday."


@pytest.mark.parametrize("answer", ["no json", '{"curious": "Hi?"}', '{"curious": null}', lambda: 1 / 0])
def test_without_a_good_answer_theres_a_sentence_of_his_own(cfg, desk, shown, writer, answer):
    writer.answers.append(answer)
    job(cfg, desk, took=5)
    assert len(writer.seen) == 1 and shown[0].text in chat.CURIOUS


@pytest.mark.parametrize("used, left, asks", [(0, 40, True), (0, 30, False), (110_000, 90, False)])
def test_the_last_third_of_the_limit_is_yours(cfg, desk, shown, writer, used, left, asks):
    config.add_usage(used)
    config.note_left("openai/gpt-oss-20b", left, 100)
    writer.writes()
    job(cfg, desk, took=5)
    assert bool(writer.seen) is asks and len(shown) == 1


def test_after_not_now_the_ai_is_left_alone(cfg, desk, shown, writer):
    buddy.quiet_today("chat")
    job(cfg, desk, took=5)
    assert shown == [] and writer.seen == []


def test_a_question_left_open_yesterday_is_forgotten(cfg, desk, shown):
    job(cfg, desk, took=5)
    desk.later(chat.OVER)
    chat.tick(cfg, False)
    assert chat._state()["unanswered"]
    desk.now = NOON + dt.timedelta(days=1)
    job(cfg, desk, took=300)
    assert shown[-1].kind == "chat"


def test_no_chat_while_the_lines_are_being_written(cfg, desk, shown, writer, monkeypatch):
    work = []
    monkeypatch.setattr(chat.threading, "Thread", lambda target, args=(), **k: SimpleNamespace(start=lambda: work.append((target, args))))
    writer.writes(curious=["How is Tuesday?"])
    job(cfg, desk, 20, took=5)
    assert shown == [] and len(work) == 1
    work[0][0](*work[0][1])
    seconds(cfg, desk, 1)
    assert shown[0].text == "How is Tuesday?"


def test_other_suggestions_are_still_made_only_once_ever(cfg, desk, shown):
    for day in range(12):
        desk.now = NOON + dt.timedelta(days=day)
        buddy.notify("Try the search.", "idea")
        buddy.notify(f"Idea {day}", "other")
    assert [m.text for m in shown].count("Try the search.") == 1


def test_no_opener_mentions_leaving_or_missing_you():
    chat._gone = 1e6
    texts = [t for moment in MOMENTS for _, _, ways in chat.reasons(moment, 1e6) for t in ways]
    assert not re.search(r"miss|lonely|don't go|stay|where were you|long time", " ".join(texts), re.I)


def at(when):
    return {"dateTime": when.astimezone().isoformat()}


@pytest.mark.parametrize("ended, allowed, asks", [(5, True, True), (45, True, False), (-10, True, False), (5, False, False)])
def test_a_meeting_that_just_ended_is_a_reason(cfg, desk, shown, monkeypatch, ended, allowed, asks):
    end = NOON - dt.timedelta(minutes=ended)
    event = {"summary": "Budget review", "start": at(end - dt.timedelta(hours=1)), "end": at(end)}
    asked = []
    monkeypatch.setattr("toby.connectors.calendar._events", lambda a, b: asked.append(1) or [event])
    monkeypatch.setattr(chat.tools, "may_alone", lambda name, cfg: name == "calendar_agenda" and allowed)
    monkeypatch.setattr(chat.threading, "Thread", lambda target, **k: SimpleNamespace(start=target))
    job(cfg, desk, took=5)
    assert ('"Budget review" is over. How did it go?' in [m.text for m in shown]) is asks and bool(asked) is allowed


@pytest.fixture
def agenda(monkeypatch):
    """The calendar: agenda.look() is the worker thread's work, done when the test says so."""
    agenda = SimpleNamespace(events=[], look=lambda: None)
    monkeypatch.setattr("toby.connectors.calendar._events", lambda a, b: [
        e for e in agenda.events if dt.datetime.fromisoformat(e["end"]["dateTime"]) > a.astimezone()
        and dt.datetime.fromisoformat(e["start"]["dateTime"]) < b.astimezone()])
    monkeypatch.setattr(chat.tools, "may_alone", lambda name, cfg: True)
    monkeypatch.setattr(chat.threading, "Thread",
                        lambda target, **k: SimpleNamespace(start=lambda: setattr(agenda, "look", target)))
    return agenda


@pytest.mark.parametrize("starts, ends, more, silent", [
    (-30, 30, {}, True), (0.5, 30, {}, True), (30, 60, {}, False), (-30, 30, {"transparency": "transparent"}, False)])
def test_silent_in_a_meeting(cfg, desk, shown, agenda, starts, ends, more, silent):
    start, end = (NOON + dt.timedelta(minutes=m) for m in (starts, ends))
    agenda.events = [{"summary": "Budget review", "start": at(start), "end": at(end), **more}]
    chat.job_done("sort my downloads", 120, cfg)
    agenda.look()
    desk.later(31)
    for _ in range(100):
        chat.tick(cfg, False)
        desk.later(1)
    assert len(shown) == (not silent)


def test_silent_in_a_call(cfg, desk, shown, monkeypatch):
    monkeypatch.setattr(winapi, "mic_in_use", lambda: True)
    job(cfg, desk, 100)
    assert shown == []


def test_no_chat_before_the_calendar_answered(cfg, desk, shown, agenda):
    job(cfg, desk, 20)
    assert shown == []
    agenda.look()
    chat.tick(cfg, False)
    assert len(shown) == 1


def test_no_look_at_the_calendar_when_chat_is_off_or_offline(cfg, desk, shown, monkeypatch):
    asked = []
    monkeypatch.setattr("toby.connectors.calendar._events", lambda a, b: asked.append(1) or 1 / 0)
    monkeypatch.setattr(chat.tools, "may_alone", lambda name, cfg: True)
    monkeypatch.setattr(chat.threading, "Thread", lambda target, **k: SimpleNamespace(start=target))
    cfg["starts_talking"] = "off"
    job(cfg, desk)
    assert not asked
    cfg["starts_talking"] = "often"
    job(cfg, desk, took=5)
    assert asked and shown[0].text in chat.CURIOUS  # offline: just another reason


@pytest.mark.parametrize("fact, day", [  # today is Tuesday 5 March 2030
    ("my exam is on Friday", "2030-03-08"), ("the trip starts tomorrow", "2030-03-06"), ("my move is on Tuesday", "2030-03-12"),
    ("Ana's birthday is on May 3rd", "2030-05-03"), ("the wedding is on 2 March", "2031-03-02"),
    ("Your interview is Friday", "2030-03-08"), ("Your exam is today", "2030-03-05"), ("I parked on level 3 today", ""),
    ("I play tennis every Friday", ""), ("I work from home on Fridays", ""), ("I like tea", ""), ("may 40", ""),
    ("the party was on Friday", "")])
def test_the_day_a_memory_is_about(desk, monkeypatch, fact, day):
    monkeypatch.setattr(memory.dt, "date", chat.dt.date)
    assert memory.day_in(fact) == day


def test_on_its_day_toby_asks_once(cfg, desk, shown, assistant):
    assistant.handle("remember that my exam is on Friday")
    job(cfg, desk, took=5)
    assert "exam" not in shown.pop().text
    chat.close()
    desk.now = NOON + dt.timedelta(days=3)
    job(cfg, desk, took=5)
    assert [m.text for m in shown] == ["You told me about this, and it's today: my exam is on Friday. How are you feeling "
                                       "about it?"]
    chat.close()
    desk.later(3 * 3600)
    job(cfg, desk, took=5)
    assert "exam" not in shown[1].text


@pytest.mark.parametrize("said, days, asks", [
    ("my interview is on Friday", 4, 'On Tuesday you told me: "my interview is on Friday". How did it go?'),
    ("my interview is tomorrow", 2, 'On Tuesday you told me: "my interview is tomorrow". How did it go?'),
    ("my exam is on 20 March", 16, 'You told me: "my exam is on 20 March". How did it go?'),
    ("my interview is on Friday", 7, None), ("I like tea", 4, None)])
def test_how_did_it_go_once(cfg, desk, shown, assistant, said, days, asks):
    assistant.handle(f"remember that {said}")
    for later in (days, days + 1):
        desk.now = NOON + dt.timedelta(days=later)
        job(cfg, desk, took=5)
        chat.close()
    assert [m.text for m in shown if "told me" in m.text] == [asks] * bool(asks)


def test_a_day_mentioned_in_a_chat_is_followed_up_only_after_your_yes(cfg, desk, shown, assistant, ai, monkeypatch):
    prompts, aside = [], type(assistant.brain).aside
    monkeypatch.setattr("toby.brain.Brain.aside", lambda self, system, data, max_tokens: prompts.append(system)
                        or aside(self, system, data, max_tokens))
    for fact, yes in (("Your interview is today.", True), ("Your exam is tomorrow.", False)):
        ai.says("Good luck.", remember=fact)
        assistant.handle("let's chat")
        chat.offer()
        buddy.accept(buddy.current()) if yes else buddy.answer(buddy.current(), False)
        chat.close()
    assert "end with that day" in prompts[0]
    shown.clear()
    desk.now = NOON + dt.timedelta(days=2)
    job(cfg, desk, took=5)
    assert [m.text for m in shown] == ['On Tuesday you told me: "Your interview is today". How did it go?']


def test_a_held_back_follow_up_is_not_lost(cfg, desk, shown, assistant):
    assistant.handle("remember that my interview is tomorrow")
    desk.now = NOON + dt.timedelta(days=2)
    cfg["nudge_never"] = ["chat"]
    job(cfg, desk, took=5)
    assert shown == [] and memory.to_follow_up()
    cfg["nudge_never"] = []
    job(cfg, desk, took=5)
    assert "How did it go?" in shown[0].text and not memory.to_follow_up()
    assert assistant.handle("why did you say that?")[0].endswith("the day in it has just passed.")
    memory.change(1, "my interview is on 6 March")
    assert "asked" not in memory.facts()[0]
    memory.forget("interview")
    assert not any(b"interview" in p.read_bytes() for p in (chat.CHAT_FILE, buddy.STATE_FILE, memory.MEMORY_FILE, memory.DETAILS_FILE))


def test_he_goes_on_with_what_you_talked_about(cfg, desk, shown, assistant, ai):
    ai.says("Nice color.", about="painting your room")
    ai.says("Take your time.", about="painting your room red.")
    assistant.handle("let's chat")
    assistant.handle("I'm painting my room red, it takes forever")
    chat.close()
    job(cfg, desk, took=5)
    assert "painting" not in shown.pop().text  # you just had it about that
    chat.close()
    desk.later(5 * 3600)
    ai.says("Hi.")
    assistant.handle("let's chat")
    assert ai.seen[-1]["earlier"] == ["painting your room red"]
    chat.close()
    job(cfg, desk, took=5)
    assert shown[-1].text == "You told me about painting your room red. How's that going?"
    assert "a few words" in assistant.handle("why did you ask that?")[0]
    assert not chat._topics()  # once is enough


@pytest.mark.parametrize("more", [{"remember": "Your room is red."}, {}])
def test_a_topic_is_not_kept_with_a_fact_or_off_the_record(desk, assistant, ai, more):
    chat.start("let's chat") if more else chat.record("just between us")
    ai.says("Nice.", about="painting your room", **more)
    assistant.handle("I'm painting my room red")
    assert not chat._topics()


def test_topics_can_be_forgotten_and_get_old(cfg, desk, assistant):
    talk = chat.Talk(False)
    for about in ("painting your room", "learning to swim"):
        chat._keep_topic(chat.Talk(False), about)
    assert assistant.handle("forget about painting")[0] == "Forgotten: painting your room."
    assert "nothing matched" in assistant.run_tool("memory", {"action": "forget", "fact": " "})
    assert "swim" in assistant.run_tool("memory", {"action": "forget", "fact": "swim"}) and not chat._topics()
    assert not buddy.undoable(buddy.actions()[-1]["id"]) and memory.facts() == []
    chat._keep_topic(talk, "learning to cook")
    chat._keep_topic(talk, "learning to cook rice")
    assert [t["about"] for t in chat._topics()] == ["learning to cook rice"]
    desk.later(chat.TOPIC_OLD)
    assert not chat._topics()


# ---- getting to know you -------------------------------------------------------------------------

@pytest.fixture
def curious(cfg, desk, shown, monkeypatch):
    """Toby wants to know something; he has no other reason to talk."""
    monkeypatch.setattr(chat, "reasons", lambda *a: [])
    monkeypatch.setattr(chat, "_about_you", ABOUT_YOU)
    return shown


def test_he_asks_about_an_empty_part_once_a_day(cfg, desk, curious):
    memory.remember("You live in Pune", section="Basics")
    for _ in range(3):
        job(cfg, desk)
        chat.close()
        desk.later(3600)
    assert [m.kind for m in curious] == ["asking about: Work and projects"]
    assert curious[0].text in chat.QUESTIONS["Work and projects"] and buddy.nudges_today() == 0
    desk.now = NOON + dt.timedelta(days=1)
    job(cfg, desk)
    assert len(curious) == 2 and curious[1].text != curious[0].text


def test_no_questions_when_he_knows_it_all_or_may_not_learn(cfg, desk, curious):
    cfg["learn"] = False
    job(cfg, desk)
    cfg["learn"] = True
    for n, part in enumerate(memory.SECTIONS):
        memory.remember(f"You have fact number {n}", section=part)
    job(cfg, desk)
    assert curious == []


@pytest.mark.parametrize("fact, saved", [("You live in Pune.", True), ("Your doctor is in Pune.", False), ("You live in Goa.", False)])
def test_your_answer_goes_into_that_part_of_the_file(cfg, desk, curious, assistant, ai, fact, saved):
    job(cfg, desk)
    ai.says("Nice city.", remember=fact)
    said = "I live in Pune, near my doctor"
    assert assistant.handle(said) == ("Nice city.", True) and ai.seen[0]["getting_to_know"] == "Basics"
    chat.offer()
    assert memory.sections()["Basics"] == (["You live in Pune"] if saved else [])
    if saved:
        assert curious[-1].text == "Learned: You live in Pune." and buddy.undo()[1] and not memory.facts()
    elif "doctor" in fact:  # private: he asks first
        assert buddy.current().kind == "remember"
    ai.says("Good.", remember="You have a cat.")  # what you mention after it isn't about that part
    assistant.handle("I have a cat too")
    assert "getting_to_know" not in ai.seen[1]


def test_what_the_file_gets_comes_with_the_question(cfg, desk, curious, assistant):
    job(cfg, desk)
    assert "MEMORY page" in assistant.handle("why did you ask that?")[0]


@pytest.mark.parametrize("said, never, chats", [("not now", False, True), ("never", True, True), ("no, never ask me that again", True, True),
                                                ("leave me alone", False, False)])
def test_not_now_and_never_are_for_that_question(cfg, desk, curious, said, never, chats):
    job(cfg, desk)
    assert orchestrator.route(said, Runner(None, None))[0] == "chat"
    assert not chat.talking() and not buddy.current()
    assert cfg["nudge_never"] == (["asking about: Basics"] if never else [])
    assert buddy.notify("How are you?", "chat") is chats
    chat.close()
    desk.now = NOON + dt.timedelta(days=1)
    job(cfg, desk)
    assert curious[-1].kind == ("asking about: Work and projects" if never else "asking about: Basics")


def test_the_buttons_do_the_same(ov, desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(chat, "reasons", lambda *a: [])
    monkeypatch.setattr(chat, "_about_you", ABOUT_YOU)
    buddy.start(ov._on_buddy, ov.cfg)
    job(ov.cfg, desk)
    assert chat.talking().lines[0]["said"] in ov.spoken
    ov._answer_nudge(buddy.current(), True)
    assert not chat.talking() and ov.cfg["nudge_never"] == ["asking about: Basics"]
    ov._show_settings()
    assert "asking about: Basics" in texts(ov)


# ---- off the record ------------------------------------------------------------------------------------

def say(o, text):
    submit(o, text)
    assert wait_until(o, lambda: not o.runner.active() and not o.busy and o.typing is None)


@pytest.mark.parametrize("said, off", [
    ("just between us", True), ("Let's keep this between us", True), ("off the record please", True),
    ("can we talk off the record?", True), ("Toby, this is off the record", True),
    ("the deal between us and them", False), ("find my notes on the record", False)])
def test_going_off_the_record(desk, said, off):
    kind, reply = orchestrator.route(said, Runner(None, None))
    assert chat.off_record() is off and (kind == "private" and "Groq" in reply if off else reply is None)


def test_nothing_said_off_the_record_is_kept(ov, desk, ai, pc):  # noqa: F811
    memory.remember("you are allergic to nuts")
    before = {p: p.read_bytes() for p in config.HOME.rglob("*") if p.is_file()}
    say(ov, "just between us")
    ai.says("That sounds hard.", remember="You want to quit your job.")
    say(ov, "I want to quit my xylophone job")
    assert "memories" not in ai.seen[0] and "name" not in ai.seen[0] and "That sounds hard." in texts(ov)
    assert not buddy.current()  # no "shall I remember that?"
    ai.says("", request=True)
    say(ov, "open spotify and mail my xylophone teacher")
    assert "no jobs off the record" in texts(ov) and not pc.launched
    assert "xylophone" not in str([vars(t) for t in ov.runner.tasks]) and ov.assistant.last_request == ""
    after = {p: p.read_bytes() for p in config.HOME.rglob("*") if p.is_file()}
    assert not any(b"xylophone" in data or b"quit" in data for data in after.values()) and before.keys() <= after.keys()
    desk.later(5 * 3600)
    assert chat.off_record()  # it never ends by itself
    say(ov, "back on the record")
    assert not chat.off_record() and not chat.talking()


def test_words_still_on_their_way_when_it_ends_stay_private(desk, assistant, monkeypatch):
    chat.record("just between us")
    task = SimpleNamespace(secret="my secret", text=chat.HIDDEN, slot=True, steps=[], private=False)
    monkeypatch.setattr("toby.tasks.current", lambda: task)
    chat.record("back on the record")
    assert assistant.handle("my secret") == ("", True)  # not a normal request: the AI isn't asked, nothing is saved
    assert assistant.last_request == ""


def test_bye_ends_it_too(desk):
    chat.record("just between us")
    assert orchestrator.route("bye", Runner(None, None))[0] == "private" and not chat.off_record()


def test_the_words_leave_the_screen_when_its_over(hud_ov, desk, ai):  # noqa: F811
    o = hud_ov
    say(o, "just between us")
    ai.says("Your zebra is safe with me.")
    say(o, "I have a zebra")
    o.hud._watch_tasks()
    assert "zebra" in texts(o) and "zebra" not in " ".join(o.history)
    say(o, "back on the record")
    o.hud._watch_tasks()
    for page in ("overview", "tasks", "skills", "log"):
        o.hud.set_page(page)
        o.hud._frame()
        assert "zebra" not in page_text(o.hud)
    assert "zebra" not in texts(o) and "zebra" not in str(o.hud.activity)


# ---- "why did you say that?" ---------------------------------------------------------------------------

def test_why_an_opener(cfg, desk, shown, assistant):
    job(cfg, desk, took=300)
    for ask in ("Why did you say that?", "why did you ask me that", "What made you ask that?"):
        assert assistant.handle(ask) == ("Because the job you gave me took a while, and I wanted to know if it turned out right.", True)
    assistant.handle("open spotify")
    assert chat.why("why did you say that") is None  # that wasn't the last thing any more


def test_every_reason_can_be_explained(desk, monkeypatch):
    memory.remember("my exam is on 5 March")
    monkeypatch.setattr(chat.memory, "facts", lambda: [{"fact": "x", "on": "2030-03-05", "added": "2030-03-01"},
                                                       {"fact": "y", "on": "2030-03-04", "added": "2030-03-01"}])
    chat._gone = 1e6
    chat._keep_topic(chat.Talk(False), "painting your room")
    desk.later(chat.TOPIC_REST)
    chat._meeting, chat._job = ("Budget", desk.now), ("sort my downloads", 0.0)
    kinds = {kind for moment in MOMENTS for _, kind, _ in chat.reasons(moment, 1e6)}
    assert kinds | {"getting to know"} == set(chat.BECAUSE)


def test_why_a_chat_answer(desk, assistant, ai):
    memory.remember("your sister is called Ana")
    memory.remember("you like tea")
    ai.says("Is Ana coming along?")
    assistant.handle("let's chat")
    said = assistant.handle("why did you say that?")[0]
    assert "your sister is called Ana" in said and "tea" not in said and len(ai.seen) == 1
    ai.says("Sounds like fun.")
    assistant.handle("we're going to the beach")
    assert "don't see any of my memories" in assistant.handle("why did you say that?")[0]
    assert chat.talking()


def test_why_off_the_record_used_no_memory(desk, assistant, ai):
    memory.remember("your sister is called Ana")
    chat.record("just between us")
    ai.says("Ana sounds nice.")
    assistant.handle("I like Ana")
    assert "don't see any of my memories" in assistant.handle("why did you say that")[0]


def test_why_a_normal_answer(assistant):
    memory.remember("my boss is called Kim")
    memory.remember("my sister is called Ana")
    assistant.brain.ask = lambda text: "I'd send it to Kim first."
    assistant.handle("who should see the report")
    said = assistant.handle("why did you say that?")[0]
    assert "my boss is called Kim" in said and "Ana" not in said and "You said:" not in said
    assistant.brain.ask = lambda text: "Paris."
    assistant.handle("what is the capital of France")
    assert "don't see any of my memories" in assistant.handle("why did you say that?")[0]


# ---- an opinion, not a yes-man ----------------------------------------------------------------------------

def test_the_ai_is_told_to_have_an_opinion_and_gets_the_thread(desk, assistant, ai, monkeypatch):
    prompts, aside = [], type(assistant.brain).aside
    monkeypatch.setattr("toby.brain.Brain.aside", lambda self, system, data, max_tokens: prompts.append(system)
                        or aside(self, system, data, max_tokens))
    for i in range(10):
        ai.says(f"Answer {i}.")
        assistant.handle("let's chat" if not i else f"line {i}")
    assert "say so kindly" in prompts[0] and "keep the chat going" in prompts[0]
    chat_so_far = [line["said"] for line in ai.seen[-1]["chat"]]
    assert chat_so_far[-3:] == ["line 8", "Answer 8.", "line 9"] and len(chat_so_far) <= chat.KEEP_LINES + 1


@pytest.mark.parametrize("written, said", [
    ("Great question! I'd paint it red.", "I'd paint it red."),
    ("You're absolutely right. Red is loud, though.", "Red is loud, though."),
    ("Okay. Don’t go yet!", "Okay."), ("Leaving so soon? I'll miss you.", "Fair enough."),
    ("Before you go, tell me more. Enjoy the walk.", "Enjoy the walk."), ("I'd be so lonely without you.", "Fair enough."),
    ("One more thing: what's your plan?", "Fair enough."),
    ("I don't agree: blue is calmer. The right wall is fine.", "I don't agree: blue is calmer. The right wall is fine."),
    ("Your sister is right about that.", "Your sister is right about that."),
    ("I don't go there often.", "I don't go there often."), ("Good. I missed the news.", "Good. I missed the news.")])
def test_flattery_and_guilt_are_cut_out(desk, assistant, ai, written, said):
    ai.says(written)
    assert assistant.handle("let's chat")[0] == said


def test_never_two_questions_in_a_row(desk, assistant, ai):
    said = []
    for written in ("Hi. How was the trip?", "Sounds nice. Where did you stay?", "I like Rome. Did you?", "Why?"):
        ai.says(written)
        said.append(assistant.handle("so" if said else "let's chat")[0])
    assert said == ["Hi. How was the trip?", "Sounds nice.", "I like Rome. Did you?", "Fair enough."]


def test_no_question_after_an_opener_with_one(cfg, desk, shown, assistant, ai):
    job(cfg, desk)
    ai.says("Glad to hear it. What's next?")
    assert "?" in shown[0].text and assistant.handle("pretty good")[0] == "Glad to hear it."


# ---- end of day ----------------------------------------------------------------------------------------------

def test_end_of_day_chat_is_off_until_you_turn_it_on(ov, desk):  # noqa: F811
    seen = []
    buddy.start(seen.append, ov.cfg)
    wrap.deliver(ov.cfg, [])
    assert [m.kind for m in seen] == ["wrap"] and not chat.talking()
    ov._show_settings()
    ov._toggle_day_chat()
    assert config.load()["day_chat"] and config.load()["day_wrap"] == "18:00"
    wrap.deliver(ov.cfg, [])
    assert [m.kind for m in seen][-2:] == ["wrap", "day chat"] and chat.talking()
    ov._toggle_day_chat()
    assert not config.load()["day_chat"] and config.load()["day_wrap"] == "18:00"


def test_leaving_the_end_of_day_chat_is_just_okay(cfg, desk, shown):
    chat.end_of_day()
    assert orchestrator.route("not now", Runner(None, None)) == ("chat", "Okay.")


def test_the_end_of_day_does_not_break_off_the_record(cfg, desk, shown):
    chat.record("just between us")
    chat.end_of_day()
    assert chat.off_record() and shown == []


@pytest.fixture
def planned(cfg, desk, shown, assistant, ai):
    """At 18:00 you told Toby what comes first tomorrow."""
    cfg["day_chat"], cfg["starts_talking"] = True, "off"
    desk.now = NOON.replace(hour=18)
    chat.end_of_day()
    ai.says("Sounds like a full day.", tomorrow="call the bank.")
    said, _ = assistant.handle("busy. tomorrow I'll call the bank first")
    assert said == "Sounds like a full day. I'll bring this up tomorrow: call the bank." and ai.seen[0]["day_over"] is True
    chat.close()
    shown.clear()
    return shown


def test_your_plan_comes_back_once_the_next_morning(cfg, desk, planned):
    chat.tick(cfg, False)
    desk.now = NOON.replace(hour=7) + dt.timedelta(days=1)
    chat.tick(cfg, False)
    assert planned == []  # quiet hours
    desk.now = desk.now.replace(hour=9)
    desk.idle = 999
    chat.tick(cfg, False)
    assert planned == []  # nobody there
    desk.idle = 5
    for _ in range(5):
        chat.tick(cfg, False)
    assert [m.text for m in planned] == ["Yesterday you said you'd start today with this: call the bank."]
    assert "bank" not in chat.CHAT_FILE.read_text("utf-8")


@pytest.mark.parametrize("days, on", [(2, True), (1, False)])
def test_an_old_plan_is_forgotten(cfg, desk, planned, days, on):
    cfg["day_chat"] = on
    desk.now += dt.timedelta(days=days)
    chat.tick(cfg, False)
    assert planned == [] and "bank" not in chat.CHAT_FILE.read_text("utf-8")


def test_a_normal_chat_keeps_no_plan(desk, assistant, ai):
    ai.says("Good luck.", tomorrow="call the bank")
    assert assistant.handle("let's chat")[0] == "Good luck." and not chat.CHAT_FILE.exists()
