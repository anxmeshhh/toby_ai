"""The short lines Toby says often, kept as sound on this PC: said at once the next time, and for free.

    ~/.toby/voice/kept/<a hash of the voice and the line>.wav

Only lines from LINES are kept. Never what the AI writes, your name or anything about you.
"""

from __future__ import annotations

import hashlib
import logging
import re
import wave
from pathlib import Path

from . import config, private

log = logging.getLogger("toby.kept")

LINES = frozenset({
    "on it", "done", "okay", "got it", "sure", "all done", "one moment", "anytime", "cancelled", "locked",
    "okay, i won't", "okay, not today", "okay, focus is over", "got it, i'll remember that", "i'll keep quiet until your break",
    "nothing else is running", "there's nothing to repeat yet", "i need your go-ahead for that", "going to sleep",
    "see you soon", "turning it down", "turning it up", "muted", "pressed play/pause", "skipping", "going back", "sorry",
    "what can i do for you?", "toby is online", "hi there", "this is how i sound",
    # what Orpheus says as a whole: "Play sample", a greeting without your name, the end-of-day chat
    "hi there. this is how i sound", "good morning. toby is online", "good afternoon. toby is online",
    "good evening. toby is online", "good night. toby is online", "how did it go today? and what's first tomorrow?"})


def _path(voice: str, text: str) -> Path | None:
    """Where this line is kept, or None for a line that never is."""
    line = " ".join(re.sub(r"^\s*(\[\w+\]\s*)+", "", text).replace("’", "'").lower().split())  # "[cheerful] Done."
    if line.rstrip(".!") not in LINES:
        return None
    name = hashlib.sha256(f"{voice}\n{' '.join(text.split())}".encode()).hexdigest()[:32]
    return config.HOME / "voice" / "kept" / f"{name}.wav"


def get(voice: str, text: str):
    """(samples, rate) of this line in this voice, or None. `voice`: everything that changes the sound."""
    import numpy as np

    path = _path(voice, text)
    if not path or not path.is_file():
        return None
    try:
        with wave.open(str(path)) as w:
            return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype("f4") / 32768, w.getframerate()
    except (OSError, EOFError, wave.Error):
        log.warning("couldn't read a kept line", exc_info=True)
        return None


def keep(voice: str, text: str, samples, rate: int) -> None:
    """Keep this line for the next time, if it's one of LINES; anything else is ignored."""
    path = _path(voice, text)
    if not path or private.quiet():
        return
    part = path.with_suffix(".part")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(part), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((samples.clip(-1, 1) * 32767).astype("<i2").tobytes())
        part.replace(path)
    except OSError:  # a full disk: the line was said anyway
        log.warning("couldn't keep a line", exc_info=True)
