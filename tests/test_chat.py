"""Casual chat: the clock, the desktop and the AI are all pretend."""

import datetime as dt
import json
from types import SimpleNamespace

import pytest
from test_overlay import hud_ov, ov, stub_window_manager, submit, texts, wait_until  # noqa: F401  (ov, hud_ov: fixtures)

from toby import buddy, chat, config, winapi

NOON = dt.datetime(2030, 3, 5, 12, 0)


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
        monkeypatch.setattr(module.time, "time", lambda: desk.now.timestamp())
    monkeypatch.setattr(winapi, "idle_seconds", lambda: desk.idle)
    monkeypatch.setattr(winapi, "front_window", lambda: winapi.Front(1, desk.front, False))
    monkeypatch.setattr(buddy, "sharing_screen", lambda: desk.sharing)
    return desk


@pytest.fixture
def shown(cfg, desk):
    """What Toby said unasked, with chats switched on."""
    cfg["chattiness"] = "chatty"
    seen = []
    buddy.start(seen.append, cfg)
    return seen


def job(cfg, desk, wait=10, working=False):
    """A job finishes, and `wait` seconds go by."""
    chat.job_done()
    for _ in range(wait):
        desk.later(1)
        chat.tick(cfg, working)


@pytest.fixture
def ai(monkeypatch):
    """ai.says(answer, …) queues the AI's answers; ai.seen is what it was given."""
    ai = SimpleNamespace(seen=[], answers=[])

    def says(say, **more):
        ai.answers.append(json.dumps({"say": say, "request": False, **more}))

    def aside(self, system, data, max_tokens):
        ai.seen.append(data)
        answer = ai.answers.pop(0)
        return SimpleNamespace(message=SimpleNamespace(content=answer() if callable(answer) else answer))

    monkeypatch.setattr("toby.brain.Brain.aside", aside)
    ai.says = says
    return ai


# ---- when Toby may start one ----------------------------------------------------------------

def test_off_until_you_turn_it_on(cfg, desk, shown):
    assert config.DEFAULTS["chattiness"] == "off"
    cfg["chattiness"] = "off"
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
    assert [m.kind for m in shown] == ["chat"] and not shown[0].asked and buddy.nudges_today() == 1


@pytest.mark.parametrize("bad", [
    {"front": "winword.exe", "idle": 1.0}, {"sharing": True}, {"idle": 500.0}, {"working": True}, {"focus": True},
    {"now": NOON.replace(hour=22)}, {"now": NOON.replace(hour=6)}])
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


@pytest.mark.parametrize("level, a_day", [("sometimes", 1), ("chatty", 3)])
def test_how_often(cfg, desk, shown, level, a_day, monkeypatch):
    cfg["chattiness"], cfg["nudge_budget"] = level, 10
    monkeypatch.setattr(chat, "OPENERS", {"job": [f"text {i}" for i in range(500)]})
    for _ in range(18):  # a job every half hour, 12:00 to 21:00
        job(cfg, desk)
        chat.close()
        desk.later(1800)
    assert len(shown) == a_day
    desk.now = NOON + dt.timedelta(days=1)
    job(cfg, desk)
    assert len(shown) == a_day + 1


def test_the_daily_budget_and_never_count(cfg, desk, shown):
    cfg["nudge_budget"] = 0
    job(cfg, desk)
    cfg["nudge_budget"], cfg["nudge_never"] = 3, ["chat"]
    job(cfg, desk)
    assert shown == [] and not chat.talking()


@pytest.mark.parametrize("start, end, hour, quiet", [
    ("21:00", "08:00", 23, True), ("21:00", "08:00", 7, True), ("21:00", "08:00", 8, False), ("12:00", "13:00", 12, True),
    ("12:00", "13:00", 13, False), ("09:00", "09:00", 9, False)])
def test_quiet_hours(desk, start, end, hour, quiet):
    desk.now = NOON.replace(hour=hour)
    assert chat.quiet_now({"quiet_from": start, "quiet_to": end}) is quiet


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


def test_an_answer_without_json_is_still_an_answer(desk, assistant, ai):
    ai.answers += ["Hello there.", "{broken"]
    assert assistant.handle("let's chat")[0] == "Hello there."
    assert "lost my thread" in assistant.handle("so")[0]


def test_chat_counts_in_the_token_budget(desk, cfg, assistant, ai):
    config.add_usage(cfg["daily_token_budget"])
    said, ok = assistant.handle("let's chat")
    assert not ok and "token budget" in said and not ai.seen


def test_not_now_button_ends_it_and_settings(ov, desk, ai):  # noqa: F811
    buddy.start(ov._on_buddy, ov.cfg)
    ov._show_settings()
    ov._cycle_chat()
    assert config.load()["chattiness"] == "sometimes" and "Quiet hours" in texts(ov)
    ov._move_quiet("quiet_from", 30)
    ov._move_quiet("quiet_to", -30)
    assert (ov.cfg["quiet_from"], ov.cfg["quiet_to"]) == ("21:30", "07:30")
    job(ov.cfg, desk)
    assert chat.talking()
    ov._answer_nudge(buddy.current(), False)
    assert not chat.talking()
    ov._cycle_chat()
    ov._cycle_chat()
    assert ov.cfg["chattiness"] == "off"
