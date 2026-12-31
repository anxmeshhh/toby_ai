"""The natural voice, with a pretend model, speaker and internet: nothing is downloaded or played."""

import hashlib
import io
import json
import struct
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from test_overlay import ov, texts  # noqa: F401  (fixtures)

from toby import buddy, kokoro, overlay, voice

install = kokoro.install  # the real one; conftest swaps it out


@pytest.mark.parametrize("text, said", [
    ("See you at 5:30, not 5:05 or 17:00.", "See you at 5 30, not 5 oh 5 or 17."),
    ("I saved notes.md.", "I saved notes dot md."),
    ("Version 1.5, e.g. at 5 p.m.", "Version 1.5, e.g. at 5 p.m."),
    ("- eggs", "eggs"),
    ("At five - not six.", "At five — not six."),
    ("Open 9–5, or 9:30-17:00.", "Open 9 to 5, or 9 30 to 17."),
    ("Call 555-1234 on 2026-12-24.", "Call 555-1234 on 2026-12-24."),
    ("₹1,250.50, ₹20.00, ₹1.", "1,250 rupees and 50 paise, 20 rupees, 1 rupee."),
    ("₹5 lakh, or ₹1.5 crore", "5 lakh rupees, or 1.5 crore rupees"),
    ("21°C, 70 °F, 1°, 20 km/h", "21 degrees, 70 degrees Fahrenheit, 1 degree, 20 kilometers an hour"),
])
def test_times_files_and_signs(text, said):
    assert kokoro.readable(text) == said


# ---- the download --------------------------------------------------------------------


@pytest.fixture
def web(monkeypatch):
    """Three small files on a pretend internet. Returns the addresses that were asked for."""
    asked, content = [], {f"https://x/{n}": n.encode() * 50 for n in kokoro.FILES}
    monkeypatch.setattr(kokoro, "FILES", {
        n: (f"https://x/{n}", len(content[f"https://x/{n}"]),
            hashlib.sha256(content[f"https://x/{n}"]).hexdigest()) for n in kokoro.FILES})

    def urlopen(url, timeout=None):
        asked.append(url)
        return io.BytesIO(content[url])

    monkeypatch.setattr(kokoro, "urlopen", urlopen)
    monkeypatch.setattr(kokoro.shutil, "disk_usage", lambda path: NS(free=10 * kokoro.SPARE))
    return NS(asked=asked, content=content)


def test_the_model_downloads_once_and_shows_progress(web):
    seen = []
    assert not kokoro.downloaded()
    kokoro.download(seen.append)
    assert kokoro.downloaded() and len(web.asked) == 3
    assert seen == sorted(seen) and seen[-1] == 99
    kokoro.download()
    assert len(web.asked) == 3


def test_a_damaged_file_is_not_kept(web):
    web.content["https://x/voices.npz"] = b"something else"
    with pytest.raises(OSError):
        kokoro.download()
    assert sorted(p.name for p in kokoro.folder().iterdir()) == ["kokoro-fp16.onnx"]


def test_nothing_is_downloaded_onto_a_full_disk(web, monkeypatch):
    monkeypatch.setattr(kokoro.shutil, "disk_usage", lambda path: NS(free=kokoro.SPARE))
    with pytest.raises(OSError):
        kokoro.download()
    assert web.asked == []


# ---- the packages --------------------------------------------------------------------


@pytest.fixture
def pip(monkeypatch):
    """A pretend pip on a PC without misaki. `works`: does the install succeed?"""
    fake = NS(works=True, ran=[], here=set(kokoro.NEEDS) - {"misaki", "num2words"})

    def run(command, **options):
        fake.ran.append(command)
        if fake.works:
            fake.here |= set(kokoro.NEEDS)
        return NS(returncode=0 if fake.works else 1, stderr="no internet")

    monkeypatch.setattr(kokoro, "install", install)
    monkeypatch.setattr(kokoro.importlib.util, "find_spec", lambda name: name in fake.here or None)
    monkeypatch.setattr(kokoro.subprocess, "run", run)
    return fake


