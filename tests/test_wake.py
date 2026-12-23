""""Hey Jarvis", with a pretend microphone and model."""

import sys
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest
from test_overlay import ov, talk, texts, wait_until  # noqa: F401  (fixtures)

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
