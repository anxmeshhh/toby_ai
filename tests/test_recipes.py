"""Recipes: what the AI did once is replayed without it. The AI here is a script."""

import os

import pytest
from test_overlay import hud_ov, ov, stub_window_manager  # noqa: F401  (ov, hud_ov: fixtures)

from toby import buddy, config, core, recipes, tasks, tools

ASK = "open spotify and turn the volume to 30"
STEPS = [("open_app", {"name": "spotify"}), ("media_keys", {"action": "set_volume", "level": 30})]


@pytest.fixture
def toby(cfg, events, monkeypatch):
    """An assistant whose AI does the steps in toby.plan and notes each time it's asked."""
    a = core.Assistant(cfg, events)
    a.plan, a.asked, a.clock = STEPS, [], 1_000_000.0
    monkeypatch.setattr(recipes.time, "time", lambda: a.clock)

    def ask(text):
        a.asked.append(text)
        for name, args in a.plan:
            a.brain.run_tool(name, args)
        return "from the AI"

    a.brain.ask = ask

    def later(text):
        a.clock += 3600
        return a.handle(text)

    a.later = later
    return a


def test_a_job_that_worked_needs_no_ai_next_time(toby, pc):
    assert toby.later(ASK) == ("from the AI", True)
    pc.launched.clear()
    said, ok = toby.later("Hey Toby, please open Spotify and then turn the volume to 30!")
    assert ok and said == "Done, the same way as last time: opening spotify, then setting volume to 30%."
    assert len(toby.asked) == 1 and len(pc.launched) == 1
    recipe = next(iter(recipes.saved().values()))
    assert (recipe["worked"], recipe["failed"]) == (2, 0)


def test_two_quick_changes_are_both_seen(tmp_path):
    file = tmp_path / "a.json"
    file.write_text('{"n": 1}')
    when = file.stat().st_mtime_ns
    assert config.cached_json(file) == {"n": 1}
    file.write_text('{"n": 2}')
    os.utime(file, ns=(when, when))  # the same clock tick, and the same size
    assert config.cached_json(file) == {"n": 2}


def test_other_numbers_and_names_are_other_requests(toby):
    toby.later(ASK)
    toby.later(ASK.replace("30", "50"))
    toby.later(ASK.replace("spotify", "word"))
    assert len(toby.asked) == 3


def test_asking_again_right_away_means_it_was_wrong(toby):
    toby.later(ASK)
    toby.plan = [("open_app", {"name": "word"}), ("media_keys", {"action": "mute"})]
    toby.clock += 10
    toby.handle(ASK)
    assert len(toby.asked) == 2 and next(iter(recipes.saved().values()))["steps"][0] == ["open_app", {"name": "word"}]
    toby.clock += 10
    assert toby.handle("do that again")[0].startswith("Done, the same way")  # but this asks for exactly that


def test_permissions_still_decide(toby, events, monkeypatch):
    monkeypatch.setitem(tools.TOOLS["close_app"], "fn", lambda name: "closed")
    toby.plan = [("open_app", {"name": "spotify"}), ("close_app", {"name": "word"})]
    ask = "open spotify and close word"
    toby.later(ask)
    toby.cfg["permissions"] = {"open_app": "off"}
    said, _ = toby.later(ask)
    assert "You turned off open app" in said and len(toby.asked) == 1
    toby.cfg["permissions"] = {"open_app": "ask"}
    events.allow = False
    assert toby.later(ask) == ("Okay, I won't.", True)
    assert next(iter(recipes.saved().values()))["failed"] == 0  # your no is not a failure


def test_the_ai_finishes_what_fails_and_two_failures_retire_it(toby, monkeypatch):
    toby.later(ASK)
    monkeypatch.setitem(tools.TOOLS["media_keys"], "fn", lambda action, level=0: 1 / 0)
    toby.plan = []
    assert toby.later(ASK) == ("from the AI", True)
    assert toby.asked[-1] == (f"{ASK}\n(already done, don't repeat: opening spotify. "
                              "this didn't work just now: setting volume to 30%)")
    toby.later(ASK)
    recipe = next(iter(recipes.saved().values()))
    assert recipes.retired(recipe) and recipe["failed"] == 2
    toby.later(ASK)
    assert toby.asked[-1] == ASK  # retired: straight to the AI


@pytest.mark.parametrize("ask, trace", [
    ("open spotify and close it", [("open_app", {"name": "spotify"}, "ok"), ("close_app", {"name": "spotify"}, "ok")]),
    ("open spotify and tell me my battery", [("open_app", {"name": "spotify"}, "ok"), ("system_status", {}, "76%")]),
    ("open spotify and word", [("open_app", {"name": "spotify"}, "ok"), ("open_app", {"name": "word"}, "error: no")]),
    ("mute and restart", [("media_keys", {"action": "mute"}, "ok"), ("run_command", {"command": "x"}, "ok")]),
    ("find my resume and mute", [("find_files", {"name": "resume"}, "C:\\r.pdf"), ("media_keys", {"action": "mute"}, "")]),
    ("message mom something nice and mute",  # the AI wrote the text
     [("compose", {"target": "whatsapp", "to": "1", "body": "Love you"}, ""), ("media_keys", {"action": "mute"}, "")]),
    ("open my project and mute",  # the path came from somewhere else, so it may not be the same next time
     [("open_path", {"path": "D:\\work"}, "ok"), ("media_keys", {"action": "mute"}, "")]),
    ("open the college site and mute",
     [("open_web", {"url": "https://vit.ac.in"}, "ok"), ("media_keys", {"action": "mute"}, "")])])
