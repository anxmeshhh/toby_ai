"""Have you finished speaking, or are you only thinking? (click-to-talk)

A pause alone doesn't tell: people stop mid-sentence. Smart Turn (BSD-2, 9 MB, offline)
listens to how the last 8 seconds sounded. It is a Whisper encoder, so it wants Whisper's
kind of input: a mel spectrogram, made here with numpy.
"""

from __future__ import annotations

import functools
import logging

from . import kokoro
from .ears import RATE, loudness

log = logging.getLogger("toby.turn")

FILES = {"turn.onnx": (
    "https://huggingface.co/pipecat-ai/smart-turn-v3/resolve/f766f81d3cfdf7737ac64aad813d91bbfd56bf93/"
    "smart-turn-v3.2-cpu.onnx", 8679182, "2bb026316b14a660486a75b1733cd3fbab8c2fd0314dc9af7be49f8cca967e4f")}
PAUSE = 0.7  # seconds of quiet before it's worth asking
NO_MODEL = 1.5  # seconds of quiet that end it when there is no model to ask
GIVE_UP = 3.0  # seconds of quiet that end it, whatever the model thinks
SURE = 0.8  # it is a little eager: at 0.5 it often took a cut-off sentence for a finished one
_STEP = RATE // 20 * 2  # bytes in 50 ms


def ready() -> bool:
    return kokoro.downloaded(FILES)


def fetch() -> None:
    """(Worker thread.) Get the model for next time."""
    try:
        kokoro.download(files=FILES)
    except OSError as exc:  # no internet, full disk: you click to send, as before
        log.warning("couldn't get the end-of-sentence model: %s", exc)


def quiet(pcm: bytes) -> float | None:
    """Seconds of quiet at the end, or None if nobody has said anything yet."""
    levels = [loudness(pcm[i:i + _STEP]) for i in range(0, len(pcm) - _STEP + 1, _STEP)]
    limit = max(0.25, max(levels, default=0) * 0.6)  # calibration: louder than the room, softer than your voice
    spoken = [i for i, level in enumerate(levels) if level > limit]
    if len(spoken) < 3:  # a click or a knock
        return None
    return (len(levels) - 1 - spoken[-1]) * 0.05


def finished(pcm: bytes) -> bool:
    """`pcm` is everything recorded so far: 16 kHz, mono, 16-bit."""
    still = quiet(pcm)
    if still is None or still < PAUSE:
        return False
    if not ready():
        return still >= NO_MODEL
    return still >= GIVE_UP or chance(pcm) > SURE


def chance(pcm: bytes) -> float:
    """0..1: how much it sounds like the end of what you wanted to say."""
    return float(_model().run(None, {"input_features": features(pcm)[None]})[0].ravel()[0])


@functools.lru_cache(1)
def _model():
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 1
    return onnxruntime.InferenceSession(str(kokoro.folder() / "turn.onnx"), options,
                                        providers=["CPUExecutionProvider"])


@functools.lru_cache(1)
def _mel():
    """80 overlapping bands from 0 to 8000 Hz, evenly spaced to the ear (Slaney's scale)."""
    import numpy as np

    marks = np.linspace(0, 15 + 27 * np.log(8) / np.log(6.4), 82)
    hz = np.where(marks < 15, marks * 200 / 3, 1000 * np.exp((marks - 15) * np.log(6.4) / 27))
    bins = np.linspace(0, RATE / 2, 201)[:, None]
    up, down = (bins - hz[:-2]) / np.diff(hz)[:-1], (hz[2:] - bins) / np.diff(hz)[1:]
    return np.maximum(0, np.minimum(up, down)) * 2 / (hz[2:] - hz[:-2])


def features(pcm: bytes):
    """The last 8 seconds the way Whisper sees sound: 80 bands by 800 steps of 10 ms."""
    import numpy as np

    x = np.frombuffer(pcm, "<i2").astype("f4")[-8 * RATE:] / 32768
    x = np.pad(x, (8 * RATE - len(x), 0))
    x = np.pad((x - x.mean()) / np.sqrt(x.var() + 1e-7), 200, mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(x, 400)[::160][:800] * np.hanning(401)[:-1]
    power = np.abs(np.fft.rfft(frames)) ** 2
    log = np.log10(np.maximum(power @ _mel(), 1e-10))
    return ((np.maximum(log, log.max() - 8) + 4) / 4).T.astype("f4")
