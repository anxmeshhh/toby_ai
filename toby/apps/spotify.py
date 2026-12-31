"""Play one song in Spotify's app: search it, press that song's own Play button, and look what really plays.

    "play Halo by Beyonce"  →  its search page  →  the row "Halo", "Song • Beyoncé"  →  the title "Beyoncé - Halo"

No mouse, no keys and no sign-in: the button is asked to press itself, and the window's title is the proof. When no
result is clearly the song you asked for, Toby plays Spotify's top result and names what plays.
"""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from typing import Iterator, NamedTuple
from urllib.parse import quote

from .. import driving, tools, uia, verify, winapi
from . import _until

log = logging.getLogger("toby.apps")

# seconds for: the app's window, the results, a page that is done loading, the music, a media key
OPENS, FINDS, STILL, STARTS, KEY = 20, 8, 0.6, 5, 2
# shortcut: Spotify in English; in another language nothing is found, and Toby leaves the search open
_PLAY = re.compile(r"Play(?: (.+))?", re.I)  # the top result's button is only called "Play"
_RESULTS = "Search results"
_SEARCH = re.compile(r"Search for (.+) \| Spotify", re.I | re.S)  # what the results are for
_A_SONG = re.compile(r"[^•]*\bsong\s*•\s*(.+)", re.I)  # "Explicit Song • The Weeknd, Daft Punk", not "Album • The Weeknd"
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


def now() -> Song | None:
    win = window()
    return playing(win) if win else None


def whats_playing() -> str:
    if not window():
        return "Spotify isn't open, and I can't see what other players play."
    song = now()
    return f"That's {song.name} by {song.artist}, in Spotify." if song else \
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


class Result(NamedTuple):
    song: Song | None  # None for an album, a playlist or an artist
    page: str  # "Search for Starboy | Spotify"


def _result(button: uia.Control) -> Result | None:
    """What this button plays, as its row in the search results says. None for a button that isn't in the results:
    your library's, or the player's own Play."""
    names, auto = uia._automation()
    part, walker = button.element, auto.ControlViewWalker
    for _ in range(10):  # the list is four steps up
        row, part = part, walker.GetParentElement(part)
        if not part:
            return None
        if part.CurrentControlType == names.UIA_DataGridControlTypeId:
            break
    else:
        return None
    if part.CurrentName != _RESULTS:
        return None
    cells = row.FindAll(names.TreeScope_Subtree, auto.CreatePropertyCondition(
        names.UIA_ControlTypePropertyId, names.UIA_DataItemControlTypeId))
    says = (_A_SONG.fullmatch(cells.GetElement(i).CurrentName or "") for i in range(cells.Length))
    return Result(next((Song(row.CurrentName or "", m[1]) for m in says if m), None),
                  walker.GetParentElement(part).CurrentName or "")


def _page(win: winapi.Window) -> str | None:
    """The name of the results page that's open now. None: no results are open. "": can't tell."""
    try:
        names, auto = uia._automation()
        results = auto.ElementFromHandle(win.hwnd).FindFirst(names.TreeScope_Subtree, auto.CreateAndCondition(
            auto.CreatePropertyCondition(names.UIA_ControlTypePropertyId, names.UIA_DataGridControlTypeId),
            auto.CreatePropertyCondition(names.UIA_NamePropertyId, _RESULTS)))
        return (auto.ControlViewWalker.GetParentElement(results).CurrentName or "") if results else None
    except Exception:
        log.info("couldn't see which search is open", exc_info=True)
        return ""


def _results(win: winapi.Window, asked: str) -> Iterator[tuple[uia.Control, Result]]:
    """The top result, and those with the name you asked for, in Spotify's order: the most prominent first."""
    for button in uia.controls([win.hwnd], "Play"):
        label = _PLAY.fullmatch(button.name)
        if button.kind != "Button" or not label or label[1] and fits(asked, Song(label[1], "")) is False:
            continue
        try:
            result = _result(button)
        except Exception:  # COMError: the page just changed; the next look sees the new one
            log.info("couldn't read the row of %r", button.name, exc_info=True)
            continue
        if result:
            yield button, result


def _finder(win: winapi.Window, asked: str, last: str | None):
    """Look again and again for the Play button to press: at once when it's the song you asked for. The top result's only
    after the page stayed the same for a moment, as your song may still come in."""
    before, since = None, 0.0

    def look() -> uia.Control | None:
        nonlocal before, since
        found = list(_results(win, asked))
        for button, r in found:
            if r.song and fits(asked, r.song):
                return button
        top, now = _top(found, asked, last), [(button.name, r) for button, r in found]
        if not top or now != before:
            before, since = now, time.monotonic()
            return None
        return top if time.monotonic() - since >= STILL else None

    return look


def _top(found: list[tuple[uia.Control, Result]], asked: str, last: str | None) -> uia.Control | None:
    """The top result's button, never the last search's: the page is named after what you asked, or no longer `last`."""
    def yours(page: str) -> bool:
        m = _SEARCH.fullmatch(page)
        return bool(m) and _plain(m[1]) == _plain(asked) or last != "" and page != last

    return next((button for button, r in found if button.name.lower() == "play" and yours(r.page)), None)


# ---- the skill -----------------------------------------------------------------------------------

@tools.tool("Play one song in Spotify, at once: the closest it has. Says what is really playing; pass that on.",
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
    last = _page(win) if win else None
    driving.from_here()
    try:
        tools.launch("uri", "spotify:search:" + quote(song, safe=""))
    except OSError:
        raise tools.ToolError("Spotify's app isn't installed") from None
    win = win or _until(window, OPENS)
    if not win:
        raise tools.ToolError("Spotify didn't open")
    button = _until(_finder(win, song, last), FINDS)
    if not button:
        return (f"I can't find {song} in Spotify's results, so I pressed nothing. "
                "The search is open: press play on the one you want.")
    before = playing(win)
    driving.check("didn't press play", hold=False)
    if not uia.press(button):
        return "Spotify didn't let me press play. The search is open: press play on the one you want."
    driving.go_back(win)
    return _what_plays(win, before)


def _what_plays(win: winapi.Window, before: Song | None) -> str:
    """After the press: only what the title says."""
    now = _until(lambda: (n := playing(win)) and n != before and n, STARTS)
    if now:
        verify.later(lambda: True)  # the title just said so
        return f"Playing {now.name} by {now.artist}."
    now = playing(win)
    return "I pressed play, but Spotify " + (
        f"still shows {now.name} by {now.artist}." if now else "doesn't show that anything is playing.")