def test_jobs_that_are_not_safe_to_repeat(ask, trace):
    recipes.learn(ask, trace)
    assert recipes.saved() == {}


def test_one_step_needs_the_ai_only_once_too(toby, monkeypatch):
    closed = []
    monkeypatch.setitem(tools.TOOLS["close_app"], "fn", lambda name: closed.append(name) or "asked notepad.exe to close")
    toby.plan = [("close_app", {"name": "notepad"})]
    assert "from the AI" in toby.later("close notepad")[0]
    assert toby.later("close notepad please")[0] == "Done, the same way as last time: closing notepad."
    assert closed == ["notepad"] * 2 and len(toby.asked) == 1


def test_an_answer_to_tobys_question_is_no_request(toby):
    toby.plan = [("open_app", {"name": "spotify"})]
    toby._asked = ("Which one do you mean?", recipes.time.time())
    toby.handle("run spotify")
    assert toby.asked and recipes.saved() == {}


CLOSE = ("close_app", {"name": "notepad"}, "asked notepad.exe to close; it may still be open, for example to ask about saving")


@pytest.mark.parametrize("ask, step, reply", [
    ("close notepad", CLOSE, "I've asked Notepad to close; it may still be open to ask about saving."),
    ("volume 50", ("media_keys", {"action": "set_volume", "level": 50}, "pressed the volume keys"), "Volume's at 50. Enjoy!"),
    ("search youtube for lofi", ("open_web", {"query": "lofi", "site": "youtube"}, "opened it"), "Searching YouTube for lofi."),
    ("remind me to call mom in 10 min", ("set_timer", {"minutes": 10, "label": "call mom"}, "timer set, ends at 7:40 PM"),
     "I'll remind you at 7:40 PM to call mom.")])
def test_one_step_is_learned(ask, step, reply):
    recipes.learn(ask, [step], reply)
    assert [r["steps"] for r in recipes.saved().values()] == [[list(step[:2])]]


@pytest.mark.parametrize("ask, step, reply", [
    ("close notepad what is 5 times 5", CLOSE, "Closed. That's 25."),  # a question
    ("close notepad with a joke", CLOSE, "Closed. Why did the scarecrow win an award? He was outstanding."),
    ("close notepad and mute", CLOSE, "Closed."),  # a second job
    ("close notepad", CLOSE, "I couldn't close Notepad."),
    ("close notepad", ("close_app", {"name": "notepad"}, f"{tasks.CHANGED}: \"no, word\"."), "Closed."),  # it never ran
    ("now notepad", CLOSE, "Closed."),  # "close" came from the conversation
    ("notepad too", CLOSE, "Closed."),
    ("close the window", CLOSE, "Closed."),  # another one next time
    ("song name", ("media_keys", {"action": "whats_playing"}, "That's Believer"), "Believer."),
    ("remind me at 8 pm to call mom", ("set_timer", {"minutes": 95, "label": "call mom"}, "ends at 8:00 PM"), "Okay."),
    ("remind me at 5 to call mom", ("set_timer", {"minutes": 5, "label": "call mom"}, "ends at 5:00 PM"), "Okay.")])
def test_one_step_that_is_not_safe_to_repeat(ask, step, reply):
    recipes.learn(ask, [step], reply)
    assert recipes.saved() == {}


def test_a_search_that_led_to_a_file_is_skipped_next_time():
    found = "C:\\Users\\me\\resume_2026.pdf\nC:\\Users\\me\\resume_old.pdf"
    recipes.learn("open my resume and mute", [
        ("set_timer", {}, "error: invalid arguments: minutes is required"), ("find_files", {"name": "resume"}, found),
        ("open_path", {"path": "C:\\Users\\me\\resume_2026.pdf"}, "ok"), ("media_keys", {"action": "mute"}, "ok")])
    assert [s[0] for s in recipes.saved()["open resume mute"]["steps"]] == ["open_path", "media_keys"]


def test_text_you_dictated_is_kept():
    body = {"target": "whatsapp", "to": "4477", "body": "I'll be late"}
    recipes.learn("mute and message mom I'll be late", [("media_keys", {"action": "mute"}, ""), ("compose", body, "")])
    assert next(iter(recipes.saved().values()))["steps"][1] == ["compose", body]


def test_delete_and_undo_on_the_skills_page(hud_ov):  # noqa: F811
    hud_ov.cfg["hud_after_open"] = "full"
    recipes.learn(ASK, [(*s, "ok") for s in STEPS])
    h, (key,) = hud_ov.hud, recipes.saved()
    h.set_page("skills")
    h._frame()
    shown = [h.c.itemcget(i, "text") for i in h.c.find_withtag("live") if h.c.type(i) == "text"]
    assert "worked 1 of 1" in shown and h.c.tag_bind(f"recdel_{key.encode().hex()}", "<Button-1>")
    recipes.delete(key)
    assert recipes.saved() == {}
    assert buddy.undo()[1] and list(recipes.saved()) == [key]
    recipes.RECIPES_FILE.write_text("[]", "utf-8")
    assert recipes.saved() == {}


@pytest.mark.parametrize("answer, learned", [
    ("go ahead. Do the steps now, with exactly these args.", True),
    ("go ahead, except step 2: the user skipped that. Do the steps now, with exactly these args.", False),
    ("error: the user declined the plan.", False)])
def test_a_plan_you_agreed_to_is_not_a_step(answer, learned):
    recipes.learn(ASK, [("plan", {"steps": []}, answer), *((name, args, "ok") for name, args in STEPS)])
    assert [r["steps"] for r in recipes.saved().values()] == ([[list(s) for s in STEPS]] if learned else [])
