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


def test_local_command_runs_without_ai(assistant, pc):
    reply, ok = assistant.handle("make it quieter")
    assert ok and reply == "Turning it down."


def test_without_semantic(monkeypatch):
    from toby import semantic

    monkeypatch.setattr(semantic, "available", lambda: False)
    assert intents.match("make it quieter") is None
