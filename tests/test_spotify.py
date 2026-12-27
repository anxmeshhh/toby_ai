"""Playing one song in Spotify, on a pretend Spotify. The real one is never read or pressed."""

import time
from types import SimpleNamespace as NS
from urllib.parse import unquote

import pytest
from test_uia import Items

from toby import core, driving, tools, uia, winapi
from toby.apps import spotify
from toby.apps.spotify import Song, fits

HWND, REAL_WINDOW = 7, spotify.window  # conftest hides the real one from every test
IDLE = "Spotify Premium"


class Names:
    """UI Automation's names: each one stands for itself."""
    PropertyConditionFlags_IgnoreCase = PropertyConditionFlags_MatchSubstring = 0

    def __getattr__(self, name):
        return name


class Part:
    """One part of the pretend page."""
    CurrentIsEnabled = True
    CurrentBoundingRectangle = NS(left=0, top=0, right=1, bottom=1)

    def __init__(self, kind, name="", *inside):
        self.kind, self.CurrentName, self.CurrentControlType = kind, name, f"UIA_{kind}ControlTypeId"
        self.inside, self.parent = [], None
        for part in inside:
            self.add(part)

    def add(self, part):
        self.inside.append(part)
        part.parent = self

    def everything(self):
        return [self, *(p for part in self.inside for p in part.everything())]

    def FindAll(self, scope, wanted):
        return Items(p for p in self.everything() if wanted(p))

    def FindFirst(self, scope, wanted):
        return next(iter(self.FindAll(scope, wanted)), None)

    def GetRuntimeId(self):
        return (id(self),)


def contains(prop, value, flags):
    return lambda part: value.lower() in part.CurrentName.lower()


def has(prop, value):
    return {"UIA_IsOffscreenPropertyId": lambda part: True, "UIA_NamePropertyId": lambda part: part.CurrentName == value,
            "UIA_ControlTypePropertyId": lambda part: part.CurrentControlType == value}[prop]


class Player:
    """A window with a title, and a page built like Spotify's real search page (read on 2026-12-26)."""

    def __init__(self):
        self.open, self.title, self.asked, self.pressed = True, IDLE, [], []
        self.titles, self.plays = {}, True
        self.library, self.results = Part("DataGrid", "Your Library"), Part("DataGrid", "Search results")
        resume = Part("Button", "Play")
        self.titles[resume] = "Someone - Else"
        self.search = Part("Group", "Search for the last thing | Spotify", self.results)
        self.named = "Search for {} | Spotify"  # "": the page still shows the last search
        self.page = Part("Window", IDLE, self.library, self.search, Part(
            "Group", "Now playing bar", Part("Group", "Player controls", Part("Button", "Next"), resume)))

    def shows(self, name, says, title="", top=False, where=None):
        """A row like the real ones. says: "Song • Beyoncé", with Spotify's own spaces around the dot."""
        by = says.partition(" • ")[2]
        play = Part("Button", "Play" if top else f"Play {name}")
        words = [Part("DataItem", name, Part("Hyperlink", name)),
                 Part("DataItem", says.replace(" • ", "\xa0•\xa0"), *(Part("Hyperlink", a) for a in by.split(", ")))]
        cell = Part("DataItem", play.CurrentName, play)
        more = Part("DataItem", f"More options for {name} Add to Liked Songs", Part("Button", f"More options for {name}"))
        (where or self.results).add(Part("DataItem", name, Part(
            "Group", name, *([*words, cell] if top else [cell, *words, more]))))
        self.titles[play] = title or f"{by.split(', ')[0]} - {name}"
        return play

    def press(self, button):
        self.pressed.append(button.element)
        if self.plays:
            self.title = self.titles[button.element]
        return "pressed"

    def launch(self, kind, target):
        self.asked.append(target)
        self.open = True
        if self.named:
            self.search.CurrentName = self.named.format(unquote(target.removeprefix("spotify:search:")).title())


@pytest.fixture
def player(monkeypatch):
    p = Player()
    monkeypatch.setattr(winapi, "windows", lambda: [winapi.Window(HWND, p.title, "Spotify.exe")] if p.open else [])
    monkeypatch.setattr(spotify, "window", REAL_WINDOW)
    monkeypatch.setattr(winapi, "title", lambda hwnd: p.title)
    monkeypatch.setattr(uia, "_automation", lambda: (Names(), NS(
        ElementFromHandle=lambda hwnd: p.page, CreatePropertyCondition=has, CreatePropertyConditionEx=contains,
        CreateAndCondition=lambda a, b: lambda part: a(part) and b(part),
        ControlViewWalker=NS(GetParentElement=lambda part: part.parent))))
    monkeypatch.setattr(uia, "press", p.press)
    monkeypatch.setattr(tools, "launch", p.launch)
    for name in ("OPENS", "FINDS", "STARTS", "KEY"):
        monkeypatch.setattr(spotify, name, 0.25)  # a few looks
    monkeypatch.setattr(spotify, "STILL", 0)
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


