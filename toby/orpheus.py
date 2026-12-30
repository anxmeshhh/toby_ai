"""The expressive voice: Orpheus, on Groq. It speaks the moments that matter (a greeting, a chat, the end of a big
job), because it's sent to Groq and the free tier allows only about 100 requests a day. The voice on this PC says
everything else, and takes over when Groq says no.

Nothing private goes to it: overlay.py only calls something a moment if it's sure, see NOT_PRIVATE.

Toby no longer offers it (U7): it speaks only with "voice_engine": "groq" in config.json, and after the owner of the Groq
account accepted its terms once, on the page TERMS.
"""

from __future__ import annotations

import io
import logging
import re
import textwrap
import time
import wave
from concurrent import futures

from . import config, kept, kokoro, private
from .voice import Sapi

log = logging.getLogger("toby.orpheus")

MODEL = "canopylabs/orpheus-v1-english"
TERMS = "https://console.groq.com/playground?model=canopylabs%2Forpheus-v1-english"
VOICES = {"hannah": "Hannah", "autumn": "Autumn", "diana": "Diana", "daniel": "Daniel", "austin": "Austin",
          "troy": "Troy"}
LONGEST = 200  # letters per request
MOST = 3  # requests for one reply; the backup says a longer one
A_DAY, ENOUGH = 100, 95  # requests Groq allows, and where Toby stops. It has a limit on tokens too, which only Groq counts
A_MOMENT = 120  # seconds: a longer rest is the day's limit, a shorter one the minute's
REST = 600  # seconds before trying Groq again after a no that doesn't say how long
OFFLINE_REST = 60
PATIENCE = 5  # seconds to wait for a whole reply: longer would be a silence
# A little emotion, written the way Groq's page says: one or two words in brackets, before the sentence
FEELINGS = [
    (re.compile(r"\b(?:ha(?:ha)+|hehe|(?:just|only) (?:kidding|joking))\b", re.I), "[chuckling]"),
    (re.compile(r"\b(?:sorry to hear|that's (?:tough|rough|a shame)|(?:long|rough|tough) (?:day|week))\b", re.I), "[soft sigh]"),
    (re.compile(r"^(?:good (?:morning|afternoon|evening)|that's done|well done|nice work|congrat\w*|(?:great|good) news)\b", re.I),
     "[cheerful]"),
]
CALM = 600  # seconds without another one: rare is what makes it real
# why the backup is talking (Orpheus.why), in words for you
WHY = {
    "terms": "Accept the terms in the Groq organisation your key is from",
    "limit": "Orpheus has reached Groq's free limit for today",
    "busy": "Orpheus needs a minute's rest",
    "offline": "Orpheus needs the internet",
    "key": "Groq doesn't accept your key",
    "old": "Orpheus needs a newer groq package. In the toby_ai folder, run: pip install -e .",
    "problem": "Orpheus isn't working right now",
}


# A big job that used only these can be told by Orpheus. With any other skill, like mail, messages, notes or what's in
# your windows and files, the answer may read out something private, so it stays on this PC.
NOT_PRIVATE = {"open_app", "close_app", "window_control", "window_setup", "open_web", "vscode_open", "open_claude", "play_song", "media_keys",
               "system_status", "pc_setting", "focus", "plan", "web_answer", "convert_file", "tidy_folder"}


def kind(voice: str) -> str:
    return "male" if voice in ("daniel", "austin", "troy") else "female"


def too_old() -> bool:
    """The groq package on this PC can't speak yet: that came with 0.20."""
    from groq.resources import audio

    return not hasattr(audio, "Speech")


def felt(pieces: list[str]) -> list[str]:
    """The same, with a direction before the first sentence that asks for one."""
    for n, piece in enumerate(pieces):
        for words, direction in FEELINGS:
            if words.search(piece.replace("’", "'")):
                return [*pieces[:n], f"{direction} {piece}", *pieces[n + 1:]]
    return pieces


def joined(pieces: list[str]) -> list[str]:
    """Sentences put together, as many as fit in one request: a day has only about 100."""
    out: list[str] = []
    for part in (part for piece in pieces for part in textwrap.wrap(piece, LONGEST)):
        if out and len(out[-1]) + 1 + len(part) <= LONGEST:
            out[-1] += " " + part
        else:
            out.append(part)
    return out


def used_today() -> tuple[int, int]:
    """(requests made, requests Groq allows). Only Toby's own on this PC: Groq counts the whole account."""
    return config.usage_today().get("speech_requests", 0), A_DAY


