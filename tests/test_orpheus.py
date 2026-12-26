"""The expressive voice, with a pretend Groq and speaker."""

import re
import sys
import threading
import time
from types import SimpleNamespace as NS

import groq
import httpx
import pytest
from test_kokoro import FakeVoice, Speaker, picker  # noqa: F401  (fixture)
from test_overlay import ov, texts  # noqa: F401  (fixtures)

from toby import config, doctor, ears, orpheus, overlay, voice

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


class Short(Speaker):
    """A sound is over when it was looked at three times."""

    looks = 0

    def play(self, audio, rate):
        super().play(audio, rate)
        self.looks = 0

    def get_stream(self):
        self.looks += 1
        self.active = self.active and self.looks < 4
        return super().get_stream()


@pytest.fixture
def groq_voice(cfg, monkeypatch):
    """The engine, with what was asked of Groq in .asked; set .no to make Groq refuse."""
    box = NS(asked=[], no=None, speaker=Short())

    def create(**kwargs):
        box.asked.append(kwargs)
        if box.no:
            raise box.no
        return NS(read=lambda: ears.to_wav(b"\x00\x40" * 1600))

    monkeypatch.setattr(groq, "Groq", lambda **kwargs: NS(audio=NS(speech=NS(create=create))))
    monkeypatch.setitem(sys.modules, "sounddevice", box.speaker)
    monkeypatch.setattr(orpheus, "Sapi", Backup)
    box.engine = orpheus.Orpheus("troy", cfg)

    def say(text, going=ALWAYS, volume=100):
        """A reply, the way voice.py says it."""
        pieces = voice.sentences(text)
        if not box.engine.reply(pieces, volume, going):
            for piece in pieces:
                box.engine.say(piece, 1, volume, going)

    box.say = say
    return box


def test_groq_makes_the_sound(groq_voice):
    groq_voice.say("Hello there.", volume=50)
    assert [(a["voice"], a["input"]) for a in groq_voice.asked] == [("troy", "Hello there.")]
    assert groq_voice.speaker.played == [(1600, 0.25)] and groq_voice.engine.backup.said == []
    assert groq_voice.engine.playing()
    groq_voice.engine.cut()
    assert not groq_voice.engine.playing()


def test_long_sentences_are_sent_in_pieces(groq_voice):
    groq_voice.say(" ".join(f"w{n:03}" for n in range(90)))
    assert len(groq_voice.asked) == 3 and all(len(a["input"]) <= 200 for a in groq_voice.asked)
    assert len(groq_voice.speaker.played) == 3 and not groq_voice.engine.backup.said


def test_short_sentences_share_a_request(groq_voice):
    groq_voice.say("Tea is ready.\nIt's Friday. Shall we start?")
    assert [a["input"] for a in groq_voice.asked] == ["Tea is ready. It's Friday. Shall we start?"]
    assert orpheus.joined(["a" * 150, "b" * 60, "c"]) == ["a" * 150, "b" * 60 + " c"]


def test_a_very_long_reply_stays_with_the_other_voice(groq_voice):
    groq_voice.say("word " * 200)
    assert not groq_voice.asked and len(groq_voice.engine.backup.said) == 1


def test_the_voice_never_changes_halfway(groq_voice, monkeypatch):
    make = groq_voice.engine.make
    monkeypatch.setattr(groq_voice.engine, "make", lambda text: make(text) if text[0] == "A" else 1 / 0)
    groq_voice.say("A" * 190 + ". " + "B" * 190 + ".")
    assert not groq_voice.speaker.played and len(groq_voice.engine.backup.said) == 2


def test_a_slow_groq_is_not_a_long_silence(groq_voice, monkeypatch):
    answer = threading.Event()
    monkeypatch.setattr(orpheus, "PATIENCE", 0.1)
    monkeypatch.setattr(groq_voice.engine, "make", lambda text: answer.wait(5))
    groq_voice.say("One.")
    assert groq_voice.engine.backup.said == ["One."] and groq_voice.engine.why == "offline"
    groq_voice.engine.rest_until, stop = 0, iter([True, True])
    groq_voice.say("Two.", going=lambda: next(stop, False))  # you pressed Esc while Toby waited for Groq
    assert groq_voice.engine.backup.said == ["One."]
    answer.set()


def test_when_groq_says_no_the_other_voice_takes_over(groq_voice):
    groq_voice.no = RuntimeError("model_terms_required")
    groq_voice.say("One.")
    groq_voice.say("Two.")
    assert groq_voice.engine.backup.said == ["One.", "Two."] and len(groq_voice.asked) == 1  # not asked every time
    groq_voice.no, groq_voice.engine.rest_until = None, 0
    groq_voice.say("Three.")
    assert len(groq_voice.asked) == 2 and len(groq_voice.speaker.played) == 1


