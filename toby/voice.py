"""Toby's voice: what to say, when to stop. The sound itself comes from an engine:
the built-in Windows speech (SAPI, below) or the natural voice (kokoro.py). Both work offline.

Speech runs on its own background thread so Toby can keep typing while it talks.
SAPI is a COM object, and COM objects must be used from the thread that made them,
so the worker thread creates the engine and the rest of Toby only puts text on a queue.
"""

from __future__ import annotations

import collections
import logging
import queue
import re
import threading
import time

log = logging.getLogger("toby")

SVSF_ASYNC = 1
SVSF_PURGE = 2
QUIET_START, QUIET_END = "22:00", "07:00"
SVSF_IS_NOT_XML = 16  # read "<" and ">" literally instead of as SAPI markup
SAFT_22K_16BIT_MONO = 22
LONGEST_AFAR = 2000  # characters of an answer that are said on your phone, about two minutes; all of it is on its screen


def speakable(text: str) -> str:
    """Strip things that sound bad read aloud (links, markdown symbols)."""
    text = re.sub(r"https?://\S+", "link", text)
    text = re.sub(r"[`*_#>|~]", "", text)
    return re.sub(r"\s+", " ", text).strip()


# "e.g. this", "Dr. Rao" and "J. Smith" go on; so does anything where a small letter follows
SENTENCE_END = re.compile(r"(?<!\b\w[.])(?<!\b(?:Mr|Dr|Ms|vs|No|St)[.])(?<!\b(?:Mrs|etc)[.])"
                          r"(?<=[.!?…।])[\"'”’)\]]*\s+(?![a-z])")


def sentences(text: str) -> list[str]:
    """An answer in pieces to say one after the other, so the first can start before the rest is ready.
    A piece keeps the "\\n" after it, so an engine can pause longer there."""
    out: list[str] = []
    for line in text.splitlines():
        start = 0
        line = speakable(line)
        for m in [*SENTENCE_END.finditer(line), None]:
            piece = line[start:m.end() if m else None].strip()
            start = m.end() if m else start
            if re.search(r"\w", piece):
                out.append(piece + "\n" * (m is None))
    return [*out[:-1], out[-1].rstrip()] if out else []


def gentle(text: str) -> str:
    """How a problem is said aloud; on screen it stays as it is."""
    return text if text.lower().startswith("sorry") else f"Sorry. {text}"


def late(cfg: dict) -> bool:
    """True during quiet hours: from the time you chose until QUIET_END."""
    at, now = cfg.get("quiet_hours"), time.strftime("%H:%M")
    if not at:
        return False
    return at <= now < QUIET_END if at < QUIET_END else now >= at or now < QUIET_END


class Sapi:
    """The Windows engine. Every engine has the same few parts: `label`, `voices`, `say()`
    (returns when it's ready for the next sentence, or as soon as going() is False),
    `playing()` (still busy after say() returned?), `cut()` (silence now, from any thread) and `sound()`: one sentence as
    (16-bit numbers for one channel, how many a second) instead of aloud, or None.
    One with a voice for special moments (orpheus.py) also has `reply()` for a whole reply in it, where False means
    that nothing was said, and `backup`, the engine that says the rest."""

    def __init__(self, name: str):
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        self.sp = comtypes.client.CreateObject("SAPI.SpVoice")
        self.voices = []
        tokens = self.sp.GetVoices()
        for i in range(tokens.Count):
            desc = tokens.Item(i).GetDescription()
            self.voices.append(desc)
            if name and name.lower() in desc.lower():
                self.sp.Voice = tokens.Item(i)
        self.label = self.sp.Voice.GetDescription().split(" - ")[0]

    def say(self, text: str, rate: int, volume: int, going) -> None:
        self.sp.Rate = max(-10, min(10, rate))
        self.sp.Volume = volume
        self.sp.Speak(text, SVSF_ASYNC | SVSF_IS_NOT_XML)
        while not self.sp.WaitUntilDone(80):
            if not going():
                self.sp.Speak("", SVSF_ASYNC | SVSF_PURGE)
                break

    def sound(self, text: str, rate: int, going) -> tuple[bytes, int] | None:
        import comtypes.client

        memory, silent = (comtypes.client.CreateObject(name) for name in ("SAPI.SpMemoryStream", "SAPI.SpVoice"))
        memory.Format.Type = SAFT_22K_16BIT_MONO
        silent.AudioOutputStream, silent.Voice, silent.Rate = memory, self.sp.Voice, max(-10, min(10, rate))
        silent.Speak(text, SVSF_IS_NOT_XML)
        return bytes(memory.GetData()), 22_050

    def playing(self) -> bool:
        return False

    def cut(self) -> None:
        pass  # say() notices by itself


AFAR = object()  # in the queue: one sentence for your phone


