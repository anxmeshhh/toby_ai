"""Playing one song in Spotify, on a pretend Spotify. The real one is never read or pressed."""

from types import SimpleNamespace as NS

import pytest
from test_uia import Items

from toby import core, tools, uia, winapi
from toby.apps import spotify
from toby.apps.spotify import Song, fits

HWND, REAL_WINDOW = 7, spotify.window  # conftest hides the real one from every test
IDLE = "Spotify Premium"


class Player:
    """A window with a title, and Play buttons that change it. rows: the words around a button, [] in the library."""

    def __init__(self):
        self.open, self.title, self.asked, self.pressed = True, IDLE, [], []
        self.buttons, self.rows, self.plays = {}, {}, True

    def shows(self, name, title, row=None, kind="Button"):
        self.buttons[name] = title, kind
        song, _, artist = name.removeprefix("Play ").rpartition(" by ")
        self.rows[name] = [song, artist, "4:21"] if row is None else row

    def controls(self, hwnds, name=""):
        return [uia.Control(n, kind, (0, 0, 1, 1), None) for n, (_, kind) in self.buttons.items()]

    def press(self, button):
        self.pressed.append(button.name)
        if self.plays:
            self.title = self.buttons[button.name][0]
        return "pressed"

    def launch(self, kind, target):
        self.asked.append(target)
        self.open = True


@pytest.fixture
def player(monkeypatch):
    p = Player()
    monkeypatch.setattr(winapi, "windows", lambda: [winapi.Window(HWND, p.title, "Spotify.exe")] if p.open else [])
    monkeypatch.setattr(spotify, "window", REAL_WINDOW)
    monkeypatch.setattr(winapi, "title", lambda hwnd: p.title)
    monkeypatch.setattr(uia, "controls", p.controls)
    monkeypatch.setattr(uia, "press", p.press)
    monkeypatch.setattr(spotify, "_row", lambda button: p.rows[button.name])
    monkeypatch.setattr(tools, "launch", p.launch)
    for name in ("OPENS", "FINDS", "STARTS", "KEY"):
        monkeypatch.setattr(spotify, name, 0.25)  # one look
    return p


@pytest.mark.parametrize("asked, name, artist, fit", [
    ("halo by beyonce", "Halo", "Beyoncé", True), ("Halo", "Halo", "Beyoncé", True), ("halo by beyonce", "Halo", "", None),
    ("halo by beyonce", "Halo", "LOTTE", False), ("halo by beyonce", "Halo - Live", "Beyoncé", False),
    ("straight up by karan aujla", "Straight Up (feat. Ikky)", "Karan Aujla, Ikky", True),
    ("let it be by beatles", "Let It Be - Remastered 2009", "The Beatles", True),
    ("stand by me", "Stand by Me", "Ben E. King", True), ("stand by me by ben e king", "Stand By Me", "Ben E. King", True),
    ("dont stop me now", "Don’t Stop Me Now", "Queen", True), ("the sound of silence by simon and garfunkel",
     "The Sound of Silence", "Simon & Garfunkel", True), ("करन", "कारन", "X", False), ("lofi", "lofi beats", "Spotify", False),
    ("with or without you by u2", "With Or Without You", "U2", True), ("halo", "Halo (Remix)", "Beyoncé", False)])
def test_the_same_song_loosely_but_never_another_one(asked, name, artist, fit):
    assert fits(asked, Song(name, artist)) is fit


def test_presses_the_song_you_asked_for(player):
    player.shows("Play Halo by LOTTE", "LOTTE - Halo")
    player.shows("Play Halo by Beyoncé", "Beyoncé - Halo")
    assert spotify.play_song("halo by beyonce") == "Playing Halo by Beyoncé."
    assert player.pressed == ["Play Halo by Beyoncé"] and player.asked == ["spotify:search:halo%20by%20beyonce"]