def refusal(kind, status, message="no", **headers):
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/audio/speech")
    return kind(message, response=httpx.Response(status, headers=headers, request=request), body=None)


@pytest.mark.parametrize("no, why, rest", [
    (refusal(groq.BadRequestError, 400, "model_terms_required: accept the terms"), "terms", orpheus.REST),
    (refusal(groq.RateLimitError, 429, **{"retry-after": "7"}), "busy", 7),
    (refusal(groq.RateLimitError, 429, **{"retry-after": "4000"}), "limit", 4000),
    (refusal(groq.RateLimitError, 429), "limit", orpheus.REST),
    (refusal(groq.AuthenticationError, 401), "key", orpheus.REST),
    (groq.APITimeoutError(httpx.Request("POST", "https://x")), "offline", orpheus.OFFLINE_REST),
    (ValueError("not a sound"), "problem", orpheus.REST),
])
def test_it_rests_as_long_as_groq_asks(groq_voice, no, why, rest):
    engine, groq_voice.no = groq_voice.engine, no
    groq_voice.say("One.")
    assert engine.backup.said == ["One."] and engine.why == why
    assert engine.rest_until - time.monotonic() == pytest.approx(rest, abs=1)
    groq_voice.no, engine.rest_until = None, 0
    groq_voice.say("Two.")
    assert engine.why == "" and len(groq_voice.speaker.played) == 1