def test_only_the_missing_packages_are_installed(pip):
    assert kokoro.missing() == ["misaki", "num2words"]
    kokoro.install()
    assert pip.ran == [[sys.executable, "-m", "pip", "install", "misaki>=0.9.4", "num2words>=0.5.14"]]
    assert kokoro.missing() == []


def test_a_failed_install_says_why(pip):
    pip.works = False
    with pytest.raises(OSError, match="misaki, num2words: no internet"):
        kokoro.install()


def test_the_packages_are_the_ones_in_pyproject():
    project = (Path(kokoro.__file__).parents[1] / "pyproject.toml").read_text("utf-8")
    assert all(f'"{needed}"' in project for needed in kokoro.NEEDS.values())


# ---- unknown words -------------------------------------------------------------------


def _words_file(**bias) -> bytes:
    """A speller of the right shape that knows nothing, except which sound it likes best."""
    d, shapes = 4, {"shared.weight": (63, 4)}
    for side in ("encoder", "decoder"):
        k = f"{side}.layers.0."
        shapes |= {f"{side}.embed_positions.weight": (66, d), k + "fc1.weight": (8, d), k + "fc1.bias": (8,),
                   k + "fc2.weight": (d, 8), k + "fc2.bias": (d,)}
        shapes |= {f"{k}self_attn.{p}_proj.{w}": s for p in ("q", "k", "v", "out")
                   for w, s in (("weight", (d, d)), ("bias", (d,)))}
        shapes |= {f"{n}.{w}": (d,) for w in ("weight", "bias")
                   for n in (side + ".layernorm_embedding", k + "self_attn_layer_norm", k + "final_layer_norm")}
    k = "decoder.layers.0.encoder_attn"
    shapes |= {f"{k}.{p}_proj.{w}": s for p in ("q", "k", "v", "out") for w, s in (("weight", (d, d)), ("bias", (d,)))}
    shapes |= {f"{k}_layer_norm.{w}": (d,) for w in ("weight", "bias")}
    arrays = {n: np.zeros(s, "<f4") for n, s in shapes.items()} | {"final_logits_bias": np.zeros((1, 63), "<f4")}
    for sound, liking in bias.items():
        arrays["final_logits_bias"][0, int(sound[1:])] = liking
    head, body = {"__metadata__": {}}, b""
    for name, a in arrays.items():
        head[f"model.{name}" if name != "final_logits_bias" else name] = {
            "dtype": "F32", "shape": list(a.shape), "data_offsets": [len(body), len(body) + a.nbytes]}
        body += a.tobytes()
    head = json.dumps(head).encode()
    return struct.pack("<Q", len(head)) + head + body


def test_the_speller_always_ends():
    assert kokoro.Speller(_words_file(s2=1))("Priya") == ""  # says it's done right away
    assert kokoro.Speller(_words_file(s10=1))("Priya") == "d" * 59  # never says so
    assert kokoro.Speller(_words_file(s10=1))("काम") == ""  # letters it can't read


# ---- speaking ------------------------------------------------------------------------


class Speaker:
    PortAudioError = OSError

    def __init__(self):
        self.played, self.active = [], False

    def play(self, audio, rate):
        self.played.append((len(audio), round(float(audio.max()), 2)))
        self.active = True

    def stop(self):
        self.active = False

    def get_stream(self):
        if not self.played:
            raise RuntimeError("play() has to be called first")
        return self


