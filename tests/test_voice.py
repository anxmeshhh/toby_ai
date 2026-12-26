"""Toby's voice, with a pretend speech engine: nothing is ever played."""

import threading
import time

import pytest
from test_overlay import FakeRecorder, hud_ov, ov  # noqa: F401  (fixtures)

from toby import overlay, voice


class Speech:
    """Stands in for SAPI. Keeps "talking" until let_go() (or until it is cut off)."""

    Voice = type("T", (), {"GetDescription": lambda self: "Fake"})()

    def __init__(self):
        self.Rate = 0
        self.said, self.cut, self.how = [], [], []
        self.started, self.finish = threading.Event(), threading.Event()

    def GetVoices(self):
        return type("Tokens", (), {"Count": 0})()

    def Speak(self, text, flags):
        if flags & voice.SVSF_PURGE:
            self.cut.append(self.said[-1])
        else:
            self.said.append(text)
            self.how.append((self.Rate, self.Volume))
            self.started.set()

    def WaitUntilDone(self, ms):
        return self.finish.wait(0.01)


@pytest.fixture
def speech(monkeypatch):
    import comtypes.client

    fake = Speech()
    monkeypatch.setattr(comtypes.client, "CreateObject", lambda name: fake)
    return fake


@pytest.fixture
def toby_voice(speech):
    v = voice.Voice()
    yield v
    speech.finish.set()
    v.close()


@pytest.mark.parametrize("text, pieces", [
    ("Hi there, your download is done.", ["Hi there, your download is done."]),
    ("I couldn't find it. Search Documents?", ["I couldn't find it.", "Search Documents?"]),
    ("Ask Dr. Rao at 5.30 p.m. today, e.g. by mail. It's in notes.md. Okay?",
     ["Ask Dr. Rao at 5.30 p.m. today, e.g. by mail.", "It's in notes.md.", "Okay?"]),
    ("J. Smith wrote. “Come now!” she said.", ["J. Smith wrote.", "“Come now!” she said."]),
    ("**Two things**\n- milk\n- eggs\n\n…", ["Two things\n", "- milk\n", "- eggs"]),
    ("One. Two.\nThree.", ["One.", "Two.\n", "Three."]),
    ("काम हो गया। और कुछ?", ["काम हो गया।", "और कुछ?"]),
    ("", []),
])
def test_sentences(text, pieces):
    assert voice.sentences(text) == pieces


def test_the_first_sentence_starts_while_the_rest_waits(toby_voice, speech):
    toby_voice.say("First one. Second one. Third one.")
    assert speech.started.wait(3)
    assert speech.said == ["First one."]
    speech.finish.set()
    toby_voice.wait()
    assert speech.said == ["First one.", "Second one.", "Third one."]


def test_stop_drops_the_sentences_that_were_waiting(toby_voice, speech):
    toby_voice.say("First one. Second one.")
    assert speech.started.wait(3)
    toby_voice.stop()
    toby_voice.wait()
    time.sleep(0.05)
    assert speech.said == speech.cut == ["First one."]


def test_a_voice_can_say_a_reply_as_a_whole(toby_voice, speech):
    whole, speech_says = [], speech.said
    speech.finish.set()
    toby_voice._engine.reply = lambda pieces, volume, going: len(pieces) > 1 and not whole.append(pieces)
    toby_voice.say("One. Two.")
    toby_voice.say("Three.")
    toby_voice.wait()
    assert whole == [["One.", "Two."]] and speech_says == ["Three."]


# ---- stop at once ------------------------------------------------------------------


class Talker:
    """A voice in the middle of a sentence."""

    def __init__(self):
        self.said, self.on = [], True

    def talking(self):
        return self.on

    def stop(self):
        self.on = False

    def say(self, text, slower=0, volume=100):
        self.said.append(text)
        self.how = (slower, volume)


@pytest.fixture
def talker(ov):  # noqa: F811
    ov.voice = Talker()
    yield ov.voice
    ov.voice = None


