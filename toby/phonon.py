"""An extra voice on this PC: Phonon 31M, by Gradium. A choice next to Kokoro, only downloaded when you pick it.

    model    Phonon 31M, English (Apache-2.0; its bigger and smaller sisters aren't free to use everywhere)
    voices   from Gradium's list (Apache-2.0)
    program  ptts (MIT or Apache-2.0), in Rust: it needs no PyTorch or spaCy, and says numbers and times by itself
"""

from __future__ import annotations

import functools
import re

from . import kokoro

NEEDS = {"ptts": "ptts==0.10.2"}
SIZE = "74 MB"  # the files and the program
_MODEL = "https://huggingface.co/gradium/phonon-31m-en/resolve/a924866d9e6e2ad91fc3c797d3ef28587f021026/"
_VOICES = "https://huggingface.co/gradium/phonon-voices/resolve/48cc4f312168a83651a71485b58640f09ad4bc36/voices/"
FILES = {  # name: (address, size, sha256)
    "phonon/config.json": (_MODEL + "config.json", 4634,
                           "b5d0f88353638370d94035b7d73d7d6577c0554d78f8d7ecfd40490aae39ae85"),
    "phonon/tokenizer.json": (_MODEL + "tokenizer.json", 277967,
                              "691a00068fa7b989f2f3e5ae5daa2d1a5bb319f2d5360deafcfb19a8bb6e7936"),
    "phonon/model.q8.gguf": (_MODEL + "model.q8.gguf", 64512352,
                             "a7d9aad2cd6dc66473f24a08bc6d2939030ef4d751ef82349361fbef3272dbae"),
    "phonon/zoey.safetensors": (_VOICES + "NbpkqMVS3CJeq2j8.safetensors", 256136,
                                "97c7f8c253413574406ab80dd23f49c3ebb2517163b00a9bf86b9c4cf43e7e23"),
    "phonon/easton.safetensors": (_VOICES + "LMDIYE0Oa377Qh6Z.safetensors", 256136,
                                  "45c582673cb20edb04ddcca2b5a8865ddfb0a82599efadb269021e87d20fbdd4"),
}
VOICES = {"zoey": "Zoey", "easton": "Easton"}


def kind(voice: str) -> str:
    return "male" if voice == "easton" else "female"


def ready() -> bool:
    return not kokoro.missing(NEEDS) and kokoro.downloaded(FILES)


def get(progress=lambda percent: None) -> None:
    """You picked it: get the program and the files. Raises OSError if that didn't work."""
    if kokoro.missing(NEEDS):
        kokoro.install(NEEDS)
    kokoro.download(progress, FILES)


@functools.lru_cache(1)
def _model():
    import ptts

    ptts.set_num_threads(4)
    model = ptts.TTS(str(kokoro.folder() / "phonon"), lang="en", quant="q8")
    for voice in VOICES:
        model.add_voice(voice, str(kokoro.folder() / "phonon" / f"{voice}.safetensors"))
    return model


class Phonon(kokoro.Natural):
    """The same engine as Kokoro, with another model making the sound."""

    label = "Phonon"

    def __init__(self, name: str):
        self.speaker = kokoro.Speaker()
        self.playing, self.cut = self.speaker.playing, self.speaker.cut
        self.model, self.voices = _model(), [name]
        self.warm_up()

    def make(self, text: str, rate: int):
        if not re.search(r"[A-Za-z0-9]", text):  # it would make up a sound
            return None
        # -0.1 is about 8% faster, one step of the speed setting; above 0.4 it hardly gets slower
        self.model.set_conditions({"duration_delta": max(-0.4, min(0.4, 0.1 * (1 - rate)))})
        audio = self.model.synth(text.strip(), voice=self.voices[0])
        return kokoro.with_pause(audio, text, rate)