@pytest.fixture
def model(monkeypatch):
    """A pretend Kokoro: one sound is 0.1 s long. Sentences are their own sounds."""
    runs, speaker = [], Speaker()

    def run(_, feed):
        runs.append(feed)
        return [np.r_[np.zeros(kokoro.RATE), np.ones(2400 * (feed["tokens"].shape[1] - 2), "f4")]]

    class Words:
        def __init__(self, **options):
            pass

        def __call__(self, text):
            return text, []

    monkeypatch.setitem(sys.modules, "sounddevice", speaker)
    monkeypatch.setitem(sys.modules, "onnxruntime", NS(SessionOptions=NS, InferenceSession=lambda *a, **k: NS(run=run)))
    monkeypatch.setitem(sys.modules, "misaki", NS(en=NS(G2P=Words)))
    for kept in (kokoro._model, kokoro._words, kokoro._misaki):
        kept.cache_clear()
    kokoro.folder().mkdir(parents=True, exist_ok=True)
    (kokoro.folder() / "words.safetensors").write_bytes(_words_file())
    with (kokoro.folder() / "voices.npz").open("wb") as f:
        heart = np.arange(510, dtype="f4").reshape(510, 1, 1).repeat(256, 2)
        np.savez(f, af_heart=heart, bf_emma=heart + 100)
    yield NS(runs=runs, speaker=speaker)
    for kept in (kokoro._model, kokoro._words, kokoro._misaki):
        kept.cache_clear()


def ready(model, name="af_heart"):
    """The engine after its warm-up."""
    engine = kokoro.Natural(name)
    model.runs.clear()
    return engine


def test_a_voice_that_cannot_speak_is_no_voice(model, monkeypatch):
    v = voice.Voice(True, "af_heart", 1, engine=kokoro.Natural)
    assert v.ok and len(model.runs) == 1 and not model.speaker.played  # it tried one word, unheard
    v.close()
    monkeypatch.setattr(kokoro.Natural, "make", lambda *a: 1 / 0)
    v = voice.Voice(True, "af_heart", 1, engine=kokoro.Natural)
    assert not v.ok and "division" in v.error  # so Toby takes the Windows voice instead of going silent


def test_what_spacy_does_not_need_is_not_loaded(monkeypatch):
    seen = {}

    class Misaki:
        def find_spec(self, name, path=None, target=None):
            if name == "misaki":
                seen.update({m: sys.modules.get(m, "?") for m in ("torch", "cupy")})
                raise ImportError("stop here")

    kokoro._misaki.cache_clear()
    for m in ("misaki", "torch"):
        monkeypatch.delitem(sys.modules, m, raising=False)
    loaded = NS()
    monkeypatch.setitem(sys.modules, "cupy", loaded)  # someone uses this one already
    monkeypatch.setattr(sys, "meta_path", [Misaki(), *sys.meta_path])
    with pytest.raises(ImportError, match="stop here"):
        kokoro._misaki()
    assert seen == {"torch": None, "cupy": loaded}
    assert "torch" not in sys.modules and sys.modules["cupy"] is loaded  # as it was


def test_a_sentence_becomes_sound(model):
    engine = ready(model)
    engine.say("hi, tom", rate=1, volume=60, going=lambda: True)
    feed = model.runs[0]
    assert feed["tokens"].tolist() == [[0, *(kokoro.SOUNDS[c] for c in "hi, tom"), 0]]
    assert feed["tokens"].dtype == "i8"  # the real model refuses anything else
    assert feed["style"][0, 0] == 6 and feed["speed"][0] == 1  # the style for 7 sounds
    lead, rest = kokoro.RATE // 20, int(kokoro.RATE * kokoro.PAUSE)
    assert model.speaker.played == [(lead + 2400 * 7 + rest, 0.6)]  # without the silence in front
    assert engine.playing()
    engine.cut()
    assert not engine.playing()


def test_a_sentence_for_the_phone_is_no_sound_here(model):
    sound, rate = ready(model).sound("hi, tom", 1, lambda: True)
    samples = np.frombuffer(sound, "<i2")
    assert rate == kokoro.RATE and len(samples) == kokoro.RATE // 20 + 2400 * 7 + int(kokoro.RATE * kokoro.PAUSE)
    assert samples.max() == 32767 and not model.speaker.played
    assert ready(model).sound("hi, tom", 1, lambda: False) is None and not model.runs


