"""Toby's voice, with a pretend speech engine: nothing is ever played."""

import threading
import time

import pytest

from toby import voice


class Speech:
    """Stands in for SAPI. Keeps "talking" until let_go() (or until it is cut off)."""

    Voice = type("T", (), {"GetDescription": lambda self: "Fake"})()

    def __init__(self):
        self.Rate = 0
        self.said, self.cut = [], []
        self.started, self.finish = threading.Event(), threading.Event()

    def GetVoices(self):
        return type("Tokens", (), {"Count": 0})()

    def Speak(self, text, flags):
        if flags & voice.SVSF_PURGE:
            self.cut.append(self.said[-1])
        else:
            self.said.append(text)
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
    ("**Two things**\n- milk\n- eggs\n\n…", ["Two things", "- milk", "- eggs"]),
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
