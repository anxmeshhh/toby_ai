"""Onboarding, with every answer scripted: no real typing, voices, network or Startup folder."""

import pytest

from toby import cli, config, onboarding


class Script:
    """Answers prompts in order. Each answer is (expected words in the question, answer)."""

    def __init__(self, monkeypatch, answers):
        self.answers = list(answers)
        self.asked = []
        monkeypatch.setattr(onboarding.Prompt, "ask", self.ask)
        monkeypatch.setattr(onboarding.Confirm, "ask", self.ask)

    def ask(self, prompt, **kw):
        question = str(prompt)
        self.asked.append(question)
        expected, answer = self.answers.pop(0)
        assert expected in question, f"expected a question about {expected!r}, got {question!r}"
        return kw.get("default") if answer is None else answer


class FakeVoice:
    said = []

    def __init__(self, enabled=True, name="", rate=0):
        self.name = name

    def voices(self):
        return ["Microsoft David Desktop - English (United States)", "Microsoft Zira Desktop - English (United States)"]

    def say(self, text):
        FakeVoice.said.append((self.name, text))

    def wait(self, timeout=0):
        pass

    def close(self):
        pass


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    import toby.voice

    monkeypatch.setattr(toby.voice, "Voice", FakeVoice)
    FakeVoice.said = []
    autostart = []
    monkeypatch.setattr(cli, "set_autostart", lambda on, quiet=False: autostart.append(on) or True)
    monkeypatch.setattr(cli, "_startup_file", lambda: config.HOME / "no-such.lnk")
    return autostart


def checks(monkeypatch, *results):
    import toby.brain

    seq = list(results)
    keys = []

    def check(cfg):
        keys.append(cfg["groq_api_key"])
        return seq.pop(0)

    monkeypatch.setattr(toby.brain, "check_connection", check)
    return keys


def test_full_walkthrough(monkeypatch, offline):
    keys = checks(monkeypatch, ("fail", "API key rejected"), ("ok", "groq"))
    s = Script(monkeypatch, [
        ("Enter", ""),                      # welcome
        ("Your name", "Ani"),
        ("Groq API key", "bad-key"),        # rejected → asked again
        ("Groq API key", "gsk_good"),
        ("Enter", ""),
        ("Speak replies", True),
        ("Voice", "2"),
        ("Keep this voice", True),
        ("Start Toby when you log in", True),
        ("Wake Toby now", True),
    ])
    assert onboarding.run(config.load()) is True
    saved = config.load()
    assert saved["user_name"] == "Ani" and saved["groq_api_key"] == "gsk_good"
    assert saved["voice"] and saved["voice_name"] == "Microsoft Zira Desktop"
    assert saved["onboarded"] is True
    assert keys == ["bad-key", "gsk_good"] and offline == [True]
    assert FakeVoice.said == [("Microsoft Zira Desktop", "Hello, Ani. I'm Toby.")]
    assert not s.answers


def test_pressing_enter_everywhere_works(monkeypatch, offline):
    Script(monkeypatch, [("Enter", ""), ("Your name", None), ("Groq API key", ""), ("Enter", ""),
                         ("Speak replies", None), ("Voice", None), ("Keep this voice", None),
                         ("Start Toby when you log in", None), ("Wake Toby now", None)])
    assert onboarding.run(config.load()) is True
    saved = config.load()
    assert saved["onboarded"] and saved["groq_api_key"] == "" and saved["voice"]
    assert offline == [False]


def test_text_only_and_no_start(monkeypatch):
    Script(monkeypatch, [("Enter", ""), ("Your name", "Sam"), ("Groq API key", ""), ("Enter", ""),
                         ("Speak replies", False), ("Start Toby when you log in", False),
                         ("Wake Toby now", False)])
    assert onboarding.run(config.load()) is False
    assert config.load()["voice"] is False


def test_rerun_keeps_existing_key(monkeypatch):
    cfg = config.load()
    cfg.update(groq_api_key="gsk_saved", onboarded=True)
    config.save(cfg)
    keys = checks(monkeypatch, ("ok", "groq"))
    Script(monkeypatch, [("Enter", ""), ("Your name", None), ("Groq API key", ""), ("Enter", ""),
                         ("Speak replies", False), ("Start Toby when you log in", None)])
    assert onboarding.run(config.load(), offer_start=False) is False
    assert config.load()["groq_api_key"] == "gsk_saved" and keys == ["gsk_saved"]


def test_first_start_runs_onboarding(monkeypatch):
    ran = []
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(onboarding, "run", lambda cfg: ran.append(1) or False)
    assert cli.main(["start"]) == 0
    assert ran == [1]


def test_setup_says_when_the_natural_voice_is_missing(cfg, monkeypatch):
    Script(monkeypatch, [("Speak replies", True), ("Voice", "1"), ("Keep this voice", True)])
    with onboarding.ui.console.capture() as shown:
        onboarding.step_voice(cfg)
    assert "isn't installed" in shown.get() and "/settings" in shown.get()


def test_natural_voice_only_asks_female_or_male(monkeypatch):
    monkeypatch.setattr(onboarding.kokoro, "available", lambda: True)
    Script(monkeypatch, [("Enter", ""), ("Your name", None), ("Groq API key", ""), ("Enter", ""),
                         ("Speak replies", None), ("female or male", "male"),
                         ("Start Toby when you log in", None), ("Wake Toby now", None)])
    onboarding.run(config.load())
    saved = config.load()
    assert saved["natural_voice"] == "am_michael" and FakeVoice.said == []