def test_a_long_sentence_starts_at_its_first_comma(model):
    long = "the three latest mails are from Sam about the budget, from Ann about lunch, and from the bank about your account"
    assert kokoro.parts(long) == [long[:53], long[54:]]
    assert kokoro.parts("Hi there, your download is done.") == ["Hi there, your download is done."]
    engine, at_once = ready(model), lambda: not model.speaker.played
    engine.say(long, 1, 100, at_once)  # told to stop after the first part
    assert len(model.runs) == 1 and len(model.speaker.played) == 1


def test_two_voices_become_one(model):
    engine = ready(model, "af_heart+bf_emma@30")
    engine.make("hi, tom", 1)
    style = model.runs[0]["style"]
    assert style.dtype == "f4" and style[0, 0] == pytest.approx(6 + 30)  # 70% of 6 and 30% of 106


def test_the_name_of_a_mix(cfg, monkeypatch):
    monkeypatch.setattr(kokoro, "available", lambda: True)
    assert kokoro.mix("af_heart") == ("af_heart", "", 0)
    assert kokoro.mix(kokoro.mixed("af_heart", "am_puck", 40)) == ("af_heart", "am_puck", 40)
    assert kokoro.mixed("af_heart", "af_heart", 40) == kokoro.mixed("af_heart", "", 40) == "af_heart"
    cfg["natural_voice"] = "af_heart+am_puck@40"
    assert kokoro.label(cfg) == "Heart + 40% Puck" and kokoro.kind(cfg["natural_voice"]) == "female"


def test_not_is_stressed(model, monkeypatch):
    engine, asked = kokoro.Natural("af_heart"), []
    monkeypatch.setattr(engine, "words", lambda text: (asked.append(text) or text, []))
    engine.make("Do not close it. Notes are not lost.", 1)
    assert asked == ["Do [not](+2) close it. Notes are [not](+2) lost."]


def test_the_pause_fits_what_comes_next(model):
    engine = kokoro.Natural("af_heart")

    def pause(text, rate=1):
        audio = engine.make(text, rate)
        return round((len(audio) - np.flatnonzero(audio)[-1] - 1) / kokoro.RATE, 2)

    assert [pause(t) for t in ("hi,", "hi.", "hi", "hi.\n")] == [0.15, 0.4, 0.4, 0.75]
    assert pause("hi.", rate=-3) > 0.5  # a slow voice also rests longer


def test_a_line_said_often_is_made_once(model):
    engine = ready(model)
    for text, rate in (("Done.", 1), ("Done.", 1), ("Done.", 0), ("hi, tom", 1), ("hi, tom", 1)):
        engine.say(text, rate, 100, lambda: True)
        engine.cut()
    assert len(model.runs) == 4 and len(model.speaker.played) == 5  # only the same line at the same speed is kept
    assert model.speaker.played[0] == model.speaker.played[1]
    engine.say("Done.", 1, 100, lambda: False)  # stopped: silent, kept or not
    assert len(model.speaker.played) == 5


def test_what_it_cannot_say_is_skipped(model):
    ready(model).say("काम!", 1, 100, lambda: True)
    assert model.runs == [] and model.speaker.played == []


def test_the_next_sentence_is_ready_before_the_first_one_ends(model):
    v = voice.Voice(True, "af_heart", 1, engine=kokoro.Natural)
    model.runs.clear()
    v.say("One. Two. Three.")
    end = time.time() + 3
    while len(model.runs) < 2 and time.time() < end:
        time.sleep(0.01)
    assert len(model.runs) == 2 and len(model.speaker.played) == 1 and v.talking()
    v.stop()
    assert not v.talking() and not model.speaker.active
    time.sleep(0.1)
    assert len(model.speaker.played) == 1 and not v.talking()  # the rest is never heard
    v.close()


# ---- which voice, when ----------------------------------------------------------------


class FakeVoice:
    broken = ()

    def __init__(self, enabled, name, rate, engine=voice.Sapi):
        self.label = "Kokoro" if engine is kokoro.Natural else "Orpheus" if engine is not voice.Sapi else "Zira"
        self.ok, self.error = self.label not in self.broken, "broken"