def test_the_artist_may_only_be_in_the_row(player):
    player.shows("Play Halo", "Beyoncé - Halo", row=["Halo", "Beyoncé", "4:21"])
    assert spotify.play_song("halo by beyonce") == "Playing Halo by Beyoncé."


@pytest.mark.parametrize("row", [["Halo", "LOTTE", "3:02"], ["Halo", "Song"], []])
def test_someone_elses_song_or_no_artist_at_all_is_not_pressed(player, row):
    player.shows("Play Halo", "LOTTE - Halo", row=row)
    said = spotify.play_song("halo by beyonce")
    assert not player.pressed and "pressed nothing" in said and "search is open" in said


@pytest.mark.parametrize("row", [[], ["Halo", "Playlist • 12 songs"], ["Halo", "Album • Beyoncé"], ["Halo"]])
@pytest.mark.parametrize("button", ["Play Halo", "Play Halo by Beyoncé"])
def test_a_playlist_with_the_songs_name_is_not_the_song(player, row, button):
    player.shows(button, "Someone - Else", row=row)  # your library is listed before the results
    assert "pressed nothing" in spotify.play_song("halo") and not player.pressed
    player.shows("Play Halo ", "Beyoncé - Halo", row=["Halo", "Song • Beyoncé"])
    assert spotify.play_song("halo") == "Playing Halo by Beyoncé." and player.pressed == ["Play Halo "]


def test_stand_by_me_is_not_stand(player):
    player.shows("Play Stand by Me", "Ben E. King - Stand by Me", row=["Stand by Me", "Ben E. King", "3:00"])
    assert "pressed nothing" in spotify.play_song("stand") and not player.pressed
    assert spotify.play_song("stand by me") == "Playing Stand by Me by Ben E. King."


def test_only_buttons_count(player):
    player.shows("Play Halo by Beyoncé", "Beyoncé - Halo", kind="ListItem")
    assert "pressed nothing" in spotify.play_song("halo") and not player.pressed


def test_says_what_really_plays(player):
    player.shows("Play Halo by Beyoncé", "Adele - Hello")
    assert spotify.play_song("halo") == "I pressed play on halo, but Spotify is playing Hello by Adele."
    player.plays = False
    assert spotify.play_song("halo") == "I pressed play on halo, but Spotify still shows Hello by Adele."
    player.title = IDLE
    assert "doesn't show that anything is playing" in spotify.play_song("halo")


def test_a_song_that_plays_already_is_left_alone(player):
    player.title = "Beyoncé - Halo"
    assert spotify.play_song("halo by beyonce") == "Halo by Beyoncé is playing already."
    assert not player.asked and not player.pressed


def test_starts_spotify_first_or_says_it_did_not_open(player, monkeypatch):
    player.open = False
    player.shows("Play Halo by Beyoncé", "Beyoncé - Halo")
    assert spotify.play_song("halo") == "Playing Halo by Beyoncé."
    player.open, player.title = False, IDLE
    monkeypatch.setattr(tools, "launch", lambda kind, target: None)
    with pytest.raises(tools.ToolError, match="didn't open"):
        spotify.play_song("halo")


def test_you_hear_what_really_plays_without_the_ai(cfg, events, player):
    player.shows("Play Halo by Beyoncé", "Beyoncé - Halo")
    a = core.Assistant(cfg, events)
    a.brain.ask = lambda text: pytest.fail("no AI needed")
    assert a.handle("play halo by beyonce") == ("Playing Halo by Beyoncé.", True)
    player.title = IDLE
    assert "pressed nothing" in a.handle("play hello by adele on spotify")[0]


def test_without_the_app_it_is_the_website_and_only_a_search(assistant, pc, monkeypatch):
    monkeypatch.setattr(tools, "app_index", lambda refresh=False: [("Word", "word")])
    assert "opened its website" in assistant.handle("open spotify")[0]
    monkeypatch.setattr(tools, "launch", lambda kind, target: (_ for _ in ()).throw(OSError("no app for spotify:")))
    assert assistant.handle("play halo on spotify")[0] == "Here's halo in Spotify. Press play on the one you want."
    assert pc.browser == ["https://open.spotify.com", "https://open.spotify.com/search/halo"]


