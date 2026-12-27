"""The HUD: helpers, and a frame drawn in a hidden window (never shown or focused)."""

import threading
import time
import tkinter as tk

import pytest

from toby import hud


def test_helpers():
    assert hud.speed(500) == ("500", "B/s")
    assert hud.speed(920_900) == ("920.9", "KB/s")
    assert hud.speed(2_500_000) == ("2.5", "MB/s")
    assert hud.duration(3 * 3600 + 10 * 60) == "3h 10m"
    assert hud.duration(2 * 86400 + 5 * 3600) == "2d 5h"
    assert hud.countdown(272) == "4:32" and hud.countdown(3725) == "1:02:05"
    assert hud.blend("#000000", "#ffffff", 0.5) == "#808080"
    assert hud.ease(0) == 0 and hud.ease(1) == 1 and hud.ease(5) == 1


def test_sample_reads_the_pc():
    first = hud.sample()
    second = hud.sample(first)
    for key in ("cpu", "mem", "disk", "disk_free", "uptime", "down", "up"):
        assert second[key] >= 0
    assert 0 <= second["mem"] <= 100


@pytest.fixture
def root(hidden_hud):
    for _ in range(5):
        try:
            r = tk.Tk()
            break
        except tk.TclError:
            continue
    r.withdraw()
    yield r
    r.destroy()


def test_draws_and_closes(root, cfg):
    closed = []
    h = hud.Hud(root, cfg, on_close=lambda: closed.append(1))
    h.data.update(bat=15.0, plugged=False)  # low battery path
    h.opened -= 2  # past the intro
    h._frame()
    assert h.c.find_withtag("static") and h.c.find_withtag("live")
    h.close()
    h.closing -= 1  # fade-out finished
    h._frame()
    assert closed == [1] and not h.alive


def test_no_battery(root, cfg):
    h = hud.Hud(root, cfg)
    h.data.update(bat=None)
    h._frame()
    texts = [h.c.itemcget(i, "text") for i in h.c.find_withtag("live") if h.c.type(i) == "text"]
    assert any("On AC power" in t for t in texts)
    h._destroy()


def test_alerts():
    d = {"bat": 15.0, "plugged": False, "mem": 93.0, "disk_free": 3e9}
    keys = [k for k, _, _ in hud.alerts(d, online=False, hog=("Chrome", 3.1))]
    assert keys == ["battery", "memory", "disk", "offline"]
    assert "Chrome is using 3.1 GB" in hud.alerts(d, True, ("Chrome", 3.1))[1][2]
    calm = {"bat": 80.0, "plugged": False, "mem": 50.0, "disk_free": 50e9}
    assert hud.alerts(calm, True, None) == []


@pytest.mark.parametrize("name, args, result, kind, title", [
    ("open_app", {"name": "spotify"}, "opened", "done", "Opened Spotify"),
    ("find_files", {"name": "resume"}, "C:\\Users\\me\\resume.pdf\nD:\\cv.docx", "info", "Found 2 files"),
    ("notes", {"action": "add", "text": "buy milk"}, "saved", "done", "Note saved"),
    ("memory", {"action": "remember", "fact": "I like tea"}, "saved", "recall", "I'll remember that"),
    ("open_app", {"name": "x"}, "error: no app called x", "failed", "That didn't work"),
])
def test_result_cards(name, args, result, kind, title):
    made = hud.card_for_result(name, args, result)
    assert made[0] == kind and made[1] == title


def test_found_files_are_clickable():
    _, _, lines, links = hud.card_for_result("find_files", {}, "C:\\a\\resume.pdf")
    assert lines == ["resume.pdf"] and links == ["C:\\a\\resume.pdf"]