@pytest.fixture
def start(ov, web, monkeypatch):  # noqa: F811
    """Start the voice; returns what the bar was told."""
    monkeypatch.setattr(overlay, "Voice", FakeVoice)
    monkeypatch.setattr(kokoro, "available", lambda: True)
    monkeypatch.setattr(ov, "_post", lambda kind, *data: told.append(data[0].label if kind == "voice_ready" else kind))
    told = []

    def _start():
        told.clear()
        ov._start_voice()
        return [t for t, before in zip(told, ["", *told]) if t != before]

    return _start


def test_windows_speaks_until_the_natural_voice_is_here(start, web):
    assert start() == ["Zira", "voice_progress", "Kokoro"]
    assert start() == ["Kokoro"] and len(web.asked) == 3


def test_the_windows_voice_is_the_fallback(ov, start, web, monkeypatch):  # noqa: F811
    web.content["https://x/kokoro-fp16.onnx"] = b""
    assert start() == ["Zira", "voice_kept"]
    web.content["https://x/kokoro-fp16.onnx"] = b"kokoro-fp16.onnx" * 50
    monkeypatch.setattr(FakeVoice, "broken", ("Kokoro",))
    assert start() == ["Zira", "voice_progress", "voice_broken"]
    assert start() == ["voice_broken", "Zira"]
    monkeypatch.setattr(kokoro, "available", lambda: False)
    assert start() == ["Zira"]


def test_orpheus_gets_its_backup_too(ov, start, web, monkeypatch):  # noqa: F811
    ov.cfg["voice_engine"] = "groq"
    assert start() == ["Orpheus", "voice_progress", "Orpheus"]  # the second one has Kokoro behind it
    assert start() == ["Orpheus"] and len(web.asked) == 3
    monkeypatch.setattr(FakeVoice, "broken", ("Orpheus",))
    assert start() == ["Kokoro"]


def test_the_old_model_speaks_until_the_new_one_does(model, monkeypatch):
    old, new = kokoro.folder() / "kokoro.onnx", kokoro.folder() / "kokoro-fp16.onnx"
    loaded, make = [], kokoro.Natural.make
    monkeypatch.setitem(sys.modules, "onnxruntime", NS(SessionOptions=NS, InferenceSession=lambda path, *a, **k: (
        loaded.append(Path(path).name), NS(run=lambda _, feed: [np.ones(2400, "f4")]))[1]))
    assert not kokoro.downloaded()
    old.write_bytes(b"old")
    assert kokoro.downloaded() and not kokoro.complete()  # it can speak, and the new one still has to come
    kokoro.Natural("af_heart")
    new.write_bytes(b"new")
    assert kokoro.complete() and old.exists()
    monkeypatch.setattr(kokoro.Natural, "make", lambda *a: None)
    with pytest.raises(RuntimeError, match="no sound"):
        kokoro.Natural("af_heart")
    assert old.exists()  # the new one is broken: keep it
    monkeypatch.setattr(kokoro.Natural, "make", make)
    kokoro.Natural("af_heart")
    assert loaded == ["kokoro.onnx", "kokoro-fp16.onnx"] and not old.exists()


def test_an_update_keeps_the_natural_voice_meanwhile(start, web):
    start()
    (kokoro.folder() / "kokoro-fp16.onnx").rename(kokoro.folder() / "kokoro.onnx")
    assert start() == ["Kokoro", "voice_progress", "Kokoro"]


def test_a_broken_voice_is_not_a_secret(ov):  # noqa: F811
    ov._on_voice_broken()
    assert "toby doctor" in texts(ov)


