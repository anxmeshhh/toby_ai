"""Toby's voice, with a pretend speech engine: nothing is ever played."""

import threading
import time

import pytest
from test_overlay import FakeRecorder, hud_ov, ov  # noqa: F401  (fixtures)

from toby import chat, orpheus, overlay, tasks, tools, voice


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


class Memory:
    """A sound that goes to your phone, not to the loudspeaker."""

    def __init__(self):
        self.Format = type("Format", (), {"Type": 0})()

    def GetData(self):
        return (1, 2, 3, 4)


@pytest.fixture
def for_phone(toby_voice, speech, monkeypatch):
    """Now the Windows engine only makes sounds in memory; .made: which."""
    import comtypes.client

    class Silent:
        made, where = [], []

        def Speak(self, text, flags):
            Silent.made.append(text)
            Silent.where.append(type(self.AudioOutputStream))

    monkeypatch.setattr(comtypes.client, "CreateObject", lambda name: {"SAPI.SpMemoryStream": Memory, "SAPI.SpVoice": Silent}[name]())
    return Silent


def test_an_answer_for_your_phone_is_made_and_never_played(toby_voice, speech, for_phone):
    got, done = [], threading.Event()
    toby_voice.make("First one. Second one.", lambda: True, lambda *sound: (got.append(sound), sound[2] and done.set()))
    assert done.wait(3) and got == [(b"\1\2\3\4", 22_050, False), (b"\1\2\3\4", 22_050, True)]
    assert for_phone.made == ["First one.", "Second one."] and set(for_phone.where) == {Memory} and speech.said == []


def test_what_he_says_here_only_waits_for_one_sentence_of_the_phones(toby_voice, speech, for_phone):
    order, first, go = [], threading.Event(), threading.Event()
    speech.finish.set()

    def give(*sound):
        order.append("phone")
        first.set()
        go.wait(3)

    toby_voice.make("One. Two. Three.", lambda: True, give)
    assert first.wait(3)
    toby_voice.stop()  # silence here has nothing to do with your phone
    toby_voice.say("Here.")
    speech_said, speech.Speak = speech.Speak, lambda text, flags: (order.append(text), speech_said(text, flags))
    go.set()
    end = time.monotonic() + 3
    while order.count("phone") < 3 and time.monotonic() < end:
        time.sleep(0.01)
    assert order == ["phone", "Here.", "phone", "phone"] or order == ["phone", "phone", "Here.", "phone"]


def test_a_sound_nobody_waits_for_is_not_made_and_a_broken_voice_ends_it(toby_voice, for_phone, monkeypatch):
    got, done = [], threading.Event()
    toby_voice.make("One. Two.", lambda: False, lambda *sound: got.append(sound))
    monkeypatch.setattr(voice.Sapi, "sound", lambda self, text, rate, going: 1 / 0)
    toby_voice.make("Three. Four.", lambda: True, lambda *sound: (got.append(sound), done.set()))
    assert done.wait(3) and got == [(b"", 0, True)] and not for_phone.made


def test_a_long_answer_is_said_for_two_minutes_at_most(toby_voice, for_phone):
    done = threading.Event()
    toby_voice.make("This is a sentence. " * 500, lambda: True, lambda sound, rate, last: last and done.set())
    assert done.wait(5) and len(for_phone.made) == 99 and set(for_phone.made) == {"This is a sentence."}


def test_a_voice_that_goes_ends_what_it_was_making(toby_voice, for_phone):
    first, go, ends = threading.Event(), threading.Event(), []
    toby_voice.make("One. Two. Three.", lambda: True, lambda sound, rate, last: (ends.append(last), first.set(), go.wait(3)))
    assert first.wait(3)
    toby_voice.close()
    go.set()
    end = time.monotonic() + 3
    while not ends[-1] and time.monotonic() < end:
        time.sleep(0.01)
    assert ends[-1] is True


def test_stop_drops_the_sentences_that_were_waiting(toby_voice, speech):
    toby_voice.say("First one. Second one.")
    assert speech.started.wait(3)
    toby_voice.stop()
    toby_voice.wait()
    time.sleep(0.05)
    assert speech.said == speech.cut == ["First one."]


def test_only_a_moment_goes_to_the_online_voice(toby_voice, speech):
    whole = []
    speech.finish.set()
    toby_voice._engine.reply = lambda pieces, volume, going: len(pieces) > 1 and not whole.append(pieces)
    toby_voice.say("One. Two.", moment=True)
    toby_voice.say("Three.", moment=True)  # it says no
    toby_voice.say("Four. Five.")
    toby_voice.wait()
    assert whole == [["One.", "Two."]] and speech.said == ["Three.", "Four.", "Five."]


