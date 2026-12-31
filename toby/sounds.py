"""Small, quiet sounds, for when you look away. Made here from a few soft tones: no files, no downloads.

    heard   the microphone closed, and he got what you said
    ask     he needs your OK
    done    a job that took a minute or more is ready        only when he doesn't say it aloud himself
    wrong   ... or it didn't work                            the same
    ring    a timer or a reminder                            the same

Off with "Sounds" in /settings. Never while he is muted, or the microphone is open, or in private mode, in a call, in a game or
film on the full screen, while you share the screen, or after "don't disturb me". Softer in the quiet hours.
"""

from __future__ import annotations

import functools
import io
import logging
import math
import struct
import threading
import wave

from . import moments, private, shield
from .voice import late

log = logging.getLogger("toby")
RATE = 22_050
LOUD = 0.09  # of the loudest a sound can be
NOTE = 0.13  # seconds from one note to the next; each rings for twice as long
NOTES = {"heard": (587,), "ask": (659, 880), "done": (784, 988), "wrong": (440, 330), "ring": (784, 988, 1175)}  # Hz


def allowed(cfg: dict) -> bool:
    return bool(cfg.get("sounds", True)) and not (private.on() or shield.silent(cfg) or moments.silent(cfg))


@functools.lru_cache
def made(name: str, loud: float) -> bytes:
    """The sound as a .wav: each note starts softly and fades, so nothing clicks."""
    notes, ring = NOTES[name], 2 * NOTE
    samples = []
    for i in range(int(RATE * (NOTE * (len(notes) - 1) + ring))):
        t, value = i / RATE, 0.0
        for n, hz in enumerate(notes):
            since = t - n * NOTE
            if 0 <= since < ring:
                value += math.sin(2 * math.pi * hz * since) * min(1, since / 0.01) * (1 - since / ring) ** 2
        samples.append(int(value * loud * 32767))
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return out.getvalue()


def _out(wav: bytes) -> None:
    import winsound

    try:
        winsound.PlaySound(wav, winsound.SND_MEMORY | winsound.SND_NODEFAULT)  # returns when it's over
    except RuntimeError as exc:  # no speakers
        log.info("no sound: %s", exc)


def play(name: str, cfg: dict) -> bool:
    """Returns at once. False: it stays quiet now."""
    if not allowed(cfg):
        return False
    threading.Thread(target=lambda: _out(made(name, LOUD / 2 if late(cfg) else LOUD)), daemon=True, name="toby-sound").start()
    return True
