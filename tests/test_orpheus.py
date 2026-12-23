"""The expressive voice, with a pretend Groq and speaker."""

import sys
from types import SimpleNamespace as NS

import pytest
from test_kokoro import FakeVoice, Speaker, picker  # noqa: F401  (fixture)
from test_overlay import ov, texts  # noqa: F401  (fixtures)

from toby import config, ears, orpheus, overlay

ALWAYS = lambda: True  # noqa: E731


class Backup:
    def __init__(self, name):
        self.said = []

    def say(self, text, rate, volume, going):
        self.said.append(text)

    def playing(self):
        return False

    def cut(self):
        pass


@pytest.fixture
def groq_voice(cfg, monkeypatch):
    """The engine, with what was asked of Groq in .asked; set .no to make Groq refuse."""
    import groq

    box = NS(asked=[], no=None, speaker=Speaker())

    def create(**kwargs):
        box.asked.append(kwargs)
        box.speaker.active = False  # what was playing has ended meanwhile
        if box.no:
            raise box.no
        return NS(read=lambda: ears.to_wav(b"\x00\x40" * 1600))

    monkeypatch.setattr(groq, "Groq", lambda **kwargs: NS(audio=NS(speech=NS(create=create))))
    monkeypatch.setitem(sys.modules, "sounddevice", box.speaker)
    monkeypatch.setattr(orpheus, "Sapi", Backup)
    box.engine = orpheus.Orpheus("troy", cfg)
    return box


def test_groq_makes_the_sound(groq_voice):
    groq_voice.engine.say("Hello there.", 1, 50, ALWAYS)
    assert [(a["voice"], a["input"]) for a in groq_voice.asked] == [("troy", "Hello there.")]
    assert groq_voice.speaker.played == [(1600, 0.25)] and groq_voice.engine.backup.said == []
    assert groq_voice.engine.playing()
    groq_voice.engine.cut()
    assert not groq_voice.engine.playing()


def test_long_sentences_are_sent_in_pieces(groq_voice):
    groq_voice.engine.say("word " * 90, 1, 100, ALWAYS)
    assert len(groq_voice.asked) == 3 and all(len(a["input"]) <= 200 for a in groq_voice.asked)


def test_when_groq_says_no_the_other_voice_takes_over(groq_voice):
    groq_voice.no = RuntimeError("model_terms_required")
    groq_voice.engine.say("One.", 1, 100, ALWAYS)
    groq_voice.engine.say("Two.", 1, 100, ALWAYS)
    assert groq_voice.engine.backup.said == ["One.", "Two."] and len(groq_voice.asked) == 1  # not asked every time
    groq_voice.no, groq_voice.engine.rest_until = None, 0
    groq_voice.engine.say("Three.", 1, 100, ALWAYS)
    assert len(groq_voice.asked) == 2 and len(groq_voice.speaker.played) == 1


def test_stopped_means_silent(groq_voice):
    groq_voice.engine.say("One.", 1, 100, lambda: False)
    assert not groq_voice.asked and not groq_voice.engine.backup.said and not groq_voice.speaker.played


def test_choosing_it(picker, monkeypatch):  # noqa: F811
    assert config.DEFAULTS["voice_engine"] != "groq"
    picker.cfg["voice_engine"] = "groq"
    picker._show_settings()
    assert "Hannah" in texts(picker) and "sent to Groq" in texts(picker)
    picker._toggle_kind()
    picker._cycle_voice(1)
    assert picker.cfg["groq_voice"] == "austin"
    monkeypatch.setattr(config, "api_key", lambda cfg: "")
    assert "groq" not in picker._engines()


def test_starting_it(ov, monkeypatch):  # noqa: F811
    started = []

    class Started(FakeVoice):
        def __init__(self, enabled, name, rate, engine=None):
            started.append((name, getattr(engine, "func", engine)))
            self.label, self.ok, self.error = "", engine is None, "no"

    monkeypatch.setattr(overlay, "Voice", Started)
    ov.cfg["voice_engine"] = "groq"
    ov._start_voice()
    assert started == [("hannah", orpheus.Orpheus), ("", None)]  # it wouldn't start, so the Windows voice speaks