# ---- the words around a button -----------------------------------------------------------------------

class Part:
    def __init__(self, name="", kind="group", inside=()):
        self.CurrentName, self.CurrentControlType, self.inside, self.parent = name, kind, inside, None
        for part in inside:
            part.parent = self

    def FindAll(self, scope, wanted):
        return Items(p for part in self.inside for p in (part, *part.FindAll(scope, wanted)))


@pytest.mark.parametrize("above, words", [("Results", ["Halo", "LOTTE"]), ("Your Library", [])])
def test_the_row_ends_where_the_next_song_starts(monkeypatch, above, words):
    play = Part("Play Halo", "button")
    row = Part("", inside=(Part("", inside=(play,)), Part("Halo", "link"), Part("LOTTE", "link"),
                           Part("Save to Your Library", "button")))
    Part(above, inside=(Part("", inside=(row, Part("", inside=(Part("Play Halo", "button"), Part("Beyoncé", "link"))))),))
    names = NS(TreeScope_Subtree=7, UIA_ButtonControlTypeId="button")
    auto = NS(CreateTrueCondition=lambda: True, ControlViewWalker=NS(GetParentElement=lambda part: part.parent))
    monkeypatch.setattr(uia, "_automation", lambda: (names, auto))
    assert spotify._row(uia.Control("Play Halo", "Button", (), play)) == words


# ---- the media keys, and "what's playing?" ----------------------------------------------------------

@pytest.fixture
def keys(player, monkeypatch):
    """keys("title after the press"): what the pretend Spotify shows then."""
    def after(title):
        monkeypatch.setattr(tools, "_press", lambda vk, times=1: setattr(player, "title", title))
    return after


@pytest.mark.parametrize("said, before, then, reply", [
    ("next song", "Adele - Hello", "Beyoncé - Halo", "Playing Halo by Beyoncé in Spotify."),
    ("next song", "Adele - Hello", "Adele - Hello", "I pressed next, but Spotify still shows Hello by Adele."),
    ("pause the music", "Adele - Hello", IDLE, "Paused Hello by Adele in Spotify."),
    ("play", IDLE, "Adele - Hello", "Playing Hello by Adele in Spotify."),
    ("resume", IDLE, IDLE, "I pressed play/pause. Spotify isn't playing anything, and I can't see what other players play.")])
def test_media_keys_say_what_spotify_shows(assistant, player, keys, monkeypatch, said, before, then, reply):
    from toby import intents

    found = {"next song": "next", "pause the music": "play_pause"}
    monkeypatch.setattr(intents, "match", lambda t: ("media_keys", {"action": found[t]}, "Skipping.", 0.9))
    player.title = before
    keys(then)
    assert assistant.handle(said) == (reply, True)
    player.open = False  # then only what was pressed
    assert "Spotify" not in assistant.handle(said)[0]


@pytest.mark.parametrize("said", ["what's playing?", "What song is this?", "what’s this song called", "which song is playing right now",
                                  "what is playing on spotify"])
def test_whats_playing_only_looks(assistant, player, pc, said):
    player.title = "Beyoncé - Halo"
    assert assistant.handle(said) == ("That's Halo by Beyoncé, in Spotify.", True)
    player.title = IDLE
    assert "isn't playing anything" in assistant.handle(said)[0]
    player.open = False
    assert "isn't open" in assistant.handle(said)[0] and not pc.keys


def test_no_doubt_is_added_when_the_title_was_read():
    from toby import verify

    for result, doubt in (("Playing Halo by Beyoncé in Spotify.", False), ("pressed next; I can't see what's playing", True)):
        said = verify.guard("Halo is playing.", [("media_keys", {"action": "next"}, result)], False)
        assert ("can't tell if it's playing" in said) is doubt