def test_an_old_groq_package_is_named(groq_voice, ov, cfg, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(overlay.buddy, "notify", lambda text, *a, **k: told.append(text))
    monkeypatch.setattr(overlay.kokoro, "available", lambda: True)  # else its backup is offered too
    ov.cfg["voice_engine"] = cfg["voice_engine"] = "groq"
    speaks = NS(label="Orpheus", now="Orpheus", broken="", why="", wanted=ov._wanted_voice(), close=lambda: None)
    ov._on_voice_ready(speaks)
    assert told == []
    monkeypatch.delattr(groq.resources.audio, "Speech")
    ov._on_voice_ready(speaks)
    assert len(told) == 1 and "pip install -e ." in told[0]
    assert "too old" in doctor.check_voice(cfg).detail and "pip install -e ." in doctor.check_voice(cfg).fix
    groq_voice.no = AttributeError("'Audio' object has no attribute 'speech'")
    groq_voice.say("One.")
    assert groq_voice.engine.why == "old" and groq_voice.engine.backup.said == ["One."]


def test_routine_lines_never_go_to_groq(groq_voice):
    groq_voice.engine.say("You have 2 mails.", 1, 100, ALWAYS)
    assert not groq_voice.asked and groq_voice.engine.backup.said == ["You have 2 mails."]


def test_the_windows_voice_is_the_backup_when_kokoro_cannot_speak(groq_voice, cfg, monkeypatch):
    def broken(name):
        raise ValueError("no sound")

    monkeypatch.setattr(orpheus.kokoro, "available", lambda: True)
    monkeypatch.setattr(orpheus.kokoro, "downloaded", lambda: True)
    monkeypatch.setattr(orpheus.kokoro, "Natural", broken)
    assert isinstance(orpheus.Orpheus("troy", cfg).backup, Backup)


def test_todays_use_is_counted_and_stops_before_the_limit(groq_voice, cfg):
    groq_voice.say("One. Two.")
    groq_voice.say("A" * 190 + ". " + "B" * 190 + ".")
    assert orpheus.used_today() == (3, 100)
    config.add_speech(orpheus.ENOUGH - 4)
    groq_voice.say("The last one.")
    groq_voice.say("One too many.")
    assert orpheus.used_today() == (95, 100) and groq_voice.engine.why == "limit"
    assert groq_voice.engine.backup.said == ["One too many."] and len(groq_voice.asked) == 4
    groq_voice.no = refusal(groq.RateLimitError, 429)
    config.USAGE_FILE.unlink()  # the next day
    groq_voice.say("Three.")
    assert orpheus.used_today() == (0, 100)  # a no doesn't count


def test_the_limit_and_the_terms_are_told_once_a_day(ov, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(overlay.buddy, "notify", lambda text, *a, **k: told.append(text))
    ov.voice = NS(label="Orpheus", now="Kokoro", broken="", why="busy")
    ov._voice_news()
    assert told == []
    for ov.voice.why in ("limit", "", "limit"):
        ov._voice_news()
    ov.voice_news = ()  # a restart
    ov._voice_news()
    assert len(told) == 1 and "Kokoro speaks now" in told[0]
    for ov.voice.why in ("terms", "", "terms"):
        ov._voice_news()
    assert len(told) == 2 and "organisation your key belongs to" in told[1] and orpheus.TERMS in told[1]
    ov.voice = None


@pytest.mark.parametrize("text, sent", [
    ("Good morning, Sam. Toby is online.", "[cheerful] Good morning, Sam. Toby is online."),
    ("Tea it is. Haha, I knew it.", "Tea it is. [chuckling] Haha, I knew it."),
    ("That’s rough. Want a break?", "[soft sigh] That’s rough. Want a break?"),
    ("Tea, I'd say. It's good news for the pot.", "Tea, I'd say. It's good news for the pot."),
    ("See [1] and [whisper] this.", "See 1 and whisper this."),
])
def test_a_little_emotion(groq_voice, text, sent):
    groq_voice.say(text)
    assert [a["input"] for a in groq_voice.asked] == [sent]


def test_emotion_is_rare(groq_voice):
    groq_voice.say("Haha, yes.")
    groq_voice.say("Haha, no.")
    groq_voice.engine.calm_until = 0
    groq_voice.say("Haha, maybe.")
    assert [a["input"][0] for a in groq_voice.asked] == ["[", "H", "["]
    long = orpheus.joined(orpheus.felt(["Haha " + "word " * 60]))
    assert all(len(part) <= orpheus.LONGEST for part in long)


def test_a_kept_line_needs_no_request(groq_voice):
    groq_voice.say("Hi there. This is how I sound.")
    assert orpheus.used_today()[0] == 1
    groq_voice.engine.rest_until = time.monotonic() + 60  # not even the internet
    groq_voice.say("Hi there. This is how I sound.")
    assert len(groq_voice.asked) == 1 and len(groq_voice.speaker.played) == 2 and orpheus.used_today()[0] == 1
    groq_voice.engine.rest_until = 0
    groq_voice.say("Hi there, Sam.")
    assert len(list((config.HOME / "voice" / "kept").iterdir())) == 1  # nothing with your name is kept


def test_stopped_means_silent(groq_voice):
    groq_voice.say("One.", going=lambda: False)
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


def test_setting_it_up_once(picker, monkeypatch):  # noqa: F811
    opened, said, answers = [], [], [Exception("accept the terms first"), "sound"]

    def make(self, text):
        said.append(text)
        if isinstance(answer := answers.pop(0), Exception):
            raise answer
        return answer

    def click(label):
        def find(w):
            return w if "text" in w.keys() and w.cget("text") == label else next(filter(None, map(find, w.winfo_children())), None)
        button = find(picker.root)  # hidden windows get no real clicks: call what a click calls
        button.tk.call(re.search(r"\[(\S+)", button.bind("<Button-1>"))[1], *"0" * 19)

    def tested():
        end = time.time() + 5
        while picker.inbox.empty() and time.time() < end:
            time.sleep(0.01)
        kind, why = picker.inbox.get_nowait()
        assert kind == "orpheus_tested"
        picker._on_orpheus_tested(why)

    monkeypatch.setattr(overlay.webbrowser, "open", opened.append)
    monkeypatch.setattr(orpheus.Orpheus, "__init__", lambda self, name, cfg: None)
    monkeypatch.setattr(orpheus.Orpheus, "make", make)
    monkeypatch.setattr(picker, "_apply_voice", lambda: said.append("new voice"))
    picker.cfg["voice_engine"] = "groq"
    picker._show_settings()
    picker.root.update_idletasks()
    wide = [texts(NS(feed=r)) for r in picker.feed.winfo_children() if r.winfo_reqwidth() > picker.width]
    assert not wide  # nothing is cut off
    click("1. Open its terms")
    assert opened == [orpheus.TERMS]
    click("2. I've accepted")
    assert "trying it…" in texts(picker)
    tested()
    assert not picker.cfg["orpheus_ready"] and orpheus.WHY["terms"] in texts(picker)
    click("2. I've accepted")
    tested()
    assert picker.cfg["orpheus_ready"] and "accepted" not in texts(picker)
    assert orpheus.used_today()[0] == 1 and "1 of 100 today" in texts(picker)
    assert said == ["This is how I sound."] * 2 + ["new voice"] and picker.spoken[-1].startswith("Hi there.")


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
