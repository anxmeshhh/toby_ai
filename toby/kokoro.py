"""Toby's natural voice: the Kokoro model, on this PC and offline.

    model   Kokoro-82M (Apache-2.0), about 209 MB, downloaded once into ~/.toby/voice
    words   misaki (Apache-2.0) turns text into sounds; a tiny model spells out names it doesn't know
    sound   sounddevice, while the next sentence is already being made

kokoro-onnx isn't used on purpose: it needs phonemizer, which is GPL.
Everything here is optional: without the packages or the files, Toby keeps the Windows voice.
"""

from __future__ import annotations

import contextlib
import functools
import hashlib
import importlib.util
import json
import math
import re
import shutil
import struct
import subprocess
import sys
import threading
import time
import unicodedata
from urllib.request import urlopen

import psutil

from . import config, kept, private

RATE = 24000
PAUSE = 0.4  # seconds of quiet after a sentence, at normal speed
PAUSES = {",": 0.15, ";": 0.2, ":": 0.25, "\n": 0.75}  # after a piece that ends in one of these
SPARE = 500_000_000  # leave at least this much room on the disk
_KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
_WORDS = ("https://huggingface.co/KittenML/kitten-tts-2-mini/resolve/8e89ae2a718ee4bb893c67d67657e520e6112faf/"
          "g2p/g2p_bart_en_us/model.safetensors")
