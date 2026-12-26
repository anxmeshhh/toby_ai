"""Play one song in Spotify's app: search it, press that song's own Play button, and look what really plays.

    "play Halo by Beyonce"  →  its search page  →  the button "Play Halo by Beyoncé"  →  the title "Beyoncé - Halo"

No mouse, no keys and no sign-in: the button is asked to press itself, and the window's title is the proof. A song
that isn't clearly the one you asked for is never pressed.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from typing import NamedTuple
from urllib.parse import quote

from .. import tools, uia, verify, winapi
from . import _until

log = logging.getLogger("toby.apps")

OPENS, FINDS, STARTS, KEY = 20, 8, 5, 2  # seconds for: the app's window, the song in the results, the music, a media key
# shortcut: Spotify in English; in another language nothing is found, and Toby leaves the search open
_PLAY = re.compile(r"Play (.+)", re.I)
_LIBRARY = re.compile(r"(?:your |main )*library", re.I)
_A_SONG = re.compile(r"\b\d{1,2}:\d\d\b|^song\b", re.I)  # how long it is, or what the "Top result" calls it
_NOT_A_SONG = re.compile(r"(?:playlist|album|podcast|episode|artist)\b", re.I)
_BY = re.compile(r"\s+by\s+", re.I)
# the same recording under a longer name. Not "- Live" or "(Remix)": those are other songs
_EXTRA = re.compile(r"\s*[(\[](?:feat|ft|featuring|with|from)\b[^)\]]*[)\]]|\s+(?:feat|ft|featuring)\b\.?.*$"
                    r"|\s*[(\[][^)\]]*\bremaster(?:ed)?\b[^)\]]*[)\]]|\s+-\s+(?:[^-]*\bremaster(?:ed)?\b.*|from\b.*)$", re.I)


class Song(NamedTuple):
    name: str
    artist: str


def _plain(text: str) -> str:
    """"Déjà Vu (feat. X)" and "deja vu" are the same. Only Latin accents go: Hindi needs its vowel signs."""
    text = "".join(c for c in unicodedata.normalize("NFKD", _EXTRA.sub("", text)) if not "\u0300" <= c <= "\u036f")
    text = re.sub(r"['’`]", "", text.casefold()).replace("&", " and ")
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split())


def _ways(text: str) -> list[Song]:
    """"Stand by Me by Ben E. King" can be split in two places, or be a name as a whole."""
    return [Song(text, ""), *(Song(text[:m.start()], text[m.end():]) for m in _BY.finditer(text))]


def _by(asked: str, artist: str) -> bool:
    """The artist you named is among these: every word of it, without "the" and "and"."""
    words = set(_plain(asked).split()) - {"the", "and"} or set(_plain(asked).split())
    return words <= set(_plain(artist).split())


def fits(asked: str, song: Song) -> bool | None:
    """Is this the song you asked for? None: the name is right, but it doesn't say by whom, and you did."""
    same = [a for a in _ways(asked) if _plain(a.name) and _plain(a.name) == _plain(song.name)]
    if any(not a.artist or song.artist and _by(a.artist, song.artist) for a in same):
        return True
    return None if same and not song.artist else False


# ---- its window ----------------------------------------------------------------------------------

def window() -> winapi.Window | None:
    return next((w for w in winapi.windows() if w.exe.lower() == "spotify.exe"), None)


def playing(win: winapi.Window) -> Song | None:
    """From the title: "Artist - Song" while it plays, "Spotify Premium" when it doesn't."""
    artist, dash, name = winapi.title(win.hwnd).partition(" - ")
    return Song(name.strip(), artist.strip()) if dash else None


def whats_playing() -> str:
    win = window()
    if not win:
        return "Spotify isn't open, and I can't see what other players play."
    now = playing(win)
    return f"That's {now.name} by {now.artist}, in Spotify." if now else \
        "Spotify isn't playing anything, and I can't see what other players play."


def after_key(action: str, press) -> str:
    """Press next, previous or play/pause, and say what Spotify's title shows then. "" when Spotify isn't open."""
    win = window()
    before = win and playing(win)
    press()
    if not win:
        return ""

    def moved() -> bool:  # between two songs the title is empty for a moment
        now = playing(win)
        return now != before and (now is not None or action == "play_pause")

    _until(moved, KEY)
    now, key = playing(win), "play/pause" if action == "play_pause" else action
    if now and now != before:
        return f"Playing {now.name} by {now.artist} in Spotify."
    if now:
        return f"I pressed {key}, but Spotify still shows {now.name} by {now.artist}."
    if before and action == "play_pause":
        return f"Paused {before.name} by {before.artist} in Spotify."
    return f"I pressed {key}. Spotify isn't playing anything, and I can't see what other players play."


