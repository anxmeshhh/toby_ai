"""Commands by meaning (fake embedder: shared words = similar; thresholds were tuned on the real model)."""

import pytest

from toby import intents


@pytest.fixture(autouse=True)
def fresh_table():
    intents._table = None
    yield
    intents._table = None


@pytest.mark.parametrize("said, tool, args", [
    ("make it quieter", "media_keys", {"action": "volume_down"}),
    ("skip this song", "media_keys", {"action": "next"}),
    ("open the app I write code in", "open_app", {"name": "vs code"}),
])
def test_confident_matches(said, tool, args):
    hit = intents.match(said)
    assert hit and hit[:2] == (tool, args)


@pytest.mark.parametrize("said", [
    "what is the volume of a sphere",
    "open my downloads folder",  # folders, files, tabs and sites are never apps
    "open github.com",
    "listen to songs",  # app descriptions only count after open/launch/start
])
def test_no_match(said):
    assert intents.match(said) is None


@pytest.mark.parametrize("said", ["pause the timer", "mute the mic", "what's the next song", "skip to 2:30", "add this song to my playlist"])
def test_something_else_than_a_key(said, monkeypatch):
    monkeypatch.setattr(intents, "ACTION_MIN", 0)  # however close it sounds
    assert intents.match(said) is None


def test_the_other_way_is_never_pressed(monkeypatch):
    monkeypatch.setattr(intents, "ACTION_MIN", 0)
    assert intents.match("go to the previous track")[1]["action"] != "next"


def test_an_app_shares_a_real_word_with_its_example(monkeypatch):
    monkeypatch.setattr(intents, "APP_MIN", 0)
    assert intents.match("open this") is None and intents.match("open the spreadsheet")[1] == {"name": "excel"}


@pytest.mark.parametrize("said", ["don't skip this song", "do not mute", "never mute the sound", "mute this chat", "mute the tab", "is it too loud"])
def test_the_opposite_or_another_thing_presses_no_key(monkeypatch, said):
    monkeypatch.setattr(intents, "ACTION_MIN", 0.0)  # however close it sounds
    assert intents.match(said) is None


def test_local_command_runs_without_ai(assistant, pc):
    reply, ok = assistant.handle("make it quieter")
    assert ok and reply == "Turning it down."


def test_without_semantic(monkeypatch):
    from toby import semantic

    monkeypatch.setattr(semantic, "available", lambda: False)
    assert intents.match("make it quieter") is None
