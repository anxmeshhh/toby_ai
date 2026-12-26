"""The extra voice, Phonon, with a pretend program: nothing is downloaded or played."""

import sys
import threading
from types import SimpleNamespace as NS

import numpy as np
import pytest
from test_kokoro import FakeVoice, _wait_for_install, picker, start, web  # noqa: F401  (fixtures)
from test_overlay import ov, texts  # noqa: F401  (fixtures)

from toby import buddy, doctor, kokoro, phonon


@pytest.fixture
def ptts(monkeypatch):
    """A pretend Phonon: quiet, a second of sound, quiet."""
    asked = []

    class TTS:
        def __init__(self, folder, lang, quant):
            self.voices = []

        def add_voice(self, name, path):
            self.voices.append(name)

        def set_conditions(self, conditions):
            self.delta = conditions["duration_delta"]

        def synth(self, text, voice):
            assert voice in self.voices  # any other name makes the real one look on the internet
            asked.append((text, voice, round(self.delta, 2)))
            return np.r_[np.zeros(kokoro.RATE), np.full(kokoro.RATE, 0.5), np.zeros(kokoro.RATE)].astype("f4")

    monkeypatch.setitem(sys.modules, "ptts", NS(TTS=TTS, set_num_threads=lambda n: None))
    phonon._model.cache_clear()
    yield asked
    phonon._model.cache_clear()


def test_it_speaks(ptts):
    engine = phonon.Phonon("easton")
    sound = engine.make("Done.", 1)
    assert ptts == [("Hello.", "easton", 0), ("Done.", "easton", 0)]
    assert 1 < len(sound) / kokoro.RATE < 2 and sound.dtype == "f4"  # our own pause instead of its long quiet
    assert sound.max() == 0.5
    assert engine.make("...", 1) is None and len(ptts) == 2
    engine.make("Fast.", 3)
    engine.make("Slow.", -9)
    assert [delta for *_, delta in ptts[2:]] == [-0.2, 0.4]


def test_kokoro_speaks_until_phonon_is_here(ov, start, monkeypatch):  # noqa: F811
    kokoro.download()
    ov.cfg["voice_engine"] = "phonon"
    monkeypatch.setattr(phonon, "ready", lambda: False)
    assert start() == ["Kokoro"]
    monkeypatch.setattr(phonon, "ready", lambda: True)
    monkeypatch.setattr(FakeVoice, "broken", ())
    chosen = []
    real = FakeVoice.__init__
    monkeypatch.setattr(FakeVoice, "__init__", lambda self, *a, **k: (chosen.append((a[1], k["engine"])), real(self, *a, **k))[1])
    start()
    assert chosen == [("zoey", phonon.Phonon)]


def test_it_is_only_downloaded_when_you_ask(picker, monkeypatch):  # noqa: F811
    go, got = threading.Event(), []
    monkeypatch.setattr(phonon, "ready", lambda: bool(got))
    monkeypatch.setattr(phonon, "get", lambda progress: (go.wait(3), got.append(1)))
    assert picker.cfg["voice_engine"] == "natural"  # Kokoro stays the default
    picker._toggle_engine()
    assert picker.cfg["voice_engine"] == "phonon" and not got
    assert "Get it" in texts(picker) and phonon.SIZE in texts(picker) and "Zoey" in texts(picker)
    picker.root.update_idletasks()
    assert not [r for r in picker.feed.winfo_children() if r.winfo_reqwidth() > picker.width]  # nothing is cut off
    picker._install_voice()
    picker._show_settings()
    assert "getting it…" in texts(picker)
    go.set()
    _wait_for_install(picker)
    picker._show_settings()
    assert got and "Get it" not in texts(picker)
    picker._toggle_kind()
    assert picker.cfg["phonon_voice"] == "easton" and "Easton" in texts(picker)


def test_no_internet_is_no_secret(ov, monkeypatch):  # noqa: F811
    def fails(progress):
        raise OSError("no internet")

    told = []
    monkeypatch.setattr(phonon, "get", fails)
    monkeypatch.setattr(ov, "_start_voice", lambda: pytest.fail("nothing new to start"))
    monkeypatch.setattr(buddy, "notify", lambda text, kind, **how: told.append(text))
    ov.cfg["voice_engine"] = "phonon"
    ov._install_voice()
    _wait_for_install(ov)
    assert "Phonon" in told[0]


def test_get_brings_the_program_and_the_files(web, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(kokoro, "install", lambda needs: asked.append(needs))
    monkeypatch.setattr(kokoro, "missing", lambda needs: [*needs])
    monkeypatch.setattr(phonon, "FILES", {"phonon/a": (*kokoro.FILES["voices.npz"],)})
    phonon.get()
    assert asked == [phonon.NEEDS] and (kokoro.folder() / "phonon" / "a").is_file()


def test_the_doctor_tries_it(cfg, ptts, monkeypatch):
    cfg["voice_engine"] = "phonon"
    monkeypatch.setattr(phonon, "ready", lambda: True)
    result = doctor.check_voice(cfg)
    assert result.status == "ok" and "Phonon" in str(result)