def _row(button: uia.Control) -> list[str]:
    """The words around the button: the biggest part of the page with no other Play button. [] in your library, where
    a playlist can have a song's name."""
    names, auto = uia._automation()
    everything, walker, row, growing = auto.CreateTrueCondition(), auto.ControlViewWalker, [], True
    part = button.element
    for _ in range(60):  # a web page is deep, and the library is far up
        part = walker.GetParentElement(part)
        if not part:
            break
        if _LIBRARY.fullmatch((part.CurrentName or "").strip()):
            return []
        if not growing:
            continue
        found = part.FindAll(names.TreeScope_Subtree, everything)
        inside = [found.GetElement(i) for i in range(min(found.Length, 200))]
        if sum(e.CurrentControlType == names.UIA_ButtonControlTypeId and bool(_PLAY.match(e.CurrentName or ""))
               for e in inside) != 1:
            growing = False
        else:
            row = [e.CurrentName.strip() for e in inside
                   if e.CurrentControlType != names.UIA_ButtonControlTypeId and (e.CurrentName or "").strip()]
    return row


def _button(win: winapi.Window, asked: str) -> uia.Control | None:
    """The Play button of the song you asked for: one that says by whom, else one whose row does."""
    fitting = []
    for button in uia.controls([win.hwnd], "Play "):
        label = _PLAY.match(button.name)
        if button.kind != "Button" or not label:
            continue
        song = _ways(label[1])[-1]  # "Stand by Me by Ben E. King" is by the last one
        if song.artist and fits(asked, song):
            fitting.append((0, button, song))
        if fits(asked, Song(label[1], "")) is not False:
            fitting.append((1, button, Song(label[1], "")))
    for _, button, song in sorted(fitting, key=lambda f: f[0])[:10]:
        try:
            row = _row(button)
        except Exception:  # COMError: the page just changed; the next look sees the new one
            log.info("couldn't read the row of %r", button.name, exc_info=True)
            continue
        # the row has the song's own name, so "Stand by Me" is not "Stand" by Me, and it is a song's row
        if (any(_plain(words) == _plain(song.name) for words in row) and any(_A_SONG.search(words) for words in row)
                and not any(_NOT_A_SONG.match(words) for words in row)
                and fits(asked, Song(song.name, song.artist or " ".join(row)))):
            return button
    return None


# ---- the skill -----------------------------------------------------------------------------------

@tools.tool("Play one song in Spotify: finds exactly that song and presses its Play button. Says what is really playing.",
            {"song": {"type": "string", "description": "As the user said it: 'Halo by Beyonce', or only 'Halo'"}},
            ["song"], describe=lambda a: f"looking for {a.get('song', 'a song')} in Spotify", risk="read")
def play_song(song: str) -> str:
    song = " ".join(song.split()).strip(" .,\"“”")
    if not _plain(song):
        raise tools.ToolError("which song?")
    win = window()
    now = win and playing(win)
    if now and fits(song, now):
        return f"{now.name} by {now.artist} is playing already."
    try:
        tools.launch("uri", "spotify:search:" + quote(song, safe=""))
    except OSError:
        raise tools.ToolError("Spotify's app isn't installed") from None
    win = win or _until(window, OPENS)
    if not win:
        raise tools.ToolError("Spotify didn't open")
    button = _until(lambda: _button(win, song), FINDS)
    if not button:
        return (f"I can't find exactly {song} in Spotify's results, so I pressed nothing. "
                "The search is open: press play on the one you want.")
    before = playing(win)
    if not uia.press(button):
        return f"I found {song}, but Spotify didn't let me press play. The search is open: press play on it."
    return _what_plays(win, song, before)


def _what_plays(win: winapi.Window, asked: str, before: Song | None) -> str:
    """After the press: only what the title says. It may name just one of the song's artists."""
    def right(song: Song | None) -> bool:
        return bool(song) and song != before and any(_plain(a.name) == _plain(song.name) for a in _ways(asked))

    now = _until(lambda: (n := playing(win)) and right(n) and n, STARTS) or playing(win)
    if not now:
        return f"I pressed play on {asked}, but Spotify doesn't show that anything is playing."
    if right(now):
        verify.later(lambda: True)  # the title just said so
        return f"Playing {now.name} by {now.artist}."
    if now == before:
        return f"I pressed play on {asked}, but Spotify still shows {now.name} by {now.artist}."
    return f"I pressed play on {asked}, but Spotify is playing {now.name} by {now.artist}."