@pytest.fixture
def starboy(player):
    """The page of the owner's first real try. Returns the button to press."""
    player.shows("Starboy", "Playlist • Sam", where=player.library)
    top = player.shows("Starboy", "Explicit Song • The Weeknd, Daft Punk", top=True)
    player.shows("Starboy - Live", "Explicit Song • The Weeknd")
    player.shows("Off Limits", "Song • Parmish Verma, Starboy X")
    player.shows("Starboy", "Album • The Weeknd")
    return top


@pytest.mark.parametrize("asked", ["starboy", "starboy by the weeknd", "starboy by daft punk"])
def test_the_top_result_is_pressed(player, starboy, asked):
    assert spotify.play_song(asked) == "Playing Starboy by The Weeknd."
    assert player.pressed == [starboy]


def test_nothing_else_on_that_page_is_starboy(player, starboy):
    player.results.inside.pop(0)  # without the top result: the playlist, the live one, the album and the player are left
    assert "pressed nothing" in spotify.play_song("starboy") and not player.pressed
    assert spotify.play_song("starboy live") == "Playing Starboy - Live by The Weeknd."


def test_presses_the_song_you_asked_for(player):
    player.shows("Halo", "Song • LOTTE", top=True)
    halo = player.shows("Halo", "Song • Beyoncé")
    assert spotify.play_song("halo by beyonce") == "Playing Halo by Beyoncé."
    assert player.pressed == [halo] and player.asked == ["spotify:search:halo%20by%20beyonce"]


@pytest.mark.parametrize("says", ["Song • LOTTE", "Song", "Album • Beyoncé", "Playlist • Beyoncé", "Artist", ""])
def test_no_sure_match_plays_the_top_result_and_names_it(player, says):
    top = player.shows("Halo", says, title="Adele - Hello", top=True)
    player.shows("Halo", "Album • Beyoncé")
    assert spotify.play_song("halo by beyonce") == "Playing Hello by Adele."
    assert player.pressed == [top]


@pytest.mark.parametrize("named", ["Results for {}", "Search for something like it | Spotify", "Search"])
def test_a_page_with_another_name_than_before_is_new_too(player, named):
    player.shows("Hello", "Song • Adele", top=True)
    player.named = named
    assert spotify.play_song("halo") == "Playing Hello by Adele."


@pytest.mark.parametrize("before", ["Search for the last thing | Spotify", ""])
def test_the_last_searchs_top_result_is_never_played(player, before):
    player.shows("Hello", "Song • Adele", top=True)
    player.search.CurrentName, player.named = before, ""
    assert "pressed nothing" in spotify.play_song("halo") and not player.pressed


def test_when_the_open_page_cant_be_read_only_your_searchs_name_counts(player, monkeypatch):
    player.shows("Hello", "Song • Adele", top=True)
    monkeypatch.setattr(Part, "FindFirst", lambda *a: 1 / 0)
    player.named = "Results for {}"
    assert "pressed nothing" in spotify.play_song("halo") and not player.pressed
    player.named = "Search for {} | Spotify"
    assert spotify.play_song("halo") == "Playing Hello by Adele."


def test_the_same_search_again_is_still_yours(player):
    player.shows("Hello", "Song • Adele", top=True)
    for _ in range(2):
        assert spotify.play_song("halo") == "Playing Hello by Adele."
        player.title = IDLE


def test_a_slow_page_with_your_song_is_not_its_top_result(player, monkeypatch):
    player.shows("Hello", "Song • Adele", top=True)
    looks, results = [], spotify._results

    def slow(*a):
        looks.append(1)
        if len(looks) == 2:
            player.shows("Halo", "Song • Beyoncé")
        return results(*a)

    monkeypatch.setattr(spotify, "_results", slow)
    assert spotify.play_song("halo") == "Playing Halo by Beyoncé." and len(looks) == 2


