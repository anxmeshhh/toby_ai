"""While you were away."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import time
from types import SimpleNamespace as NS

import pytest
from test_overlay import SCREENS, crowded, hud_ov, ov  # noqa: F401  (fixtures)

from toby import away, buddy, chat, hud, shield, tasks, winapi


@pytest.fixture
def you(monkeypatch):
    """you.idle: seconds since you touched the PC; you.tasks: Toby's tasks."""
    y = NS(idle=0.0, tasks=[])
    monkeypatch.setattr(winapi, "idle_seconds", lambda: y.idle)
    monkeypatch.setattr(away, "_since", 0.0)
    monkeypatch.setattr(tasks.watches, "all", [])
    y.look = lambda: away.look(NS(tasks=y.tasks))
    return y


def task(text, status="done", ago=60, **more):
    return tasks.Task(1, text, status=status, finished=0.0 if status in ("waiting", "running") else time.time() - ago, **more)


def test_a_short_break_or_nothing_new_says_nothing(you):
    you.tasks = [task("sort my bills")]
    you.idle = 300
    assert you.look() is None
    you.idle = 1
    assert you.look() is None  # five minutes isn't away
    you.tasks = [task("before you left", ago=5000), task("still going", "running")]
    you.idle = 900
    assert you.look() is None
    you.idle = 1
    assert you.look() is None


def test_what_happened_is_told_once(you, monkeypatch):
    you.tasks = [task("sort my bills"), task("mail Sam", "failed"), task("tidy up", "waiting"), task(chat.HIDDEN),
                 task("save a draft", steps=[["a", True, "", None]]), task("stopped", "cancelled"), task("old", ago=5000)]
    tasks.watches.all.append(tasks.Watch(1, "x", None, 5, None, status="done", said="Download finished: a.zip.", finished=time.time()))
    buddy.record("updating bills.md", tool="living_doc", changed=False)
    buddy.record("updating bills.md", tool="living_doc", changed=False)
    you.idle = 1500
    assert you.look() is None and you.look() is None  # not while you're away
    you.idle = 0.5
    report = you.look()
    assert report.lines == [("Needs your OK", "tidy up"), ("Didn't work", "mail Sam"),
                            ("You wanted to know", "Download finished: a.zip"), ("Done", "sort my bills"),
                            ("Done, but not confirmed", "save a draft"), ("Updated", "bills.md")]
    assert 1490 < report.back - report.since < 1510
    assert you.look() is None


# ---- the message ---------------------------------------------------------------------------------------

@pytest.fixture
def back(you, cfg, monkeypatch):
    """back(tasks...) you were away for 25 minutes while these finished; returns what Toby says."""
    said = []
    monkeypatch.setattr(away, "report", None)
    buddy.start(said.append, cfg)

    def run(*done):
        said.clear()
        buddy.replied()  # the last one is off the screen
        you.tasks = list(done)
        for you.idle in (1500, 0):
            away.tick(NS(tasks=you.tasks), cfg)
        return [m.text for m in said]

    run.said = said
    return run


def test_one_short_message(back):
    assert back(task("sort my bills")) == ["While you were away (25 minutes): Done: sort my bills."]
    many = back(*[task(f"job {n}") for n in range(6)])
    assert many[0].endswith("Done: job 3; and 2 more.") and len(many) == 1
    assert away.report and len(away.report.lines) == 6


def test_nothing_happened_nothing_said(back):
    assert back() == [] and away.report is None


def test_never_means_never(back, cfg):
    back(task("one"))
    buddy.answer(back.said[0], never=True)
    away.report = None
    assert back(task("two")) == [] and away.report is None and cfg["nudge_never"] == [away.KIND]


def test_it_waits_while_you_share_your_screen(back, monkeypatch):
    monkeypatch.setattr(buddy, "sharing_screen", lambda: True)
    assert back(task("one")) == []
    monkeypatch.setattr(buddy, "sharing_screen", lambda: False)
    buddy.pump()
    assert len(back.said) == 1


# ---- the card on Home -------------------------------------------------------------------------------------

def test_the_card_on_home(hud_ov, monkeypatch):
    h = hud_ov.hud
    lines = [("Needs your OK", "tidy up"), *[("Done", f"job {n}") for n in range(7)]]
    monkeypatch.setattr(away, "report", away.Report(time.time() - 1500, time.time(), lines))

    def seen():
        h._frame()
        return [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]

    texts = seen()
    assert hud.spaced("WHILE YOU WERE AWAY  ·  25M") in texts and "tidy up" in texts and "job 4" in texts
    assert "job 5" not in texts and "and 2 more on the Tasks page" in texts
    for w, high in SCREENS:
        h.size, L = (w, high, False, "overview"), h._layout(w, high)
        h.c.delete("all")
        h._while_away((L["cx"] - L["R"] * 1.6, L["top"], L["cx"] + L["R"] * 1.6))  # the narrowest: between task cards
        [frame] = [h.c.coords(i) for i in h.c.find_all() if h.c.type(i) == "rectangle"]
        assert not crowded(h, frame) and L["top"] <= frame[1] and frame[3] < L["bottom"][1], (w, high)
    monkeypatch.setattr(shield, "on", lambda cfg: True)
    assert "tidy up" not in seen()  # others can see your screen
    monkeypatch.setattr(shield, "on", lambda cfg: False)
    away.report.back -= 3601
    assert "tidy up" not in seen()  # old news
    away.report.back = time.time()
    clicks = {}
    monkeypatch.setattr(h, "_bind_once", lambda tag, act: clicks.__setitem__(tag, act))
    seen()
    clicks["away_x"]()
    assert away.report is None and "tidy up" not in seen()
