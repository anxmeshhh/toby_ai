"""Speech to text on this PC, for those who don't want their voice to go to Groq.

Moonshine tiny (MIT, 35 MB, English), run with the onnxruntime Toby already has. Groq Whisper stays
the default: it knows more names and languages. This one is instant, offline and has no daily limit.
"""

from __future__ import annotations

import functools
import io
import json
import logging
import re
import wave

from . import kokoro
from .ears import RATE

log = logging.getLogger("toby.moonshine")

_FROM = "https://huggingface.co/onnx-community/moonshine-tiny-ONNX/resolve/a6da1241cd305dcd64eab1edbd615f2bb9aabb95/"
FILES = {
    # not the int8 encoder: it got 12% of the words wrong here, this one 2%
    "moonshine-encoder.onnx": (_FROM + "onnx/encoder_model_q4.onnx", 10732274,
                               "5f4c63779321f20e880148d677a7aeccaa8ac572ec5c8de1e53337915b26f26a"),
    "moonshine-decoder.onnx": (_FROM + "onnx/decoder_model_merged_int8.onnx", 20189512,
                               "bd126e9e95c62b2236116f676f80877ddde488599631014149f92196cd8ae3a7"),
    "moonshine-words.json": (_FROM + "tokenizer.json", 3761754,
                             "7b913404bdd039af4756783218af4440bc07fb7d6d8258d677e34f95b3ec416f"),
}
START, END = 1, 2
PER_SECOND = 6.5  # more word pieces than anyone says in a second: it would be repeating itself


def ready() -> bool:
    return kokoro.downloaded(FILES)


def fetch() -> bool:
    """(Worker thread.) Get the model. False if that didn't work."""
    try:
        kokoro.download(files=FILES)
        return True
    except OSError as exc:
        log.warning("couldn't get the offline speech model: %s", exc)
        return False


@functools.lru_cache(1)
def _model():
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 4
    encoder, decoder = (onnxruntime.InferenceSession(str(kokoro.folder() / f"moonshine-{part}.onnx"), options,
                                                     providers=["CPUExecutionProvider"])
                        for part in ("encoder", "decoder"))
    pieces = json.loads((kokoro.folder() / "moonshine-words.json").read_text("utf-8"))["model"]["vocab"]
    return encoder, decoder, {number: piece for piece, number in pieces.items()}


def _join(pieces: list[str]) -> str:
    """"▁Caf", "<0xC3>", "<0xA9>" is "Café": rare letters come as single bytes."""
    out = b"".join(bytes([int(p[3:5], 16)]) if re.fullmatch("<0x[0-9A-F]{2}>", p) else p.encode() for p in pieces)
    return out.decode("utf-8", "ignore").replace("▁", " ").strip()


def transcribe(wav: bytes) -> str:
    import numpy as np

    encoder, decoder, words = _model()
    with wave.open(io.BytesIO(wav)) as w:
        sound = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype("f4") / 32768
    heard = encoder.run(None, {"input_values": sound[None]})[0]
    # what the decoder remembers; empty at first
    past = {i.name: np.zeros((1, i.shape[1], 0, i.shape[3]), "f4")
            for i in decoder.get_inputs() if i.name.startswith("past_key_values")}
    names = [o.name.replace("present", "past_key_values") for o in decoder.get_outputs()[1:]]
    said, first = [START], True
    for _ in range(int(len(sound) / RATE * PER_SECOND) + 4):
        scores, *now = decoder.run(None, {"input_ids": np.array([[said[-1]]], "i8"), "encoder_hidden_states": heard,
                                          "use_cache_branch": np.array([not first]), **past})
        # its memory of the sound is only given the first time
        past.update((n, v) for n, v in zip(names, now) if first or ".decoder." in n)
        first = False
        piece = int(scores[0, -1].argmax())
        if piece == END:
            break
        said.append(piece)
    return _join([words.get(piece, "") for piece in said[1:]])