def test_the_top_result_waits_only_until_the_page_is_still(player, monkeypatch):
    monkeypatch.setattr(spotify, "STILL", 0.3)
    monkeypatch.setattr(spotify, "FINDS", 5)
    player.shows("Hello", "Song • Adele", top=True)
    start = time.monotonic()
    assert spotify.play_song("helo") == "Playing Hello by Adele."  # a typo: never an exact match
    assert 0.3 <= time.monotonic() - start < 2


@pytest.mark.parametrize("says", ["Song • LOTTE", "Song", "Album • Beyoncé"])
def test_without_a_top_result_nothing_unsure_is_pressed(player, says):
    player.shows("Halo", says)
    said = spotify.play_song("halo by beyonce")
    assert not player.pressed and "pressed nothing" in said and "search is open" in said


def test_stand_by_me_is_not_stand(player):
    player.shows("Stand by Me", "Song • Ben E. King")
    assert "pressed nothing" in spotify.play_song("stand") and not player.pressed
    assert spotify.play_song("stand by me") == "Playing Stand by Me by Ben E. King."


def test_only_buttons_count(player):
    play = player.shows("Play", "Song • Sam", top=True)  # its link is called "Play" too, and comes first
    assert spotify.play_song("play by sam") == "Playing Play by Sam." and player.pressed == [play]


def test_says_what_really_plays(player):
    player.shows("Halo", "Song • Beyoncé", title="Adele - Hello")
    assert spotify.play_song("halo") == "Playing Hello by Adele."
    player.plays = False
    assert spotify.play_song("halo") == "I pressed play, but Spotify still shows Hello by Adele."
    player.title = IDLE
    assert "doesn't show that anything is playing" in spotify.play_song("halo")


@pytest.mark.parametrize("you", ["elsewhere", "spotify", "toby"])
def test_you_get_your_window_back_once_it_plays(player, monkeypatch, you):
    player.shows("Halo", "Song • Beyoncé")
    word, front = winapi.Window(5, "letter - Word", "WINWORD.EXE"), [{"elsewhere": 5, "spotify": HWND, "toby": 1}[you]]
    monkeypatch.setattr(winapi, "front", lambda: front[-1])
    monkeypatch.setattr(winapi, "focus", front.append)
    monkeypatch.setattr(winapi, "family", lambda hwnd: [hwnd])
    monkeypatch.setattr(winapi, "window", lambda hwnd: {5: word, HWND: winapi.Window(HWND, player.title, "Spotify.exe")}.get(hwnd))
    monkeypatch.setattr(tools, "launch", lambda kind, target: (player.launch(kind, target), front.append(HWND)))
    driving.new_step()
    assert spotify.play_song("halo") == "Playing Halo by Beyoncé."
    assert front[-1] == (5 if you == "elsewhere" else HWND)
    driving.new_step()


def test_a_song_that_plays_already_is_left_alone(player):
    player.title = "Beyoncé - Halo"
    assert spotify.play_song("halo by beyonce") == "Halo by Beyoncé is playing already."
    assert not player.asked and not player.pressed


def test_starts_spotify_first_or_says_it_did_not_open(player, monkeypatch):
    player.open = False
    player.shows("Halo", "Song • Beyoncé")
    assert spotify.play_song("halo") == "Playing Halo by Beyoncé."
    player.open, player.title = False, IDLE
    monkeypatch.setattr(tools, "launch", lambda kind, target: None)
    with pytest.raises(tools.ToolError, match="didn't open"):
        spotify.play_song("halo")


def test_you_hear_what_really_plays_without_the_ai(cfg, events, player):
    player.shows("Halo", "Song • Beyoncé")
    a = core.Assistant(cfg, events)
    a.brain.ask = lambda text: pytest.fail("no AI needed")
    for said in ("play halo by beyonce", "open spotify and play halo"):
        assert a.handle(said) == ("Playing Halo by Beyoncé.", True)
        player.title = IDLE
    assert "pressed nothing" in a.handle("play hello by adele on spotify")[0]


def test_without_the_app_it_is_the_website_and_only_a_search(assistant, pc, monkeypatch):
    monkeypatch.setattr(tools, "app_index", lambda refresh=False: [("Word", "word")])
    assert "opened its website" in assistant.handle("open spotify")[0]
    monkeypatch.setattr(tools, "launch", lambda kind, target: (_ for _ in ()).throw(OSError("no app for spotify:")))
    assert assistant.handle("play halo on spotify")[0] == "Here's halo in Spotify. Press play on the one you want."
    assert pc.browser == ["https://open.spotify.com", "https://open.spotify.com/search/halo"]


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
