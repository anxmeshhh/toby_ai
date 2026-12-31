"""Screen-share shield, with fake window titles: nothing private on the HUD or aloud while you share."""

import time
from types import SimpleNamespace

import pytest
from test_overlay import hud_ov, ov, submit, texts, wait_until  # noqa: F401  (fixtures)

from toby import buddy, driving, hud, memory, overlay, shield, tasks, winapi

SHARING = [("meet.google.com is sharing your screen.", "Chrome_WidgetWin_1")]


@pytest.fixture
def share(monkeypatch):
    """share(True) starts sharing, share(False) stops; Toby looks again right away."""
    monkeypatch.setattr(shield, "LOOK_EVERY", 0)
    return lambda on: monkeypatch.setattr(winapi, "window_names", lambda: SHARING if on else [])


def on_screen(h) -> str:
    h._frame()
    return " | ".join(h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text")


@pytest.fixture
def private(hud_ov, monkeypatch):  # noqa: F811
    """A HUD full of private things, every one with the word SECRET in it."""
    h, o = hud_ov.hud, hud_ov
    t = tasks.Task(1, "SECRET task")
    t.status, t.created, t.started = "running", time.time(), time.time()
    d = tasks.Task(2, "mail")
    d.status, d.reply, d.created, d.finished = "done", "SECRET answer", time.time(), time.time()
    o.runner.tasks += [t, d]
    h.log("MEMORY", "SECRET memory")
    h.upsert(hud.Card("timer:1", "timer", "SECRET timer", ttl=None, ends=time.time() + 60))
    h.upsert(hud.Card("media", "media", "Now playing", ["SECRET song"], ttl=None))
    h.fx.append(("gone", "SECRET request", (0, 0, 200, 40), True, time.time() + 5))
    buddy.record("SECRET change", lambda: None)
    decision = {"asked": time.time(), "answered": time.time(), "question": "SECRET mail", "tool": "gmail_send",
                "args": {}, "task": "SECRET", "ok": True}
    o.decisions.append(decision)
    o._line("SECRET line")
    memory.remember("SECRET fact", said="SECRET words")
    memory.remember_chat("SECRET question", "SECRET reply")
    yield o
    o.runner.tasks.clear()
    o.pending_confirm = None


@pytest.mark.parametrize("page", hud.PAGE_KEYS)
def test_nothing_private_on_any_page(private, share, page):
    h = private.hud
    h.set_page(page)
    share(True)
    shown = on_screen(h)
    assert "SECRET" not in shown and "Shield on" in shown and "Hidden while you share" in shown
    share(False)
    after = on_screen(h)
    assert "Shield on" not in after and "Hidden while" not in after
    if page in ("overview", "tasks", "approvals", "log", "memory"):
        assert "SECRET" in after  # everything is back


def test_the_corner_box_is_covered_too(private, share):
    h = private.hud
    h.mini = True
    h._pointer(True)  # with the details open
    assert "SECRET" in on_screen(h)
    share(True)
    shown = on_screen(h)
    assert "SECRET" not in shown and "Shield on" in shown
    x1, y1, x2, y2 = h.c.bbox("live")
    assert h._mini_parts()["ask"] and y1 >= h._mini_top("strip") and y2 <= h._mini_height()  # clear of the input line


@pytest.mark.parametrize("mini", [False, True])
def test_a_covered_question_cannot_be_approved_blind(private, share, monkeypatch, mini):
    o, h, answers = private, private.hud, []
    monkeypatch.setattr(o, "_answer_confirm", answers.append)
    o.confirm_waiting.append({"question": "Toby wants to: SECRET. Allow?", "shown": True, "asked": time.time(),
                              "tool": "gmail_send", "args": {}})
    o.pending_confirm = (None, {}, None)
    h.mini = mini
    share(True)
    shown = on_screen(h)
    assert "SECRET" not in shown and "I need your OK" in shown and hud.spaced("APPROVE") not in shown
    h._on_enter()
    assert answers == []
    h._strip_click("SHOW ANYWAY")
    assert "SECRET" in on_screen(h)
    h._on_enter()
    assert answers == [True]


def test_show_anyway_lasts_for_this_sharing_only(cfg, share):
    share(True)
    shield.show_anyway(cfg) if shield.on(cfg) else pytest.fail("shield should be on")
    assert not shield.on(cfg) and shield.silent(cfg)  # visible again, still not aloud
    share(False)
    assert not shield.silent(cfg)
    share(True)
    assert shield.on(cfg)


def test_toby_is_silent_while_you_share(ov, share, monkeypatch):  # noqa: F811
    said, stopped = [], []
    ov.voice = SimpleNamespace(now="Kokoro", broken="", why="", say=lambda text, **how: said.append(text), stop=lambda: stopped.append(1))
    ov.muted = False
    speak = overlay.Overlay.speak
    speak(ov, "hello")
    share(True)
    speak(ov, "Sam wrote about the money")
    ov._pump_buddy()  # sharing started mid-sentence
    assert said == ["hello"] and stopped
    share(False)
    speak(ov, "back")
    assert said == ["hello", "back"]
    ov.voice = None


def test_a_timer_goes_off_without_its_name(ov, share):  # noqa: F811
    held = []
    buddy.start(lambda m: held.append(m.text))
    share(True)
    ov._on_notify("Time's up: call the clinic")
    assert "clinic" not in texts(ov) and "Time's up." in texts(ov) and held == []
    share(False)
    buddy.pump()
    assert held == ["Time's up: call the clinic"]


def test_it_can_be_turned_off_and_says_what_it_cannot_see(ov, share):  # noqa: F811
    share(True)
    assert shield.on(ov.cfg)
    submit(ov, "/settings")
    assert "not Discord" in texts(ov)
    ov.root.update_idletasks()
    row = next(r for r in ov.feed.winfo_children() if any(c.cget("text") == "Screen shield" for c in r.winfo_children()
                                                          if "text" in c.keys()))
    assert row.winfo_reqwidth() <= ov.feed.winfo_width()  # the limits aren't cut off
    ov._toggle_shield()
    assert not shield.on(ov.cfg) and not shield.silent(ov.cfg)
    assert "hides nothing" in texts(ov)


def test_a_failed_look_keeps_the_last_answer(cfg, share, monkeypatch):
    share(True)
    assert shield.on(cfg)

    def fail():
        raise OSError("no answer")

    monkeypatch.setattr(winapi, "window_names", fail)
    assert shield.on(cfg)


def test_what_toby_types_is_not_on_the_hud(hud_ov, share, monkeypatch):  # noqa: F811
    monkeypatch.setattr(driving, "SHOW_AFTER", 0.0)
    with driving.hands("replying in WhatsApp") as drive:
        drive.step = "WhatsApp, Mom: “SECRET”"
        assert hud_ov.hud.strip()[0] == "Toby is driving: WhatsApp, Mom: “SECRET” (Esc stops it)"
        share(True)
        text, buttons = hud_ov.hud.strip()
        assert text == "Toby is driving (Esc stops it)" and [b for b, _ in buttons] == ["STOP"]
