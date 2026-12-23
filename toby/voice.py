"""Toby's voice: the built-in Windows speech engine (SAPI), offline.

Speech runs on its own background thread so Toby can keep typing while it talks.
SAPI is a COM object, and COM objects must be used from the thread that made them,
so the worker thread creates the voice and the rest of Toby only puts text on a queue.
"""

from __future__ import annotations

import queue
import re
import threading
import time

SVSF_ASYNC = 1
SVSF_PURGE = 2
QUIET_START, QUIET_END = "22:00", "07:00"
SVSF_IS_NOT_XML = 16  # read "<" and ">" literally instead of as SAPI markup


def speakable(text: str) -> str:
    """Strip things that sound bad read aloud (links, markdown symbols)."""
    text = re.sub(r"https?://\S+", "link", text)
    text = re.sub(r"[`*_#>|~]", "", text)
    return re.sub(r"\s+", " ", text).strip()


# "e.g. this", "Dr. Rao" and "J. Smith" go on; so does anything where a small letter follows
SENTENCE_END = re.compile(r"(?<!\b\w[.])(?<!\b(?:Mr|Dr|Ms|vs|No|St)[.])(?<!\b(?:Mrs|etc)[.])"
                          r"(?<=[.!?…।])[\"'”’)\]]*\s+(?![a-z])")


def sentences(text: str) -> list[str]:
    """An answer in pieces to say one after the other, so the first can start before the rest is ready."""
    out: list[str] = []
    for line in text.splitlines():
        start = 0
        line = speakable(line)
        for m in [*SENTENCE_END.finditer(line), None]:
            piece = line[start:m.end() if m else None].strip()
            start = m.end() if m else start
            if re.search(r"\w", piece):
                out.append(piece)
    return out


def gentle(text: str) -> str:
    """How a problem is said aloud; on screen it stays as it is."""
    return text if text.lower().startswith("sorry") else f"Sorry. {text}"


def late(cfg: dict) -> bool:
    """True during quiet hours: from the time you chose until QUIET_END."""
    at, now = cfg.get("quiet_hours"), time.strftime("%H:%M")
    if not at:
        return False
    return at <= now < QUIET_END if at < QUIET_END else now >= at or now < QUIET_END


class Voice:
    def __init__(self, enabled: bool = True, voice_name: str = "", rate: int = 1):
        self.enabled = enabled
        self.ok = False
        self.label = ""
        self.error = ""
        self._name = voice_name
        self._rate = rate
        self._queue: queue.Queue[tuple[int, str, int, int] | None] = queue.Queue()
        self._turn = 0  # stop() moves this on; anything from an earlier turn is dropped
        self._busy = threading.Event()
        self._ready = threading.Event()
        threading.Thread(target=self._worker, daemon=True, name="toby-voice").start()
        self._ready.wait(8)

    # -- public ---------------------------------------------------------------------

    def say(self, text: str, slower: int = 0, volume: int = 100) -> None:
        """`slower` is in steps of the speed setting; `volume` is 0 to 100."""
        if self.enabled and self.ok:
            turn = self._turn
            for sentence in sentences(text):
                self._queue.put((turn, sentence, slower, volume))

    def stop(self) -> None:
        """Cut off whatever is being said now, and drop anything queued."""
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self._turn += 1

    def talking(self) -> bool:
        return self._busy.is_set() or not self._queue.empty()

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
        return list(self._all_voices)

    # -- worker thread --------------------------------------------------------------

    def _worker(self) -> None:
        self._all_voices: list[str] = []
        try:
            import comtypes
            import comtypes.client

            comtypes.CoInitialize()
            sp = comtypes.client.CreateObject("SAPI.SpVoice")
            tokens = sp.GetVoices()
            for i in range(tokens.Count):
                desc = tokens.Item(i).GetDescription()
                self._all_voices.append(desc)
                if self._name and self._name.lower() in desc.lower():
                    sp.Voice = tokens.Item(i)
            self.label = sp.Voice.GetDescription().split(" - ")[0]
            self.ok = True
        except Exception as exc:  # no SAPI, broken COM, etc. Toby still works as text.
            self.error = str(exc) or exc.__class__.__name__
            self._ready.set()
            return
        self._ready.set()

        while True:
            item = self._queue.get()
            if item is None:
                break
            turn, text, slower, volume = item
            if turn != self._turn:
                continue
            self._busy.set()
            try:
                sp.Rate = max(-10, min(10, int(self._rate) - slower))
                sp.Volume = volume
                sp.Speak(text, SVSF_ASYNC | SVSF_IS_NOT_XML)
                while not sp.WaitUntilDone(80):
                    if turn != self._turn:
                        sp.Speak("", SVSF_ASYNC | SVSF_PURGE)
                        break
            except Exception:
                pass
            finally:
                self._busy.clear()
