""""Hey Jarvis", with a pretend microphone and model."""

import sys
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest
from test_overlay import hud_ov, ov, talk, texts, wait_until  # noqa: F401  (fixtures)

from toby import ears, kokoro, overlay, shield, turn, wake

QUIET, HEY = bytes(2 * wake.STEP), b"\x01\x40" * wake.STEP


def soon(cond):
    end = time.time() + 3
    while not cond() and time.time() < end:
        time.sleep(0.01)
    return cond()


@pytest.fixture
def mic(monkeypatch):
    """A pretend mic: say() is one step of sound. The pretend model knows the phrase when it's
    loud for two steps in a row, so it needs its memory."""
    box = NS(open=False, fails=False, say=None)

    class Stream:
        def __init__(self, callback, **options):
            if box.fails:
                raise OSError("no device")
            assert options["samplerate"] == 16000 and options["blocksize"] == wake.STEP
            box.say = lambda step: callback(step, wake.STEP, None, None)

        def start(self):
            box.open = True

        def stop(self):
            box.open = False

        def close(self):
            pass

    class Session:
        def __init__(self, path, options, providers):
            assert path.endswith(".onnx")

        def get_inputs(self):
            return [NS(name="chunk", shape=[1, wake.STEP], type="tensor(float)"),
                    NS(name="loud", shape=[1, 1], type="tensor(float)")]

        def get_outputs(self):
            return [NS(name="score"), NS(name="loud_out")]

        def run(self, _, feed):
            loud = feed["loud"] + 1 if feed["chunk"].max() > 0.1 else np.zeros((1, 1), "f4")
            return [np.array([[0.9 if loud[0, 0] >= 2 else 0.05]]), loud]

    monkeypatch.setitem(sys.modules, "sounddevice", NS(RawInputStream=Stream))
    monkeypatch.setitem(sys.modules, "onnxruntime", NS(SessionOptions=NS, InferenceSession=Session))
    return box


def test_the_phrase_is_heard(mic):
    heard = []
    listener = wake.Listener(lambda: heard.append(1))
    for step in (QUIET, HEY, QUIET, HEY, HEY):
        mic.say(step)
    assert soon(lambda: heard)
    mic.say(HEY)  # starts over: one step alone is not the phrase
    mic.say(QUIET)
    listener.close()
    assert not mic.open and soon(lambda: listener.steps.empty()) and len(heard) == 1


def test_a_recording_starts_with_the_last_moment(mic):
    listener = wake.Listener(lambda: None)
    recorder = ears.Recorder()
    for step in [QUIET] * 100 + [HEY, HEY]:
        mic.say(step)
    assert soon(lambda: listener.steps.empty())
    time.sleep(0.05)
    recorder.start(listener)
    before = recorder.so_far()
    assert len(before) == wake.KEEP * 2 * wake.STEP and before.endswith(HEY + HEY)  # no more than that is kept
    mic.say(HEY)
    assert soon(lambda: recorder.so_far() == before + HEY)
    recorder.stop()
    assert mic.open and listener.borrower is None  # still listening for the phrase
    listener.close()


def test_deaf_while_toby_talks(mic):
    heard, passed = [], []
    listener = wake.Listener(lambda: heard.append(1), deaf=lambda: True)
    listener.borrower = lambda step, *_: passed.append(step)
    mic.say(HEY)
    mic.say(HEY)
    assert soon(lambda: len(passed) == 2) and not heard  # but a recording gets every step
    listener.close()


def test_no_microphone(mic):
    mic.fails = True
    with pytest.raises(ears.EarsError):
        wake.Listener(print)


def test_your_own_phrase_replaces_the_built_in_one():
    kokoro.folder().mkdir(parents=True, exist_ok=True)
    assert not wake.ready() and wake.phrase() == "Hey Jarvis"
    (kokoro.folder() / "hey_jarvis.onnx").write_bytes(b"x")
    assert wake.ready() and wake.phrase() == "Hey Jarvis"
    (kokoro.folder() / "hey_toby.onnx").write_bytes(b"x")
    assert wake.phrase() == "Hey Toby" and wake.without_phrase("Hey Toby, open Spotify.") == "open Spotify."


