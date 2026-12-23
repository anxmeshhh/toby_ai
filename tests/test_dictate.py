"""Dictation, with a fake microphone, fake Whisper and fake windows: nothing is ever typed for real."""

import pytest
from test_overlay import ov, texts  # noqa: F401  (ov: a fixture)

from toby import config, dictate, ears, tools, winapi

DOC = winapi.Window(7, "Letter - Word", "WINWORD.EXE")
TRANSCRIBE = ears.transcribe


class Mic:
    def __init__(self, broken=False):
        self.broken, self.log = broken, []

    def start(self):
        if self.broken:
            raise ears.EarsError("I can't use a microphone.")
        self.log.append("on")

    def stop(self):
        self.log.append("off")
        return b"wav"


@pytest.fixture
def desk(monkeypatch):
    """You're in Word. .typed: what reached it; .told: what Toby showed; .talk(): one dictation."""
    class Desk:
        front, heard = DOC, "Dear Sam,\nsee you at 6."
        typed, told = [], []

        def talk(self, cfg, mic=None):
            keys = iter([True, True, False])
            mic = mic or Mic()
            dictate.once(cfg, lambda *a: self.told.append(a), lambda: next(keys, False), mic)
            return mic

    d = Desk()
    d.typed, d.told = [], []
    monkeypatch.setattr(winapi, "front", lambda: d.front.hwnd if d.front else 0)
    monkeypatch.setattr(winapi, "window", lambda hwnd: d.front)
    monkeypatch.setattr(ears, "transcribe", lambda cfg, wav: d.heard)
    monkeypatch.setattr(tools, "type_text", lambda win, text, send=(): d.typed.append((win, text, send)))
    return d


def test_your_words_are_typed_where_you_were_without_enter(cfg, desk):
    mic = desk.talk(cfg)
    assert desk.typed == [(DOC, "Dear Sam, see you at 6.", ())]
    assert mic.log == ["on", "off"] and [s for s, _ in desk.told] == ["pressed", "listening", "writing", "done"]


def test_moving_to_another_window_shows_the_words_instead(cfg, desk, monkeypatch):
    def slow(cfg, wav):
        desk.front = winapi.Window(8, "Chat", "chat.exe")
        return "see you at 6"

    monkeypatch.setattr(ears, "transcribe", slow)
    desk.talk(cfg)
    assert desk.typed == [] and desk.told[-1] == ("problem", "You're in another window now. You said: see you at 6")


def test_nothing_is_recorded_without_a_place_to_type(cfg, desk):
    tools.set_permission("type_into", "off", cfg)
    assert "on" not in desk.talk(cfg).log and "Permissions" in desk.told[-1][1]
    desk.front = None  # the desktop, or Toby itself
    assert "on" not in desk.talk(cfg).log and "Click where" in desk.told[-1][1]
    assert desk.typed == []


def test_silence_and_a_missing_microphone_are_explained(cfg, desk):
    desk.heard = ""
    desk.talk(cfg)
    assert desk.told[-1] == ("problem", "I didn't catch that.")
    assert desk.talk(cfg, Mic(broken=True)).log == ["off"]
    assert desk.told[-1] == ("problem", "I can't use a microphone.") and desk.typed == []


def test_it_follows_the_offline_setting(cfg, desk, monkeypatch):
    monkeypatch.setattr(ears, "transcribe", TRANSCRIBE)  # the real one, with a fake model and no way to Groq
    monkeypatch.setattr(ears, "_offline", lambda wav: "said on this PC")
    monkeypatch.setattr(config, "api_key", lambda cfg: pytest.fail("it went to Groq"))
    mic = Mic()
    mic.stop = lambda: ears.to_wav(bytes(2 * ears.RATE))
    keys = iter([True, False])
    dictate.once({**cfg, "stt_offline": True}, lambda *a: None, lambda: next(keys, False), mic)
    assert [text for _, text, _ in desk.typed] == ["said on this PC"]


def test_toby_is_quiet_and_deaf_to_its_name_meanwhile(ov):  # noqa: F811
    class Talking:
        said, stopped = [], 0

        def talking(self):
            return not self.stopped

        def stop(self):
            self.stopped += 1

        def say(self, text, **kw):
            self.said.append(text)

    ov.voice, ov.muted = Talking(), False
    speak = type(ov).speak  # the fixture replaces ov.speak
    ov._on_dictation("pressed", "")
    assert ov.voice.stopped == 1 and not ov.dictating
    ov._on_dictation("listening", "")
    speak(ov, "your timer is up")
    assert ov.dictating and ov.voice.said == []
    ov._on_dictation("writing", "")
    speak(ov, "your timer is up")
    assert not ov.dictating and ov.voice.said == ["your timer is up"]


def test_the_switch_and_what_the_bar_shows(ov, monkeypatch):  # noqa: F811
    calls = []
    monkeypatch.setattr(dictate, "start", lambda cfg, tell: calls.append("start"))
    monkeypatch.setattr(dictate, "stop", lambda: calls.append("stop"))
    ov._show_settings()
    assert "Ctrl+Alt+D" in texts(ov) and config.DEFAULTS["dictation"] is False
    ov._toggle_dictation()
    assert config.load()["dictation"] is True
    ov._toggle_dictation()
    assert calls == ["start", "stop"]
    ov.visible = False
    ov._on_dictation("listening", "")
    assert ov.dictation_opened and "Dictating" in ov.subtitle.cget("text")
    ov._on_dictation("done", "")
    assert not ov.visible and "Dictating" not in ov.subtitle.cget("text")
    ov._on_dictation("problem", "You said: hello")
    assert "You said: hello" in texts(ov) and ov.spoken == []