def reason(exc: Exception) -> tuple[str, float]:
    """Why Groq said no, and how many seconds to leave it alone."""
    import groq

    if too_old():
        return "old", float("inf")
    if "terms" in str(exc).lower():
        return "terms", REST
    if isinstance(exc, groq.RateLimitError):  # a minute's limit is over in seconds, a day's isn't
        try:
            rest = max(1.0, float(exc.response.headers["retry-after"]))
        except (KeyError, ValueError):
            rest = REST
        return "limit" if rest > A_MOMENT else "busy", rest
    if isinstance(exc, (groq.APIConnectionError, TimeoutError)):  # Groq's own timeouts are the first kind
        return "offline", OFFLINE_REST
    return "key" if isinstance(exc, groq.AuthenticationError) else "problem", REST


class Orpheus:
    """An engine (see voice.py) with another engine behind it."""

    label = "Orpheus"

    def __init__(self, name: str, cfg: dict):
        import groq

        self.voices = [name]
        self.client = groq.Groq(api_key=config.api_key(cfg), timeout=PATIENCE, max_retries=0)
        self.speaker = kokoro.Speaker()
        self.rest_until = 0.0
        self.calm_until = 0.0
        self.why = ""  # why the backup is talking: see WHY
        self.backup = None
        if kokoro.available() and kokoro.downloaded():
            try:
                self.backup = kokoro.Natural(cfg["natural_voice"])
            except Exception:
                log.exception("the natural voice can't be the backup")
        self.backup = self.backup or Sapi(cfg["voice_name"])

    def make(self, text: str):
        import numpy as np

        with private.out("a sentence to say, to Groq's voice"):
            sound = self.client.audio.speech.create(model=MODEL, voice=self.voices[0], input=text, response_format="wav")
        with wave.open(io.BytesIO(sound.read())) as w:
            return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype("f4") / 32768, w.getframerate()

    def reply(self, pieces: list[str], volume: int, going) -> bool:
        """A whole reply in this voice. It starts once all of it is there, so the voice never changes halfway.
        False: Groq said no or took too long, and nothing was said."""
        if private.quiet():
            return False
        pieces = [re.sub(r"[\[\]]", "", piece) for piece in pieces]  # brackets in the text aren't directions
        moved = felt(pieces) if time.monotonic() >= self.calm_until else pieces
        parts, voice = joined(moved), f"orpheus {self.voices[0]}"
        sounds = {part: known for part in parts if (known := kept.get(voice, part))}
        missing = [part for part in dict.fromkeys(parts) if part not in sounds]
        if missing and (len(parts) > MOST or time.monotonic() < self.rest_until):
            return False
        if missing and used_today()[0] + len(missing) > ENOUGH:
            self.why = "limit"
            return False
        try:
            made = self._make_all(missing, going)
        except private.Private:
            return False
        except Exception as exc:  # limit reached, terms not accepted, offline: always say it some other way
            self.why, rest = reason(exc)
            log.warning("the expressive voice said no (%s), resting %.0f s: %s", self.why, rest, str(exc)[:200])
            self.rest_until = time.monotonic() + rest
            return False
        if len(made) < len(missing):
            return True  # you stopped Toby
        if made:
            self.why = ""
            config.add_speech(len(made))
        for part, sound in zip(missing, made):
            sounds[part] = sound
            kept.keep(voice, part, *sound)
        if moved is not pieces:
            self.calm_until = time.monotonic() + CALM
        for part in parts:
            self.speaker.play(*sounds[part], volume, going)
        return True

    def _make_all(self, parts: list[str], going) -> list[tuple]:
        """The sounds of all parts, asked for at the same time. [] when you stopped Toby."""
        if not going():
            return []
        end = time.monotonic() + PATIENCE
        pool = futures.ThreadPoolExecutor(MOST)
        try:
            asked = [pool.submit(self.make, part) for part in parts]
            while waiting := [f for f in asked if not f.done()]:
                if not going():
                    return []
                if time.monotonic() > end:
                    raise TimeoutError("no sound in time")
                futures.wait(waiting, 0.05)
                for f in asked:
                    if f.done():
                        f.result()  # one that failed ends the wait
            return [f.result() for f in asked]
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

    def say(self, text: str, rate: int, volume: int, going) -> None:
        """One sentence, in the voice behind this one."""
        self.speaker.wait(going)
        if going():
            self.backup.say(text, rate, volume, going)

    def playing(self) -> bool:
        return self.speaker.playing() or self.backup.playing()

    def cut(self) -> None:
        self.speaker.cut()
        self.backup.cut()