def test_a_broken_voice_can_be_fixed_with_one_click(ov, monkeypatch):  # noqa: F811
    told, again = [], []
    monkeypatch.setattr(overlay.buddy, "notify", lambda text, kind, **how: told.append((text, how["button"])) or True)
    monkeypatch.setattr(ov, "_start_voice", lambda: again.append(1))
    kokoro.folder().mkdir(parents=True, exist_ok=True)
    for name in ("phonon.bin", *kokoro.FILES):
        (kokoro.folder() / name).write_bytes(b"broken")
    ov._on_voice_broken()
    (said, (label, fix)), = told
    assert "natural voice doesn't work" in said and label == "Fix it"
    assert "getting it again" in fix() and [p.name for p in kokoro.folder().iterdir() if p.is_file()] == ["phonon.bin"]
    for _ in range(50):
        if again:
            break
        time.sleep(0.02)
    assert again == [1]


def test_choosing_windows_downloads_nothing(ov, start, web):  # noqa: F811
    ov.cfg["voice_engine"] = "windows"
    assert start() == ["Zira"] and web.asked == []


def test_the_greeting_waits_for_the_voice(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(kokoro, "available", lambda: True)
    ready = NS(wanted=ov._wanted_voice(), label="Zira", now="Zira", broken="", why="", close=lambda: None, talking=lambda: False)
    ov.hello_due = True
    ov._on_voice_ready(ready)
    ov._on_voice_ready(ready)
    assert len(ov.spoken) == 1
    assert "for now" in ov.voice_status["text"].cget("text")
    ov.voice = None


# ---- choosing a voice ------------------------------------------------------------------


@pytest.fixture
def picker(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(kokoro, "available", lambda: True)
    monkeypatch.setattr(ov, "_start_voice", lambda: None)
    ov.cfg["voice"] = True
    ov._show_settings()
    return ov


def test_natural_or_windows_and_female_or_male(picker, monkeypatch):
    assert picker.cfg["natural_voice"] == "af_heart" and "Heart" in texts(picker)
    picker._toggle_kind()
    assert picker.cfg["natural_voice"] == "am_michael" and "Michael" in texts(picker)
    picker._toggle_engine()
    assert picker.cfg["voice_engine"] == "phonon"
    picker._toggle_engine()
    assert picker.cfg["voice_engine"] == "windows" and "Michael" not in texts(picker)
    monkeypatch.setattr(kokoro, "available", lambda: False)
    picker.cfg["voice_engine"] = "natural"
    assert picker._choices() is None  # without the packages you pick a Windows voice, as before


def test_the_arrows_stay_with_female_or_male(picker):
    seen = []
    for _ in range(4):
        picker._cycle_voice(1)
        seen.append(picker.cfg["natural_voice"])
    assert seen == ["af_bella", "bf_emma", "af_heart", "af_bella"]


def test_mixing_two_voices(picker):
    assert "nothing" in texts(picker)
    picker._cycle_mix(1)
    assert picker.cfg["natural_voice"] == "af_heart+af_bella@30" and "30%" in texts(picker)
    assert "Heart + 30% Bella" in texts(picker)
    picker._change_mix(10)
    assert picker.cfg["natural_voice"] == "af_heart+af_bella@40"
    for _ in range(9):
        picker._change_mix(10)
    assert picker.cfg["natural_voice"] == "af_heart+af_bella@90"
    picker._cycle_mix(1)
    picker._toggle_kind()  # changing the first voice keeps what's mixed in
    assert picker.cfg["natural_voice"] == "am_michael+bf_emma@90"
    picker._cycle_voice(1)
    assert picker.cfg["natural_voice"] == "am_fenrir+bf_emma@90"
    for _ in range(2):
        picker._cycle_mix(-1)
    assert picker.cfg["natural_voice"] == "am_fenrir+af_heart@90"
    picker._cycle_mix(-1)
    assert picker.cfg["natural_voice"] == "am_fenrir" and "nothing" in texts(picker)


def test_hear_it_waits_for_the_new_voice(picker):
    new = NS(wanted=picker._wanted_voice(), label="Kokoro", now="Kokoro", broken="", why="", close=lambda: None, talking=lambda: False)
    picker._hear_it()  # just changed: the voice is still loading, so nobody hears this one
    picker.spoken.clear()
    picker._on_voice_ready(new)
    assert picker.spoken == ["Hi there. This is how I sound."]
    picker._on_voice_ready(new)
    assert len(picker.spoken) == 1
    picker._hear_it()
    assert len(picker.spoken) == 2 and not picker.sample_due
    picker.cfg["natural_voice"] = "bf_emma+af_heart@30"
    picker._hear_it()
    assert picker.spoken[-1] == "Hi there. This is Emma with 30% Heart."
    picker.voice = None


# ---- getting the natural voice ---------------------------------------------------------


def _wait_for_install(ov):  # noqa: F811
    end = time.time() + 3
    while ov.voice_installing and time.time() < end:
        time.sleep(0.01)
    assert not ov.voice_installing


def test_settings_offers_the_missing_voice(ov, monkeypatch):  # noqa: F811
    go, steps = threading.Event(), []
    monkeypatch.setattr(kokoro, "install", lambda: (go.wait(3), steps.append("installed")))
    monkeypatch.setattr(ov, "_start_voice", lambda: steps.append("started"))
    ov.cfg.update(voice=True, voice_engine="windows")
    ov._show_settings()
    assert "Install it" in texts(ov)
    said = ov._install_voice()
    assert ov._install_voice() == said  # a second click changes nothing
    ov._show_settings()
    assert "installing…" in texts(ov) and "Install it" not in texts(ov)
    go.set()
    _wait_for_install(ov)
    assert steps == ["installed", "started"] and ov.cfg["voice_engine"] == "natural"
    monkeypatch.setattr(kokoro, "available", lambda: True)
    ov._show_settings()
    assert "Install it" not in texts(ov)


def test_toby_says_once_that_the_natural_voice_is_missing(ov, monkeypatch):  # noqa: F811
    def ready():
        ov._on_voice_ready(NS(wanted=ov._wanted_voice(), label="Zira", now="Zira", broken="", why="", close=lambda: None, talking=lambda: False))

    monkeypatch.setattr(buddy, "is_busy", lambda: False)
    monkeypatch.setattr(ov, "_get_voice", lambda: None)
    buddy.start(ov._on_buddy, ov.cfg)
    ov.cfg["voice_engine"] = "windows"  # your own choice: nothing to say
    ready()
    assert not buddy.current()
    ov.cfg["voice_engine"] = "natural"
    ready()
    assert "isn't installed" in buddy.current().text
    assert len(ov.nudge_row.winfo_children()) == 3  # Install it, Not now, Never
    assert "not installed" in ov.voice_status["text"].cget("text")
    ov._accept_nudge(buddy.current())
    assert ov.voice_installing and "I'll switch when it's ready" in texts(ov)
    ov.voice_installing = False
    ov._line = lambda text, *a, **k: lines.append(text)
    lines = []
    ready()  # the next start: not the same question again, but no secret either
    assert not buddy.current() and "Install it" in lines[0]
    ov.cfg["voice_engine"] = "groq"
    ready()
    assert "Orpheus" in (buddy.current().text if buddy.current() else lines[-1])
    ov.voice = None


def test_getting_the_backup_keeps_orpheus(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ov, "_get_voice", lambda: None)
    ov.cfg["voice_engine"] = "groq"
    ov._install_voice()
    assert ov.cfg["voice_engine"] == "groq"


def test_a_failed_install_keeps_the_voice_and_says_so(ov, monkeypatch):  # noqa: F811
    def fails():
        raise OSError("no internet")

    told = []
    monkeypatch.setattr(kokoro, "install", fails)
    monkeypatch.setattr(ov, "_start_voice", lambda: pytest.fail("nothing new to start"))
    monkeypatch.setattr(buddy, "notify", lambda text, kind, **how: told.append((text, how)))
    ov._install_voice()
    _wait_for_install(ov)
    assert "pip install -e ." in told[0][0] and told[0][1] == {"asked": True}