class Voice:
    def __init__(self, enabled: bool = True, voice_name: str = "", rate: int = 1, engine=Sapi):
        self.enabled = enabled
        self.ok = False
        self.label = ""
        self.now = ""  # the voice that spoke last
        self.broken = ""  # a voice that failed, so another one stepped in
        self.error = ""
        self._name = voice_name
        self._rate = rate
        self._make_engine, self._engine, self._spare = engine, None, None
        self._queue: queue.Queue[tuple[int, list[str], int, int, bool] | None] = queue.Queue()
        self._turn = 0  # stop() moves this on; anything from an earlier turn is dropped
        self._left = 0  # replies of this turn that aren't done yet
        self._afar: collections.deque = collections.deque()  # sentences for your phone: (text, is it the last one, going, give)
        self._lock = threading.Lock()  # guards the three above
        self._ready = threading.Event()
        threading.Thread(target=self._worker, daemon=True, name="toby-voice").start()
        self._ready.wait(8 if engine is Sapi else 90)  # a model takes a moment to load from a slow disk

    # -- public ---------------------------------------------------------------------

    def say(self, text: str, slower: int = 0, volume: int = 100, moment: bool = False) -> None:
        """`slower` is in steps of the speed setting; `volume` is 0 to 100. `moment`: worth the online voice, and
        fine to send to it."""
        if self.enabled and self.ok and (pieces := sentences(text)):
            with self._lock:
                self._left += 1
                self._queue.put((self._turn, pieces, slower, volume, moment))

    def make(self, text: str, going, give) -> None:
        """For your phone: nothing is heard here. give(sound, rate, last), on the speech thread, for each sentence while going().
        What he says here gets its turn after each of them."""
        pieces = sentences(text[:LONGEST_AFAR]) if self.enabled and self.ok else []
        if len(text) > LONGEST_AFAR and len(pieces) > 1:  # the last one is cut in the middle
            pieces.pop()
        with self._lock:
            if pieces and not self._afar:
                self._queue.put(AFAR)
            self._afar.extend((piece, i == len(pieces), going, give) for i, piece in enumerate(pieces, 1))
        if not pieces:
            give(b"", 0, True)

    def stop(self) -> None:
        """Cut off whatever is being said now, and drop anything queued."""
        with self._lock:
            self._turn += 1  # the worker skips what is still in the queue
            self._left = 0
        if self._engine:
            self._engine.cut()

    @property
    def why(self) -> str:
        """Why the online voice isn't speaking (orpheus.WHY); "" if it can, or if there is none."""
        return getattr(self._engine, "why", "")

    def talking(self) -> bool:
        return self._left > 0 or bool(self._engine and self._engine.playing())

    def wait(self, timeout: float = 6.0) -> None:
        """Block until Toby finishes speaking (used before shutting down)."""
        end = time.time() + timeout
        while time.time() < end and self.talking():
            time.sleep(0.05)

    def close(self) -> None:
        """Stop talking and end the speech thread (used when voice settings change)."""
        self.stop()
        self._queue.put(None)

    def voices(self) -> list[str]:
        return list(self._engine.voices) if self._engine else []

    # -- worker thread --------------------------------------------------------------

    def _worker(self) -> None:
        try:
            self._engine = self._make_engine(self._name)
            self.label = self.now = self._engine.label
            self.ok = True
        except Exception as exc:  # no SAPI, broken files, etc. Toby still works as text.
            self.error = str(exc) or exc.__class__.__name__
            return
        finally:
            self._ready.set()

        while (item := self._queue.get()) is not None:
            if item is AFAR:
                self._make_one()
                continue
            turn, pieces, slower, volume, moment = item
            try:
                self._say(pieces, int(self._rate) - slower, volume, moment, lambda turn=turn: turn == self._turn)
            except Exception:
                log.exception("no voice could say it")
            with self._lock:
                if turn == self._turn:
                    self._left -= 1
        for _, last, going, give in self._afar:  # this voice goes; another one says the next answer
            if last and going():
                give(b"", 0, True)

    def _make_one(self) -> None:
        with self._lock:
            text, last, going, give = self._afar.popleft()
            if self._afar:
                self._queue.put(AFAR)
        if not going():
            return
        engine, made = getattr(self._engine, "backup", self._engine), None
        try:
            made = engine.sound(text, int(self._rate), going)
        except Exception:
            log.exception("the voice %s made no sound for the phone", engine.label)
        if made or last:
            give(*(made or (b"", 0)), last)

    def _say(self, pieces: list[str], rate: int, volume: int, moment: bool, going) -> None:
        """One reply in one voice. When that voice fails on a sentence, the Windows voice says it, and the rest too."""
        engine = self._engine
        if going() and moment and hasattr(engine, "reply"):
            try:
                if engine.reply(pieces, volume, going):
                    self.now = engine.label
                    return
            except Exception:
                log.exception("the voice %s failed", engine.label)
        for sentence in pieces:
            if going() and engine is not self._spare:
                self.now = getattr(engine, "backup", engine).label
                try:
                    engine.say(sentence, rate, volume, going)
                    continue
                except Exception:
                    log.exception("the voice %s failed", self.now)
                    self.broken, self._spare = self.now, self._spare or Sapi("")
                    engine = self._spare
            if going():
                self.now = engine.label
                engine.say(sentence, rate, volume, going)