def test_a_full_memory_never_holds_up_the_window(root, cfg, monkeypatch):
    look = threading.Event()
    monkeypatch.setitem(hud.HOG, "app", None)
    monkeypatch.setattr(hud, "memory_hog", lambda: look.wait(5) and ("Chrome", 3.1))  # as slow as on a full PC
    monkeypatch.setattr(hud, "now_playing", lambda: "")
    full = {**hud.sample(), "mem": 93.0}
    monkeypatch.setattr(hud, "sample", lambda prev=None: dict(full))
    h = hud.Hud(root, cfg)
    h.ticks = 0
    start = time.perf_counter()
    h._sample()
    assert time.perf_counter() - start < 2 and hud.HOG["looking"] and "alert:memory" in h.cards
    look.set()
    while hud.HOG["looking"]:
        time.sleep(0.01)
    h._sample()
    assert h.cards["alert:memory"].lines == ["Chrome is using 3.1 GB."]
    h._destroy()


def test_timer_card_and_alert_cards(root, cfg, monkeypatch):
    from toby import tools

    for t in tools.active_timers():  # timers left by other tests
        t.cancel()
    tools.TOOLS["set_timer"]["fn"](minutes=5, label="tea")
    monkeypatch.setattr(hud, "now_playing", lambda: "Lofi Girl - Snowman")
    calm = hud.sample()
    calm.update(bat=80.0, plugged=True, mem=50.0, disk_free=50e9)
    monkeypatch.setattr(hud, "sample", lambda prev=None: dict(calm))  # not this PC's real state
    h = hud.Hud(root, cfg)
    h.online = False
    h._sample()
    kinds = sorted(c.kind for c in h.cards.values())
    assert kinds == ["alert", "media", "timer"]
    h.opened -= 2
    h._frame()
    texts = [h.c.itemcget(i, "text") for i in h.c.find_withtag("live") if h.c.type(i) == "text"]
    assert "Tea" in texts and "Now playing" in texts and "You're offline" in texts
    for t in tools.active_timers():
        t.cancel()
    h._destroy()


def test_dismiss(root, cfg):
    h = hud.Hud(root, cfg)
    h.upsert(hud.Card("x", "done", "Opened Spotify"))
    h.dismiss("x")
    assert h.cards["x"].gone
    h._destroy()


@pytest.mark.parametrize("kind, text, path, title", [
    ("fact", "my exam is on Friday", "", "You told me"),
    ("chat", "You said: plan my exam\nToby answered: Physics on Friday.", "", "We talked about this"),
    ("document", "ml-week3.md\nNeural networks learn weights.", "C:\\docs\\ml-week3.md", "ml-week3.md"),
])
def test_recall_cards(kind, text, path, title):
    got_title, lines, links = hud.recall_card(kind, text, path)
    assert got_title == title and lines
    assert links == ([path] if path else [])


def test_copied_text_is_not_shown_on_a_card():
    assert hud.card_for_result("clipboard", {"action": "read"}, "my password") is None
    assert hud.card_for_result("clipboard", {"action": "write"}, "replaced the clipboard")[0] == "done"


@pytest.mark.parametrize("width, height", [(1280, 720), (1366, 768), (1440, 900), (1536, 864), (1920, 1080),
                                           (1920, 1200), (2560, 1440), (3440, 1440)])
def test_the_core_and_its_cards_have_room(width, height):
    L = hud.Hud._layout(None, width, height)
    ring = L["R"] * 1.22  # the same with and without tasks: nothing here knows about them
    assert L["cy"] - ring > L["top"] + 10 and L["cy"] + ring < L["bottom"][1] - 10  # the greeting, Ask Toby
    for slots in ({0}, {0, 1}, {0, 1, 2}, {1, 2}):
        places = hud.Hud.card_places(L, slots)
        assert set(places) == slots
        for x1, y1, x2, y2 in places.values():
            assert x2 - x1 >= hud.CARD_MIN and L["top"] < y1 and y2 < L["bottom"][1] - 4  # clear of the greeting and of Ask Toby
            assert L["left"][0][2] < x1 and x2 < L["right"][0][0]
            assert x2 < L["cx"] - ring or x1 > L["cx"] + ring
        if 0 in slots and 2 in slots:
            assert places[0][3] < places[2][1]


def test_the_core_has_the_size_of_the_approved_page():
    assert 400 <= hud.Hud._layout(None, 1920, 1080)["R"] * 1.22 * 2 <= 420


def test_no_cards_beside_the_core_on_a_small_screen():
    assert hud.Hud.card_places(hud.Hud._layout(None, 1024, 768), {0, 1}) == {}