class Broken:
    """A voice that fails on every sentence from the second on."""

    label, voices = "Kokoro", []

    def __init__(self, name):
        self.tried = []

    def say(self, text, rate, volume, going):
        self.tried.append(text)
        if text != "One.":
            raise ValueError("no sound")

    def playing(self):
        return False

    def cut(self):
        pass


def test_a_broken_voice_is_never_a_silence(speech, ov, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(overlay.buddy, "notify", lambda text, *a, **k: told.append(text))
    monkeypatch.setattr(overlay.kokoro, "available", lambda: True)
    speech.finish.set()
    ov.voice = v = voice.Voice(engine=Broken)
    try:
        v.say("One. Two. Three.")
        v.wait()
        assert v._engine.tried == ["One.", "Two."] and speech.said == ["Two.", "Three."]  # the same sentence again
        ov._voice_news()
        assert v.now == "Fake" and "for now" in ov.voice_status["text"].cget("text")
        v.say("Four.")
        v.wait()
        ov._voice_news()
        assert speech.said[-1] == "Four." and len(told) == 1 and "Kokoro voice stopped working" in told[0]
    finally:
        v.close()
        ov.voice = None


# ---- stop at once ------------------------------------------------------------------


class Talker:
    """A voice in the middle of a sentence."""

    def __init__(self):
        self.said, self.on = [], True

    def talking(self):
        return self.on

    def stop(self):
        self.on = False

    def say(self, text, slower=0, volume=100, moment=False):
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


# ---- which voice for what ------------------------------------------------------------


def job(seconds, *skills, reply="All done.", **more):
    return tasks.Task(1, "x", reply=reply, started=time.time() - seconds, skills=set(skills), **more)


def test_moments_are_chats_and_the_end_of_a_big_job(ov, monkeypatch):  # noqa: F811
    assert ov._is_moment(job(90, "web_answer", "open_web"))
    assert not ov._is_moment(job(5, "open_web")) and not ov._is_moment(job(90))  # small; or what it did isn't known
    assert not ov._is_moment(job(90, "open_web", ok=False)) and not ov._is_moment(job(90, "open_web", waited=60))
    monkeypatch.setattr(chat, "_talk", chat.Talk(False, [{"who": "toby", "said": "Tea, I'd say."}]))
    assert ov._is_moment(job(1, reply="Tea, I'd say.")) and not ov._is_moment(job(1, reply="You have 2 mails."))
    chat._talk.private = True
    assert not ov._is_moment(job(1, reply="Tea, I'd say."))
    assert not ov._is_moment(job(90, "open_web", secret="between us"))


@pytest.mark.parametrize("skill", ["gmail_read", "gmail_search", "calendar_agenda", "message_contact", "reply_here", "notes",
                                   "memory", "read_window", "look_at_window", "clipboard", "clips", "ask_file", "find_files",
                                   "search_knowledge", "run_command", "a_new_skill"])
def test_nothing_private_is_a_moment(ov, skill):  # noqa: F811
    assert not ov._is_moment(job(90, "open_web", skill))


def test_the_list_has_only_real_skills():
    assert orpheus.NOT_PRIVATE - {"plan"} <= set(tools.TOOLS)


def test_a_task_knows_its_skills(ov, monkeypatch):  # noqa: F811
    task = tasks.Task(1, "x")
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    monkeypatch.setattr(ov.assistant, "_perform", lambda *a, **k: "ok")
    ov.assistant.run_tool("system_status", {})
    assert task.skills == {"system_status"}


def test_the_bar_says_which_moments(ov, talker, monkeypatch):  # noqa: F811
    said = []
    monkeypatch.setattr(ov, "speak", lambda text, sorry=False, moment=False, called=False: said.append(moment))
    ov._on_reply("Opened Spotify.", True)
    ov._on_reply("Tea, I'd say.", True, True)
    for kind in ("focus", "day chat", "reminder", "watch"):
        ov._on_buddy(overlay.buddy.Message("Time for a break.", kind, True))
    assert said == [False, True, True, True, False, False]


def test_the_chip_shows_the_voice(ov, talker):  # noqa: F811
    ov.muted, ov.cfg["voice_engine"] = False, "groq"
    for now, shown in (("Orpheus", "Voice on · Orpheus"), ("Kokoro", "Voice on · Kokoro"), ("Zira", "Voice on (Windows voice for now)")):
        talker.now, talker.broken, talker.why = now, "", ""
        ov._voice_news()
        assert ov.voice_status["text"].cget("text") == shown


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
    monkeypatch.setattr(ov, "speak", lambda text, sorry=False, moment=False, called=False: told.append((text, sorry)))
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