@pytest.mark.parametrize("text, left", [
    ("Hey Jarvis, open Spotify.", "open Spotify."), ("Jarvis. What's up?", "What's up?"), ("Hey, Jarvis!", ""),
    ("Open Spotify.", "Open Spotify."), ("Who is Jarvis?", "Who is Jarvis?"),
])
def test_the_phrase_is_not_part_of_the_request(text, left):
    assert wake.without_phrase(text) == left


# ---- what Toby does then ---------------------------------------------------------------


@pytest.fixture
def called(ov, talk, monkeypatch):  # noqa: F811
    """You have just said "Hey Jarvis"."""
    ov.wake = NS(close=lambda: None)
    talk["text"] = "Hey Jarvis, open Spotify."
    yield ov
    ov.wake = None


def test_hey_jarvis_open_spotify(called, monkeypatch):
    done = []
    monkeypatch.setattr(turn, "finished", lambda sound: bool(done))
    called._on_wake()
    assert called.recorder.lender is called.wake and "when you're done" in called.subtitle.cget("text")
    done.append(1)
    assert wait_until(called, lambda: "open Spotify." in called.history)


def test_nothing_said_after_the_phrase(called, monkeypatch):
    monkeypatch.setattr(overlay, "WAKE_WAIT", 0)
    monkeypatch.setattr(turn, "finished", lambda sound: False)
    monkeypatch.setattr(turn, "quiet", lambda sound: None)
    called.recorder.so_far = iter([b"hey jarvis"] + [b"hey jarvis, er"] * 1000).__next__
    called._on_wake()
    assert wait_until(called, lambda: not called.recorder.recording)
    assert not called.busy and called.subtitle.cget("text") == overlay.READY_SUBTITLE


def test_not_while_you_share_your_screen(called, monkeypatch):
    monkeypatch.setattr(shield, "silent", lambda cfg: True)
    called._on_wake()
    assert not called.recorder.recording


# ---- turning it on ---------------------------------------------------------------------


@pytest.fixture
def files(monkeypatch):
    """The models "download" at once."""
    def download(files):
        kokoro.folder().mkdir(parents=True, exist_ok=True)
        for name in files:
            (kokoro.folder() / name).write_bytes(b"x")

    monkeypatch.setattr(kokoro, "download", download)


def chip(ov):  # noqa: F811
    return ov.wake_status["text"].cget("text") if ov.wake_status["text"].master.winfo_manager() else ""


def test_off_by_default_and_the_chip_shows_while_it_listens(ov, mic, files):  # noqa: F811
    ov._apply_wake()
    assert not ov.wake and not mic.open and chip(ov) == ""
    ov._show_settings()
    ov._toggle_wake()
    assert wait_until(ov, lambda: ov.wake) and mic.open and chip(ov) == "Listening for “Hey Jarvis”"
    assert "Hands-free" in texts(ov)
    ov._toggle_voice_input()  # no voice input at all: the mic closes too
    assert not ov.wake and not mic.open and chip(ov) == ""
    ov._toggle_voice_input()
    assert wait_until(ov, lambda: ov.wake)
    ov._toggle_wake()
    assert not ov.wake and not mic.open and chip(ov) == ""


def test_the_phrase_reaches_toby(ov, talk, mic, files):  # noqa: F811
    ov._toggle_wake()
    assert wait_until(ov, lambda: ov.wake)
    mic.say(HEY)
    mic.say(HEY)
    assert wait_until(ov, lambda: ov.recorder.recording) and ov.talk_source == "wake"
    ov._cancel_talk()
    ov._toggle_wake()


def test_without_a_microphone_it_says_so(ov, mic, files):  # noqa: F811
    mic.fails = True
    ov._toggle_wake()
    assert wait_until(ov, lambda: chip(ov) == "Can't listen for “Hey Jarvis”") and not ov.wake


def test_turned_off_while_it_was_getting_ready(ov):  # noqa: F811
    closed = []
    ov._on_wake_ready(NS(close=lambda: closed.append(1)))
    assert closed and not ov.wake


def test_the_hud_shows_it_too(hud_ov):  # noqa: F811
    def drawn():
        hud_ov.hud._frame()
        c = hud_ov.hud.c
        return " ".join(c.itemcget(i, "text") for i in c.find_all() if c.type(i) == "text").replace("\u200a", "")

    assert "Mic on" not in drawn()
    hud_ov.wake = NS(close=lambda: None, phrase="Hey Jarvis")
    assert "Mic on: “Hey Jarvis”" in drawn()
    hud_ov.wake = None
