"""Hands-free: Toby hears "Hey Jarvis" and starts listening. Off unless you turn it on.

The mic is then open all the time, but the sound stays on this PC: a small model (LiveKit
WakeWord, Apache-2.0, 7 MB) checks it 80 ms at a time and only the last moment is kept in memory.

There is no ready-made "Hey Toby". Trained one? Put hey_toby.onnx into ~/.toby/voice: any
hey_….onnx there replaces the built-in phrase, and its name is what you say.
"""

from __future__ import annotations

import collections
import logging
import queue
import re
import threading
from types import SimpleNamespace

from . import kokoro, private
from .ears import RATE, EarsError

log = logging.getLogger("toby.wake")

FILES = {"hey_jarvis.onnx": (
    "https://github.com/livekit/livekit-wakeword/releases/download/v2.2.0/hey_jarvis.onnx", 7406177,
    "8b554c50809888ac14f67fa21acc3bd85e58f5678ee4f2be5d0041f9a2e62843")}
STEP = 1280  # samples the model takes at a time: 80 ms
SURE = 0.6  # calibration: "Hey Jarvis" scored 0.88 and up here, "Hey Travis" 0.29
KEEP = 20  # steps kept for whoever listens next (1.6 s), so words said in the same breath aren't lost


def _file():
    own = [p for p in sorted(kokoro.folder().glob("hey_*.onnx")) if p.name not in FILES]
    return own[0] if own else kokoro.folder() / next(iter(FILES))


def ready() -> bool:
    return _file().is_file()


def phrase() -> str:
    """What to say: "Hey Jarvis"."""
    return _file().stem.replace("_", " ").title()


def without_phrase(text: str) -> str:
    """"Hey Jarvis, open Spotify" is "open Spotify"."""
    greeting, name = phrase().split(" ", 1)
    return re.sub(rf"^\W*({greeting}\W+)?{re.escape(name)}\b\W*", "", text, flags=re.I)


class Model:
    """The model remembers what it heard: every step takes the last step's state and gives a new one."""

    def __init__(self):
        import numpy as np
        import onnxruntime

        self.np = np
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 1
        self.run = onnxruntime.InferenceSession(str(_file()), options, providers=["CPUExecutionProvider"])
        self.names = [o.name.removesuffix("_out") for o in self.run.get_outputs()[1:]]
        self.state = {i.name: np.zeros(i.shape, "i8" if "int64" in i.type else "f4")
                      for i in self.run.get_inputs() if i.name != "chunk"}
        for _ in range(25):  # it expects to start from two seconds of silence
            self.hear(bytes(2 * STEP))
        self.fresh = self.state

    def hear(self, pcm: bytes) -> float:
        """0..1: was that the phrase? `pcm` is one step of 16-bit sound."""
        chunk = self.np.frombuffer(pcm, "<i2").astype("f4")[None] / 32768
        score, *state = self.run.run(None, {"chunk": chunk, **self.state})
        self.state = dict(zip(self.names, state))
        return float(score.ravel()[0])

    def forget(self) -> None:
        self.state = self.fresh


class Listener:
    """Keeps the mic open and calls heard() on its own thread.
    While deaf() is True (Toby is talking or already listening) it doesn't look for the phrase."""

    def __init__(self, heard, deaf=lambda: False):
        import sounddevice

        if private.on():
            raise EarsError(private.NO_MIC)
        self.heard, self.deaf, self.phrase = heard, deaf, phrase()
        self.borrower = None  # gets the sound too: the recorder, after the phrase
        self.recent: collections.deque[bytes] = collections.deque(maxlen=KEEP)
        self.lock = threading.Lock()  # guards the two above
        self.model = Model()
        self.steps: queue.Queue[bytes | None] = queue.Queue()
        try:
            self.mic = sounddevice.RawInputStream(samplerate=RATE, channels=1, dtype="int16", blocksize=STEP,
                                                  callback=self._on_audio)
            self.mic.start()
        except Exception as exc:  # no device, or Windows privacy settings
            raise EarsError("I can't use a microphone to listen for you.") from exc
        threading.Thread(target=self._listen, daemon=True, name="toby-wake").start()

    def _on_audio(self, data, frames, time_info, status) -> None:
        self.steps.put(bytes(data))

    def _listen(self) -> None:
        while (step := self.steps.get()) is not None:
            with self.lock:
                self.recent.append(step)
                if self.borrower:
                    self.borrower(step, STEP, None, None)
            if self.deaf():
                self.model.forget()
            elif self.model.hear(step) > SURE:
                self.model.forget()
                self.heard()

    def lend(self, borrower):
        """The mic for a recorder (see ears.py), starting with the last moment. Used like a sounddevice stream."""
        with self.lock:
            for step in self.recent:
                borrower(step, STEP, None, None)
            self.borrower = borrower
        return SimpleNamespace(start=lambda: None, close=lambda: None,
                               stop=lambda: setattr(self, "borrower", None))

    def close(self) -> None:
        self.borrower = None
        self.steps.put(None)
        try:
            self.mic.stop()
            self.mic.close()
        except Exception:
            log.debug("closing the mic failed", exc_info=True)
