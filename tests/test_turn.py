"""Knowing when you've finished speaking, with made-up sound and a pretend model."""

import threading
from types import SimpleNamespace

import numpy as np
import pytest
from test_overlay import ov, talk, texts, wait_until  # noqa: F401  (fixtures)

from toby import ears, kokoro, overlay, turn

fetch = turn.fetch  # the real one; conftest keeps it from running


def sound(*parts):
    """("talk", 1.0), ("quiet", 0.5) … as 16 kHz, 16-bit audio, with a little room noise."""
    rng, out = np.random.default_rng(0), []
    for kind, seconds in parts:
        out.append(rng.normal(0, 0.1 if kind == "talk" else 0.001, int(seconds * ears.RATE)))
    return (np.concatenate(out).clip(-1, 1) * 32767).astype("<i2").tobytes()


@pytest.fixture
def model(monkeypatch):
    """The pretend model's opinion, and how often it was asked."""
    box = {"chance": 0.0, "asked": 0}

    def chance(pcm):
        box["asked"] += 1
        return box["chance"]

    monkeypatch.setattr(turn, "chance", chance)
    monkeypatch.setattr(turn, "ready", lambda: True)
    return box


def test_quiet_at_the_end():
    assert turn.quiet(sound(("talk", 1), ("quiet", 0.6))) == pytest.approx(0.6, abs=0.06)
    assert turn.quiet(sound(("quiet", 1), ("talk", 1))) == pytest.approx(0, abs=0.06)
    assert turn.quiet(sound(("quiet", 4))) is None and turn.quiet(b"") is None
    assert turn.quiet(sound(("quiet", 1), ("talk", 0.05), ("quiet", 1))) is None  # a click isn't speech


def test_a_pause_in_the_middle_does_not_end_it(model):
    model["chance"] = 0.1
    assert not turn.finished(sound(("talk", 1), ("quiet", 0.8))) and model["asked"] == 1
    model["chance"] = 0.9
    assert turn.finished(sound(("talk", 1), ("quiet", 0.8)))


def test_the_model_is_only_asked_when_you_pause(model):
    model["chance"] = 0.9
    assert not turn.finished(sound(("talk", 2), ("quiet", 0.2)))
    assert not turn.finished(sound(("quiet", 5)))
    assert model["asked"] == 0


def test_a_long_silence_always_ends_it(model):
    assert turn.finished(sound(("talk", 1), ("quiet", 3.2)))


def test_without_the_model_a_clear_pause_ends_it():
    assert not turn.finished(sound(("talk", 1), ("quiet", 1.2)))
    assert turn.finished(sound(("talk", 1), ("quiet", 1.7)))


def test_the_sound_is_prepared_like_whisper_does_it():
    seen = turn.features(sound(("talk", 10)))
    assert seen.shape == (80, 800) and seen.dtype == np.float32
    assert seen.max() - seen.min() <= 2.0001  # 80 dB at most, squeezed
    tone = (np.sin(2 * np.pi * 1000 * np.arange(ears.RATE) / ears.RATE) * 9000).astype("<i2").tobytes()
    bands = turn.features(tone)
    assert bands[:, 750].argmax() in (26, 27, 28)  # 1000 Hz, a third of the way up
    assert bands[:, 100].max() < bands[:, 750].max()  # short sound sits at the end, silence in front


# ---- click-to-talk ---------------------------------------------------------------------


@pytest.fixture
def ending(monkeypatch):
    """The model is there. ["done"] = True means you've finished your sentence."""
    box = {"done": False, "looked": 0}

    def finished(pcm):
        box["looked"] += 1
        return box["done"]

    monkeypatch.setattr(turn, "ready", lambda: True)
    monkeypatch.setattr(turn, "finished", finished)
    return box


def test_click_to_talk_sends_by_itself(ov, talk, ending):  # noqa: F811
    ov._on_talk_start("click")
    assert "when you're done" in ov.subtitle.cget("text")
    assert wait_until(ov, lambda: ending["looked"] > 1) and ov.recorder.recording
    ending["done"] = True
    assert wait_until(ov, lambda: not ov.recorder.recording)
    assert wait_until(ov, lambda: "open spotify" in ov.history)


def test_holding_the_key_never_ends_by_itself(ov, talk, ending):  # noqa: F811
    ending["done"] = True
    ov._on_talk_start("hold")
    wait_until(ov, lambda: ending["looked"], timeout=0.5)
    assert ov.recorder.recording and not ending["looked"]
    ov._cancel_talk()


def test_a_late_answer_does_not_end_the_next_recording(ov, talk):  # noqa: F811
    ov._on_talk_start("click")  # without the model: as before, you click to send
    assert "click the mic" in ov.subtitle.cget("text")
    first = ov.recorder.started
    ov._cancel_talk()
    ov._on_talk_start("click")
    ov._on_talk_finished(first)
    assert ov.recorder.recording
    ov._cancel_talk()