FILES = {  # name: (address, size, sha256)
    # not the int8 one: on a laptop it made speech no faster than it's spoken, this one 3 times faster
    "kokoro-fp16.onnx": (_KOKORO + "kokoro-v1.0.fp16.onnx", 177464787,
                         "c1610a859f3bdea01107e73e50100685af38fff88f5cd8e5c56df109ec880204"),
    "voices.npz": (_KOKORO + "voices-v1.0.bin", 28214398,
                   "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
    "words.safetensors": (_WORDS, 3011692, "dc4a02e62d4fcb4bb4097ecf00db89b8e1a12a549a52ab6adfbba220b80a55c5"),
}
_OLD = "kokoro.onnx"  # the int8 model of earlier versions
NEEDS = {  # module: what pip installs for it (the same as in pyproject.toml)
    "onnxruntime": "fastembed>=0.4",
    "misaki": "misaki>=0.9.4",
    "num2words": "num2words>=0.5.14",
    "spacy": "spacy>=3.8,<3.9",
    "en_core_web_sm": "en_core_web_sm @ https://github.com/explosion/spacy-models/releases/download/"
                      "en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl",
}
# the best-sounding ones; the second letter says female or male
VOICES = {"af_heart": "Heart", "af_bella": "Bella", "bf_emma": "Emma (British)",
          "am_michael": "Michael", "am_fenrir": "Fenrir", "am_puck": "Puck", "bm_george": "George (British)"}
_fetching = threading.Lock()

# Kokoro's numbers for sounds (its config.json)
SOUNDS = {
    ";": 1, ":": 2, ",": 3, ".": 4, "!": 5, "?": 6, "—": 9, "…": 10, '"': 11, "(": 12, ")": 13, "“": 14, "”":
    15, " ": 16, "\u0303": 17, "ʣ": 18, "ʥ": 19, "ʦ": 20, "ʨ": 21, "ᵝ": 22, "ꭧ": 23, "A": 24, "I": 25, "O": 31,
    "Q": 33, "S": 35, "T": 36, "W": 39, "Y": 41, "ᵊ": 42, "a": 43, "b": 44, "c": 45, "d": 46, "e": 47, "f": 48,
    "h": 50, "i": 51, "j": 52, "k": 53, "l": 54, "m": 55, "n": 56, "o": 57, "p": 58, "q": 59, "r": 60, "s": 61,
    "t": 62, "u": 63, "v": 64, "w": 65, "x": 66, "y": 67, "z": 68, "ɑ": 69, "ɐ": 70, "ɒ": 71, "æ": 72, "β": 75,
    "ɔ": 76, "ɕ": 77, "ç": 78, "ɖ": 80, "ð": 81, "ʤ": 82, "ə": 83, "ɚ": 85, "ɛ": 86, "ɜ": 87, "ɟ": 90, "ɡ": 92,
    "ɥ": 99, "ɨ": 101, "ɪ": 102, "ʝ": 103, "ɯ": 110, "ɰ": 111, "ŋ": 112, "ɳ": 113, "ɲ": 114, "ɴ": 115, "ø": 116,
    "ɸ": 118, "θ": 119, "œ": 120, "ɹ": 123, "ɾ": 125, "ɻ": 126, "ʁ": 128, "ɽ": 129, "ʂ": 130, "ʃ": 131, "ʈ":
    132, "ʧ": 133, "ʊ": 135, "ʋ": 136, "ʌ": 138, "ɣ": 139, "ɤ": 140, "χ": 142, "ʎ": 143, "ʒ": 147, "ʔ": 148,
    "ˈ": 156, "ˌ": 157, "ː": 158, "ʰ": 162, "ʲ": 164, "↓": 169, "→": 171, "↗": 172, "↘": 173, "ᵻ": 177,
}


# ---- the files -----------------------------------------------------------------------


def folder():
    return config.HOME / "voice"


def missing(needs: dict | None = None) -> list[str]:
    return [m for m in needs or NEEDS if not importlib.util.find_spec(m)]


def available() -> bool:
    """Are the Python packages there? (misaki would try to pip install a missing language model by itself.)"""
    return not missing()


def _stop_pip() -> None:
    for child in psutil.Process().children(recursive=True):
        with contextlib.suppress(psutil.Error):
            if "pip" in child.cmdline():
                child.kill()


def install(needs: dict | None = None) -> None:
    """Get the missing packages, after the user said yes. Raises OSError if that didn't work.
    Only those, not `pip install -e .`: that would replace toby.exe while it's running."""
    try:
        with private.out("a download of Python packages", _stop_pip):
            done = subprocess.run([sys.executable, "-m", "pip", "install", *((needs or NEEDS)[m] for m in missing(needs))],
                                  capture_output=True, text=True, errors="replace", timeout=900,
                                  creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise OSError("pip took too long") from None
    importlib.invalidate_caches()  # so this running Toby sees them
    if done.returncode or missing(needs):
        raise OSError(f"pip couldn't install {', '.join(missing(needs))}: {done.stderr.strip()[-500:]}")


def _model_file():
    """The model, or until that's here the one of an earlier version: slower, but the same voice."""
    new, old = folder() / "kokoro-fp16.onnx", folder() / _OLD
    return new if new.is_file() or not old.is_file() else old


def downloaded(files: dict | None = None) -> bool:
    """Is there enough to work with? For the voice itself, an earlier version's model will do (see complete())."""
    needed = files or {**FILES, "kokoro-fp16.onnx": ()}
    return all((_model_file() if name == "kokoro-fp16.onnx" else folder() / name).is_file() for name in needed)


def throw_away() -> None:
    """Delete the voice's files, so they are downloaded again. Raises OSError when one is in use."""
    for name in FILES:
        (folder() / name).unlink(missing_ok=True)


def complete() -> bool:
    return all((folder() / name).is_file() for name in FILES)


def download(progress=lambda percent: None, files: dict | None = None) -> None:
    """Get what's missing, once. Raises OSError if it can't. `files`: another model's (see turn.py, phonon.py)."""
    with _fetching:
        missing = {n: f for n, f in (files or FILES).items() if not (folder() / n).is_file()}
        total, done, told = sum(size for _, size, _ in missing.values()), 0, -1
        folder().mkdir(parents=True, exist_ok=True)
        if missing and shutil.disk_usage(folder()).free < total + SPARE:
            raise OSError("not enough free disk space for the voice files")
        for name, (url, _, sha) in missing.items():
            part, seen = folder() / (name + ".part"), hashlib.sha256()
            part.parent.mkdir(exist_ok=True)
            try:
                with private.out("a download"), urlopen(url, timeout=30) as resp, part.open("wb") as out:
                    while block := resp.read(1 << 18):
                        out.write(block)
                        seen.update(block)
                        done += len(block)
                        percent = min(99, done * 100 // total)
                        if percent != told:
                            told = percent
                            progress(percent)
                if seen.hexdigest() != sha:
                    raise OSError(f"{name} didn't arrive in one piece")
                part.replace(folder() / name)
            finally:
                part.unlink(missing_ok=True)


# ---- text to sounds --------------------------------------------------------------------


def _clock(m: re.Match) -> str:
    hour, minute = m[1], m[2]
    return hour if minute == "00" else f"{hour} oh {minute[1]}" if minute[0] == "0" else f"{hour} {minute}"


def _rupees(m: re.Match) -> str:
    whole, _, paise = m[1].partition(".")
    if m[2] or len(paise) != 2:
        return f"{m[1]}{m[2] or ''} rupees"
    return f"{whole} rupees" + (f" and {paise} paise" if paise != "00" else "")


def readable(text: str) -> str:
    """Times, file names and signs the way people say them: "5 30", "notes dot md", "500 rupees".
    misaki skips a number next to a sign it doesn't know, and reads a lone "-" as "dee"."""
    text = re.sub(r"^\s*[-–—•]\s+", "", text)  # the mark in front of a list item
    text = re.sub(r"(?<=\d)\s?–\s?(?=\d)|(?<=:\d\d)\s?-\s?(?=\d)", " to ", text)
    text = re.sub(r"\s[-–]\s", " — ", text)
    text = re.sub(r"\b(\d{1,2}):([0-5]\d)\b", _clock, text)
    text = re.sub(r"₹\s?([\d,.]*\d)( (?:thousand|lakh|crore|million|billion)\b)?", _rupees, text)
    text = re.sub(r"\s?°\s?(C\b|F\b)?", lambda m: " degrees" + (" Fahrenheit" if m[1] == "F" else ""), text)
    text = re.sub(r"(?<![\d.,])1 (rupee|degree)s", r"1 \1", text)
    text = text.replace("km/h", "kilometers an hour")
    return re.sub(r"(?<=\w{2})\.(?=[A-Za-z]\w)", " dot ", text)


def parts(sentence: str) -> list[str]:
    """A long sentence split at its first good comma, so the start is ready sooner."""
    comma = re.search(r"(?<=.{24}[,;:]) ", sentence) if len(sentence) > 80 else None
    return [sentence[:comma.start()], sentence[comma.end():]] if comma else [sentence]


class Speller:
    """How an unknown word probably sounds: a one-layer BART, run with numpy."""

    LETTERS = "____AIOWYbdfhijklmnpstuvwz'-.BCDEFGHJKLMNPQRSTUVXZacegoqrxy"
    SOUNDS = "____AIOWYbdfhijklmnpstuvwzæðŋɑɔəɛɜɡɪɹɾʃʊʌʒʔʤʧˈˌθᵊᵻ"  # the first four are start, end and such
    LONGEST = 60

    def __init__(self, data: bytes):
        import numpy as np

        self.np, self.known = np, {}
        size = struct.unpack("<Q", data[:8])[0]
        head = json.loads(data[8:8 + size])
        self.w = {name.removeprefix("model."): np.frombuffer(
                      data, "<f4", math.prod(at["shape"]), 8 + size + at["data_offsets"][0]).reshape(at["shape"])
                  for name, at in head.items() if name != "__metadata__"}
        self.gelu = np.vectorize(lambda x: x * 0.5 * (1 + math.erf(x / math.sqrt(2))))

    def __call__(self, word: str) -> str:
        if word not in self.known:
            plain = unicodedata.normalize("NFKD", word)
            letters = [self.LETTERS.index(c, 4) for c in plain if c in self.LETTERS[4:]][:self.LONGEST]
            self.known[word] = self._spell(letters) if letters else ""
        return self.known[word]

    def _spell(self, letters: list[int]) -> str:
        read = self._layer("encoder", [1, *letters, 2])
        out = [1]
        while len(out) < self.LONGEST:
            last = self._layer("decoder", out, read)[-1]
            sound = int((self.w["shared.weight"] @ last + self.w["final_logits_bias"][0]).argmax())
            if sound == 2:
                break
            out.append(sound)
        return "".join(self.SOUNDS[s] for s in out if s > 3).replace("ɾ", "T").replace("ʔ", "t")

    def _layer(self, side: str, ids: list[int], read=None):
        k = side + ".layers.0."
        x = self.w["shared.weight"][ids] + self.w[side + ".embed_positions.weight"][2:2 + len(ids)]
        x = self._norm(side + ".layernorm_embedding", x)
        x = self._norm(k + "self_attn_layer_norm", x + self._attend(k + "self_attn", x, x, read is not None))
        if read is not None:
            x = self._norm(k + "encoder_attn_layer_norm", x + self._attend(k + "encoder_attn", x, read))
        return self._norm(k + "final_layer_norm", x + self._line(k + "fc2", self.gelu(self._line(k + "fc1", x))))

    def _line(self, k, x):
        return x @ self.w[k + ".weight"].T + self.w[k + ".bias"]

    def _norm(self, k, x):
        x = (x - x.mean(-1, keepdims=True)) / self.np.sqrt(x.var(-1, keepdims=True) + 1e-5)
        return x * self.w[k + ".weight"] + self.w[k + ".bias"]

    def _attend(self, k, x, y, only_before=False):
        np = self.np
        a = self._line(k + ".q_proj", x) @ self._line(k + ".k_proj", y).T / math.sqrt(x.shape[-1])
        if only_before:
            a = a + np.triu(np.full(a.shape, -1e9), 1)
        a = np.exp(a - a.max(-1, keepdims=True))
        return self._line(k + ".out_proj", a / a.sum(-1, keepdims=True) @ self._line(k + ".v_proj", y))


@functools.lru_cache(1)
def _model(path: str):
    """Kept in memory, so trying another voice doesn't load it all again."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 4  # as fast as it needs to be, without taking over the PC
    return onnxruntime.InferenceSession(path, options, providers=["CPUExecutionProvider"])


@functools.lru_cache(1)
def _misaki():
    """spaCy, which misaki needs, also loads these when they are on the PC: gigabytes from the disk, for nothing."""
    unneeded = [m for m in ("torch", "cupy") if m not in sys.modules]
    sys.modules.update(dict.fromkeys(unneeded))  # None: "not installed"
    try:
        from misaki import en
    finally:
        for m in unneeded:
            del sys.modules[m]
    return en


@functools.lru_cache(2)
def _words(british: bool):
    en = _misaki()
    spell = Speller((folder() / "words.safetensors").read_bytes())
    return en.G2P(trf=False, british=british, unk="", fallback=lambda token: (spell(token.text) or None, 2))


def mix(voice: str) -> tuple[str, str, int]:
    """The setting "af_heart+bf_emma@30" is Heart with 30% Emma: (first, second, percent). Plain: (voice, "", 0)."""
    m = re.fullmatch(r"(\w+)\+(\w+)@(\d\d?)", voice)
    return (m[1], m[2], int(m[3])) if m else (voice, "", 0)


def mixed(first: str, second: str, percent: int) -> str:
    return f"{first}+{second}@{percent}" if second and second != first else first


def kind(voice: str) -> str:
    return "male" if voice[1:2] == "m" else "female"


def chosen(cfg: dict) -> bool:
    """Is this the voice Toby uses (or is about to get)?"""
    return cfg.get("voice_engine") == "natural" and available()


def label(cfg: dict) -> str:
    """The chosen voice's name, for showing; "" is the Windows default."""
    if cfg.get("voice_engine") in ("groq", "phonon"):
        return cfg[f"{cfg['voice_engine']}_voice"].title()
    if chosen(cfg):
        first, second, percent = mix(cfg["natural_voice"])
        return VOICES.get(first, first) + (f" + {percent}% {VOICES.get(second, second)}" if second else "")
    return cfg["voice_name"].replace("Microsoft ", "").replace(" Desktop", "")


# ---- the engine (see voice.py for what an engine does) -----------------------------------


class Speaker:
    """Plays one sound after the other; play() returns as soon as its own sound has started."""

    def __init__(self):
        import sounddevice

        self.sd = sounddevice
        self.lock = threading.Lock()  # cut() comes from another thread

    def play(self, audio, rate: int, volume: int, going) -> None:
        self.wait(going)
        with self.lock:
            if going():
                self.sd.play(audio * (volume / 100), rate)

    def wait(self, going) -> None:
        while going() and self.playing():
            time.sleep(0.02)

    def playing(self) -> bool:
        try:
            return self.sd.get_stream().active
        except RuntimeError:  # nothing was ever played
            return False
        except self.sd.PortAudioError:  # just closed
            return False

    def cut(self) -> None:
        with self.lock:
            self.sd.stop()


def with_pause(audio, text: str, rate: int):
    """The sound with our own quiet around it: a model's own is as long after a comma as after a full stop."""
    import numpy as np

    rest = int(RATE * PAUSES.get(text[-1], PAUSE) / speed(rate))
    loud = np.flatnonzero(abs(audio) > 0.01)
    return np.concatenate([audio[max(0, loud[0] - RATE // 20):loud[-1] + 1], np.zeros(rest, "f4")]) if loud.size else None


def speed(rate: int) -> float:
    return max(0.5, min(2.0, 1.08 ** (rate - 1)))


class Natural:
    label = "Kokoro"

    def __init__(self, name: str):
        import numpy as np

        self.np, self.speaker = np, Speaker()
        self.playing, self.cut = self.speaker.playing, self.speaker.cut
        model = _model_file()
        self.words, self.model = _words(name.startswith("b")), _model(str(model))
        with np.load(folder() / "voices.npz") as styles:
            first, second, percent = mix(name)
            self.style = styles[first]
            if second:
                self.style = self.style * (1 - percent / 100) + styles[second] * (percent / 100)
        self.voices = [name]
        self.warm_up()
        if model.name != _OLD:  # the new one is here and speaks
            with contextlib.suppress(OSError):  # still in use: the next start gets it
                (folder() / _OLD).unlink(missing_ok=True)

    def warm_up(self) -> None:
        if self.make("Hello.", 1) is None:  # a voice that can't speak must fail while it loads, not go silent
            raise RuntimeError("the voice made no sound")

    def make(self, text: str, rate: int):
        """The sound of one sentence, or None if there's nothing in it Kokoro can say."""
        np = self.np
        words = re.sub(r"\b(not)\b", r"[\1](+2)", readable(text), flags=re.I)  # misaki says "not" weakly: stress it
        sounds = [SOUNDS[c] for c in self.words(words)[0] if c in SOUNDS]
        pieces = [sounds[i:i + 500] for i in range(0, len(sounds), 500)]  # shortcut: may cut a word, only in 500+ sounds
        # i8: the model wants 64 bits, and numpy 1 on Windows makes 32
        out = [self.model.run(None, {"tokens": np.array([[0, *p, 0]], "i8"), "style": self.style[len(p) - 1],
                                     "speed": np.array([speed(rate)], "f4")})[0].ravel()
               for p in pieces if any(s > 16 for s in p)]  # more than punctuation
        return with_pause(np.concatenate(out), text, rate) if out else None

    def say(self, text: str, rate: int, volume: int, going) -> None:
        """Makes the sentence while the one before still plays, then starts it and returns."""
        for part in parts(text):
            if (audio := self._get(part, rate, going)) is not None:
                self.speaker.play(audio, RATE, volume, going)

    def sound(self, text: str, rate: int, going) -> tuple[bytes, int] | None:
        audio = self._get(text, rate, going)
        return None if audio is None else ((audio.clip(-1, 1) * 32767).astype("<i2").tobytes(), RATE)

    def _get(self, part: str, rate: int, going):
        voice = f"{self.label} {self.voices[0]} {rate}".lower()
        if known := kept.get(voice, part):
            return known[0]
        audio = self.make(part, rate) if going() else None
        if audio is not None:
            kept.keep(voice, part, audio, RATE)
        return audio
