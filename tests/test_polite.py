"""Friendly words around a request change nothing: not what Toby does, and not a message or a name."""

import threading

import pytest
from test_apps import phone  # noqa: F401

from toby import coding, orchestrator, polite, recipes, tasks, tools
from toby.apps import ready, spotify


@pytest.mark.parametrize("text, short", [
    ("hey toby, can u open Chrome pls", "open Chrome"), ("bro open chrome", "open chrome"), ("Kindly open chrome!", "open chrome"),
    ("can you please open chrome bro", "open chrome"), ("open chrome yaar", "open chrome"), ("open chrome na", "open chrome"),
    ("hey open chrome", "open chrome"), ("hey there", "hey there"), ("hey bro", "hey"), ("hey toby", ""), ("please", "please"), ("pls", "pls"),
    ("sam is my bro", "sam is my bro"), ("play na na na", "play na na na"), ("play rocket man", "play rocket man"), ("no thanks", "no thanks"),
    ("open chrome, Toby", "open chrome"), ("stop toby", "stop"), ("stop it please toby", "stop it"), ("open it for me bro", "open it for me"),
    # the last word is what it's about
    ("who is toby", "who is toby"), ("forget about toby", "forget about toby"), ("open project Toby", "open project Toby"), ("message bhai pls", "message bhai"),
    ("the magic word is please", "the magic word is please"), ("sam called me bro", "sam called me bro"), ("play mere yaar", "play mere yaar")])
def test_only_the_friendly_words_go(text, short):
    assert polite.bare(text) == short


def test_other_people_are_other_jobs():
    assert recipes._key("message bro") != recipes._key("message bhai")
    assert recipes._key("open my project toby") != recipes._key("open my project") == recipes._key("can u open my project bro")


def test_claude_hears_the_whole_idea():
    assert coding.idea_in("I want Claude to fix Toby")["idea"] == "fix Toby"


@pytest.mark.parametrize("said, note", [("bro task 1: say See you there bro!", "say See you there bro"), ("also write Thanks dude", "also write Thanks dude")])
def test_a_change_keeps_your_words(monkeypatch, said, note):
    go, notes = threading.Event(), []
    runner = tasks.Runner(lambda text: (go.wait(5), ("", True))[1], lambda t: None)
    task = runner.submit("write a letter")
    monkeypatch.setattr(runner, "redirect", lambda task_id, text, kind="": notes.append(text) or True)
    orchestrator.route(said.replace("task 1", f"task {task.id}"), runner)
    go.set()
    assert notes == [note]


@pytest.fixture
def steps(cfg, monkeypatch):
    monkeypatch.setattr(tools, "find_app", lambda name, score=70: ("x", "appsfolder", "x") if name.lower() in ("spotify", "whatsapp") else None)
    return lambda text: (ready.find(text, cfg) or {}).get("steps")


@pytest.mark.parametrize("text, song", [("play starboy pls", "starboy"), ("can u play starboy bro", "starboy"), ("play the song starboy", "starboy"),
                                        ("play song 2", "song 2"), ("play a boy named sue", "a boy named sue"),
                                        ("play me a song called starboy", "starboy")])
def test_a_song_is_only_its_name(steps, text, song):
    assert steps(text) == [["play_song", {"song": song}]]


def test_a_message_keeps_your_words(steps):
    assert steps("pls message mom hi bro")[0][1] == {"to": "mom", "text": "hi bro", "app": "WhatsApp"}


@pytest.mark.parametrize("text", ["message mom hi and rahul hello", "message mom hi and tell rahul hello", "message mom that I'm late and dad too",
                                  "message mom hi and rahul I'm late", "message mom that I'm late and dad that I'm early", "message mom hi, rahul hello",
                                  "message mom that I'm late and my dad too", "message mom that I'm late and lock my pc",
                                  "tell mom on whatsapp that I'm late and send rahul hello", "message mom hi and hello to rahul",
                                  "message mom that I'm late also rahul", "message mom hi and sam and dad",
                                  "play lofi beats on yt", "play reels on insta"])
def test_two_people_and_other_places_need_the_ai(steps, text):
    assert steps(text) is None


@pytest.mark.parametrize("words", ["I'm late and dinner is cold", "hi and how are you", "I'm at the shop, back soon", "I also bought milk",
                                   "I'm tired and going home", "sorry, the bus was late and full"])
def test_one_message_with_and_in_it_is_still_one(steps, words):
    assert steps(f"message mom that {words}")[0][1]["text"] == words


# ---- music and volume, without the AI ------------------------------------------------------------

@pytest.mark.parametrize("text, level", [("set volume to 50", 50), ("volume 30%", 30), ("lower the volume to 20", 20), ("turn the volume up to 80 pls", 80),
                                         ("volume 200", 100)])
def test_volume_goes_to_the_number(assistant, monkeypatch, text, level):
    did = []
    monkeypatch.setitem(tools.TOOLS["media_keys"], "fn", lambda action, level=0: did.append((action, level)) or "ok")
    assert assistant.quick_intent(text) == f"Volume set to about {level}%." and did == [("set_volume", level)]


@pytest.mark.parametrize("text", ["play", "play music", "play some good music", "start the music", "resume the song"])
def test_play_never_pauses_or_skips(assistant, pc, monkeypatch, text):
    monkeypatch.setattr(spotify, "window", lambda: object())
    monkeypatch.setattr(spotify, "playing", lambda win: spotify.Song("Halo", "Beyoncé"))
    assert assistant.quick_intent(text) == "Halo by Beyoncé is playing already in Spotify." and pc.keys == []


def test_stop_never_starts_a_song(pc, monkeypatch):
    halo = spotify.Song("Halo", "Beyoncé")
    monkeypatch.setattr(spotify, "window", lambda: object())
    monkeypatch.setattr(spotify, "playing", lambda win: halo if len(pc.keys) % 2 else None)  # each press turns it over
    assert "nothing to stop" in tools.media_keys("pause") and len(pc.keys) == 2
    monkeypatch.setattr(spotify, "playing", lambda win: None if len(pc.keys) % 2 else halo)
    assert tools.media_keys("pause") == "Paused Halo by Beyoncé in Spotify." and len(pc.keys) == 3


def test_without_a_player_the_ai_finds_one(assistant, pc):
    assert assistant.quick_intent("play music") is None and pc.keys == []


@pytest.mark.parametrize("text", ["open the file", "open that pdf", "open my document"])
def test_which_file_is_a_question_for_the_ai(assistant, pc, text):
    assert assistant.quick_intent(text) is None and pc.launched == []


def test_short_names_of_sites(assistant, pc):
    assert assistant.quick_intent("open yt") == "Opening yt in the browser." and pc.browser == ["https://www.youtube.com"]