@pytest.fixture
def press(ov, monkeypatch):  # noqa: F811
    """Press the talk key; says what the bar was told to do."""
    posted = []
    monkeypatch.setattr(overlay.winapi, "note_front", lambda: None)
    monkeypatch.setattr(ov, "_post", lambda kind, *data: posted.append(kind))

    def _press(hold):
        posted.clear()

        def wait(is_down, on_hold):
            assert not (ov.voice and ov.voice.on)  # already silent, before it's clear if this is a hold
            if hold:
                on_hold()
            return hold

        monkeypatch.setattr(overlay.ears, "wait_for_release", wait)
        ov._hotkey_pressed()
        return list(posted)

    return _press


def test_a_tap_only_silences_toby_and_the_next_one_hides_the_bar(talker, press):
    assert press(hold=False) == [] and not talker.on
    assert press(hold=False) == ["toggle"]


def test_holding_the_key_silences_toby_and_listens(talker, press):
    assert press(hold=True) == ["talk_start", "talk_stop"] and not talker.on


def test_a_tap_silences_toby_with_voice_input_off(ov, talker, press):  # noqa: F811
    ov.cfg["voice_input"] = False
    assert press(hold=False) == [] and press(hold=False) == ["toggle"]


def test_escape_silences_toby_first(ov, talker):  # noqa: F811
    ov.visible = True
    ov._on_escape()
    assert not talker.on and ov.visible
    ov._on_escape()
    assert not ov.visible


def test_escape_in_the_hud_silences_toby_first(hud_ov):  # noqa: F811
    hud_ov.voice = talker = Talker()
    hud_ov.hud._on_escape()
    assert not talker.on and not hud_ov.hud.closing
    hud_ov.hud._on_escape()
    assert hud_ov.hud.closing
    hud_ov.voice = None


def test_toby_never_talks_over_you(ov, talker):  # noqa: F811
    ov.muted, ov.recorder = False, FakeRecorder()
    ov.recorder.start()
    overlay.Overlay.speak(ov, "Time's up.")
    ov.recorder.stop()
    overlay.Overlay.speak(ov, "Tea is ready.")
    assert talker.said == ["Tea is ready."]


# ---- calm voice --------------------------------------------------------------------


@pytest.mark.parametrize("start, now, quiet", [
    ("22:00", "21:59", False), ("22:00", "22:00", True), ("22:00", "03:00", True), ("22:00", "07:00", False),
    ("00:30", "23:00", False), ("00:30", "01:00", True), ("00:30", "12:00", False), ("", "23:00", False),
])
def test_quiet_hours(monkeypatch, start, now, quiet):
    monkeypatch.setattr(voice.time, "strftime", lambda fmt: now)
    assert voice.late({"quiet_hours": start}) is quiet


def test_each_sentence_keeps_its_own_speed_and_volume(toby_voice, speech):
    speech.finish.set()
    toby_voice.say("Sorry. No internet.", slower=3, volume=60)
    toby_voice.say("Done.")
    toby_voice.wait()
    assert speech.how == [(-2, 60), (-2, 60), (1, 100)]


@pytest.mark.parametrize("quiet, sorry, said, how", [
    (False, False, "It broke.", (0, 100)), (False, True, "Sorry. It broke.", (1, 100)),
    (True, False, "It broke.", (2, 60)), (True, True, "Sorry. It broke.", (3, 60)),
])
def test_problems_are_said_gently_and_nights_are_quiet(ov, talker, monkeypatch, quiet, sorry, said, how):  # noqa: F811
    monkeypatch.setattr(overlay, "late", lambda cfg: quiet)
    ov.muted = False
    overlay.Overlay.speak(ov, "It broke.", sorry=sorry)
    assert talker.said == [said] and talker.how == how


def test_a_failed_answer_is_gentle_aloud_but_exact_on_screen(ov, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(ov, "speak", lambda text, sorry=False: told.append((text, sorry)))
    ov._on_reply("I can't reach Groq.", False)
    ov._on_reply("Opened Spotify.", True)
    assert told == [("I can't reach Groq.", True), ("Opened Spotify.", False)]
    assert voice.gentle("Sorry, no luck.") == "Sorry, no luck."


def test_quiet_hours_setting(ov):  # noqa: F811
    ov._show_settings()
    ov._set_quiet(overlay._moved("22:00", 30))
    assert ov.cfg["quiet_hours"] == "22:30"
    ov._set_quiet("")
    assert not voice.late(ov.cfg)