def test_a_broken_model_leaves_the_mic_to_you(ov, talk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(turn, "ready", lambda: True)
    ov._on_talk_start("click")  # there is no model file here, so asking it fails
    monkeypatch.setattr(turn, "finished", lambda pcm: 1 / 0)
    ov._wait_for_end(ov.recorder.started)
    assert ov.recorder.recording
    ov._cancel_talk()


def test_the_model_is_fetched_once_for_next_time(ov, talk, monkeypatch):  # noqa: F811
    fetched = []
    monkeypatch.setattr(turn, "fetch", lambda: fetched.append(1))
    ov._on_talk_start("hold")
    ov._cancel_talk()
    ov._toggle_end_of_turn()
    ov._on_talk_start("click")
    ov._cancel_talk()
    assert not fetched  # not needed for either
    ov._toggle_end_of_turn()
    ov._on_talk_start("click")
    assert wait_until(ov, lambda: fetched) and "click the mic" in ov.subtitle.cget("text")
    ov._cancel_talk()


def test_no_internet_is_no_problem(monkeypatch):
    def offline(url, timeout=None):
        raise OSError("offline")

    monkeypatch.setattr(kokoro, "urlopen", offline)
    fetch()
    assert not turn.ready()


# ---- just answer -------------------------------------------------------------------------


@pytest.fixture
def asks(ov, talk, ending, monkeypatch):  # noqa: F811
    """asks(text): Toby says it aloud, and is done talking."""
    voice = SimpleNamespace(on=False, now="", broken="", label="", close=lambda: None)
    voice.say = lambda text, **k: setattr(voice, "on", True)
    voice.stop = lambda: setattr(voice, "on", False)
    voice.talking = lambda: voice.on
    ov.voice, ov.muted, ov.cfg["listen_after"] = voice, False, True  # you switched that on
    monkeypatch.setattr(overlay, "ECHO", 1)
    monkeypatch.setattr(ov.recorder, "so_far", lambda: b"")

    def asks(text="How was your day?", done=True):
        overlay.Overlay.speak(ov, text)
        voice.on = not done
        return wait_until(ov, lambda: ov.recorder.recording, timeout=5 if done else 0.6)  # a busy PC is slow

    asks.voice = voice
    yield asks
    ov.recorder.stop()
    ov.voice = None


def test_after_a_spoken_question_you_just_answer(ov, talk, ending, asks):  # noqa: F811
    ov._line("How was your day?")
    assert not asks(done=False)  # he's still talking
    asks.voice.on = False
    assert wait_until(ov, lambda: ov.recorder.recording)
    assert "just answer" in ov.subtitle.cget("text") and "How was your day?" in texts(ov)
    ending["done"] = True
    assert wait_until(ov, lambda: "open spotify" in ov.history)


def test_no_answer_closes_the_mic_and_that_is_fine(ov, talk, ending, asks, monkeypatch):  # noqa: F811
    assert asks()
    monkeypatch.setattr(ov.recorder, "so_far", lambda: bytes(2 * ears.RATE * (overlay.WAKE_WAIT + 1)))
    assert wait_until(ov, lambda: not ov.recorder.recording)
    assert "Listening" not in ov.subtitle.cget("text") and not ov.history
    talk["text"] = ""  # a cough
    monkeypatch.setattr(ov.recorder, "so_far", lambda: b"")
    assert asks()
    ending["done"] = True  # only now: else, on a busy PC, the mic can open and close between two looks
    assert wait_until(ov, lambda: not ov.recorder.recording and "Transcribing" not in ov.subtitle.cget("text"))
    assert "didn't catch" not in texts(ov)


@pytest.mark.parametrize("why", ["no question", "off", "typing", "in a call", "sharing", "allow?", "hushed", "muted"])
def test_the_mic_stays_closed(ov, talk, asks, monkeypatch, why):  # noqa: F811
    if why == "off":
        ov._toggle_listen_after()
    if why == "typing":
        ov.entry.insert(0, "remind me")
    if why == "in a call":
        monkeypatch.setattr(overlay.winapi, "mic_in_use", lambda: True)
    if why == "allow?":
        ov.pending_confirm = (threading.Event(), {}, None)
    if why == "hushed":
        overlay.Overlay.speak(ov, "How was your day?")
        ov.hush()
        assert not wait_until(ov, lambda: ov.recorder.recording, timeout=0.5)
        return
    said = "Done." if why == "no question" else "How was your day?"
    overlay.Overlay.speak(ov, said)
    if why == "sharing":
        monkeypatch.setattr(overlay.shield, "silent", lambda cfg: True)
    ov.muted, asks.voice.on = why == "muted", False
    assert not wait_until(ov, lambda: ov.recorder.recording, timeout=0.5)
    ov.pending_confirm = None


def test_a_button_is_an_answer_too(ov, talk, asks):  # noqa: F811
    assert asks()
    ov._close_nudge("Okay, not today.")
    assert not ov.recorder.recording
