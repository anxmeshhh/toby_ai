"""How long everyday requests take, from your sentence to the answer, on a pretend PC and a pretend clock.

A look at WhatsApp costs what it cost on a real PC (2026-12-26), and every wait of Toby's own counts in full.
Not in it: the AI, and what Windows and the apps need to react. To see where the time goes:

    python -m pytest tests/test_speed.py -s
"""

import subprocess
import sys
import threading
import time
from types import SimpleNamespace as NS

import groq
import pytest
from test_apps import Phone
from test_hands import CHAT, desk, toby  # noqa: F401  (fixtures)

from toby import apps, brain, config, doctor, driving, overlay, tasks, timing, uia, winapi
from toby.apps import spotify

PAGE = 8
FRAME_LOOK = {"search": 2.4, "rows": 7.7, "box": 2.4}  # seconds, through WhatsApp's frame
PAGE_LOOK = {"search": 0.03, "rows": 0.1, "box": 0.03}  # the same, through the page's own window


@pytest.fixture
def pretend(desk, monkeypatch):  # noqa: F811
    """WhatsApp is open on another chat, Spotify is open and silent, and Toby's settings are the ones it comes with."""
    clock = {"slept": 0.0}
    real, real_sleep = time.perf_counter, time.sleep
    older = set(threading.enumerate()) - {threading.current_thread()}  # loops that other tests left running

    def sleep(seconds):
        if threading.current_thread() in older:
            return real_sleep(seconds)
        clock["slept"] += seconds

    class Stopped:  # an Event whose wait() only moves the clock on
        def __init__(self):
            self.on = False

        def set(self):
            self.on = True

        def is_set(self):
            return self.on

        def wait(self, seconds):
            sleep(seconds)
            return self.on

    monkeypatch.setattr(time, "sleep", sleep)
    monkeypatch.setattr(time, "monotonic", lambda: real() + clock["slept"])
    monkeypatch.setattr(driving, "Drive", lambda what, task, real=driving.Drive: real(what, task, stopped=Stopped()))
    for name in ("show_first", "watch_typing"):
        monkeypatch.setattr(driving, name, config.DEFAULTS[name])

    phone = Phone()
    phone.typed = lambda: desk.box(CHAT).removeprefix("mom")
    desk.titles[CHAT], desk.exes[CHAT] = "WhatsApp", "WhatsApp.Root.exe"
    desk.titles[PAGE], desk.exes[PAGE], desk.got[PAGE] = "WhatsApp", "msedgewebview2.exe", ""
    monkeypatch.setattr(winapi, "started_by", lambda hwnd, other: (hwnd, other) == (PAGE, CHAT), raising=False)

    def costs(what, look):
        def slow_look(hwnd, *args):
            sleep((PAGE_LOOK if hwnd == PAGE else FRAME_LOOK)[what])
            return look(hwnd, *args)
        return slow_look

    monkeypatch.setattr(apps, "search_box", costs("search", lambda hwnd, called: uia.Box("Search", "", None)))
    monkeypatch.setattr(apps, "rows", costs("rows", phone.rows))
    monkeypatch.setattr(apps, "presses", phone.presses)
    monkeypatch.setattr(uia, "message_boxes", costs("box", lambda hwnd: [
        uia.Box(f"Type a message to {phone.open}", phone.typed(), None)]))
    monkeypatch.setattr(uia, "needs_you", costs("box", lambda hwnd: ""))

    plays = []  # Spotify: the song is in the results at once, and starts when its button is pressed
    monkeypatch.setattr(spotify, "window", lambda: winapi.Window(9, "Spotify Premium", "Spotify.exe"))
    monkeypatch.setattr(spotify, "playing", lambda win: plays[-1] if plays else None)
    monkeypatch.setattr(spotify, "_page", lambda win: None)
    monkeypatch.setattr(spotify, "_finder", lambda win, asked, last: lambda: spotify.Song(asked, "Sam"))
    monkeypatch.setattr(uia, "press", lambda song: plays.append(song) or "pressed")
    return clock


@pytest.mark.parametrize("ask, answer, most", [
    ("message mom on WhatsApp that I'll be late", "Sent to Mom in WhatsApp.", 5.0 + driving.LAST_CHANCE),
    ("open spotify", "Opening Spotify.", 0.5),
    ("play lofi on Spotify", "Playing lofi by Sam.", 0.5)])
def test_everyday_requests_are_quick(pretend, toby, monkeypatch, ask, answer, most):  # noqa: F811
    toby.brain.ask = lambda text: pytest.fail("this needs no AI")
    toby.cfg["write_actions"] = config.DEFAULTS["write_actions"]
    toby.cfg["send_at_once"] = [{"app": "WhatsApp", "to": "Mom"}]  # no question, but 3 seconds to stop a message
    monkeypatch.setattr(uia, "above", lambda hwnd, box: ["Mom"])
    task = tasks.Task(1, ask)
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    reply, ok = toby.handle(ask)
    print(f"\n{ask}: {pretend['slept']:.1f}s  ({timing.words(task)})")
    assert ok and answer in reply
    assert pretend["slept"] < most


@pytest.fixture(scope="module")
def start():
    """Which slow libraries the bar loads before you see it. Module-wide, so it runs before conftest.py takes real programs away."""
    slow = "groq", "httpx", "onnxruntime", "fastembed", "sounddevice", "websockets", "comtypes.client"
    return subprocess.run([sys.executable, "-c", f"import sys, toby.overlay; print([m for m in {slow} if m in sys.modules])"],
                          capture_output=True, text=True, timeout=60)


def test_the_start_loads_nothing_slow(start):
    """Groq's library alone was a third of the start (2026-12-31: 1.7 s, 1.0 s without it). It comes with the first look at Groq."""
    assert start.stdout.strip() == "[]", start.stderr


def test_the_first_request_finds_it_loaded(cfg, monkeypatch):
    """The check at the start makes the client, so the first request doesn't wait for it."""
    made = []
    monkeypatch.setattr(brain.config, "api_key", lambda cfg: "not a real key")
    monkeypatch.setattr(groq, "Groq", lambda **k: made.append(k) or NS(chat=NS(completions=NS())))
    b = brain.Brain(cfg, None, None)
    assert not made  # nothing at the start itself
    bar = NS(assistant=NS(brain=b), _check_ai=lambda: "", cfg=cfg)
    monkeypatch.setattr(doctor, "to_fix", lambda cfg, detail: [])
    overlay.Overlay._check_brain(bar)
    assert len(made) == 1 and b.client and len(made) == 1


@pytest.fixture
def leftover():
    """A loop from another test, that goes to sleep during the measurement."""
    go = threading.Event()
    thread = threading.Thread(target=lambda: (go.wait(5), time.sleep(0.05)), daemon=True)
    thread.start()
    return go, thread


def test_only_this_tests_own_waits_count(leftover, pretend):
    go, old = leftover
    go.set()
    old.join(5)
    assert not old.is_alive() and pretend["slept"] == 0
    new = threading.Thread(target=lambda: time.sleep(20), daemon=True)
    new.start()
    new.join(5)
    time.sleep(1)
    assert pretend["slept"] == 21
