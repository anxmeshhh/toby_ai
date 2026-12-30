"""Search by meaning: local embeddings + a small vector store.

An embedding turns text into a list of 384 numbers that captures its meaning, so
"what did I tell you about my exam" lands near "my physics exam is on Friday" even
with no words in common. Toby compares them with cosine similarity (the dot product
of unit-length vectors: 1.0 = same meaning, ~0.3 = unrelated).

    model   BAAI/bge-small-en-v1.5 via fastembed (onnxruntime). ~70 MB, downloaded once,
            then fully offline; about 5 ms per query on a laptop CPU.
    store   Index: one collection per purpose, saved in ~/.toby/vectors/<name>.npz
            (the vectors) + <name>.json (the text and where it came from).

Everything here is optional: if fastembed isn't installed or the model can't load,
`available()` is False and Toby simply works without meaning-search.
"""

from __future__ import annotations

import importlib.util
import io
import json
import logging
import os
import threading
import time
import zipfile

import numpy as np

from . import config, private

# Toby runs without a window: there, the download's progress bars freeze it for good (tqdm's lock)
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

log = logging.getLogger("toby.semantic")

MODEL = "BAAI/bge-small-en-v1.5"
DIMS = 384
DIR = config.HOME / "vectors"
MODELS = config.HOME / "models"  # not fastembed's default in Temp, which Windows cleans out

WAIT = 1.0  # seconds a request waits for the model; then it goes on without meaning-search
PORTION = 4  # texts background work embeds before it looks whether a request is waiting: about 0.2 s
QUIET = 2.0  # seconds background work rests after a request used the model: the same request often needs it again

_model = None
_lock = threading.Lock()  # one at a time uses the model
_failed = False
_line = threading.Condition()  # guards the three below
_waiting = 0  # requests waiting for the model
_last = float("-inf")  # when a request last asked for it
_stuck = False  # a request gave up on the one who has the model now, so nobody else waits for that one


class SemanticUnavailable(Exception):
    pass


def available() -> bool:
    return not _failed and importlib.util.find_spec("fastembed") is not None


def _take_turn() -> None:
    """For a request: get the model, before any background work. Raises when that takes too long: the first load may
    download for minutes."""
    global _waiting, _last, _stuck
    with _line:
        _waiting += 1
        patience = 0 if _stuck else WAIT
    got = _lock.acquire(timeout=patience)
    with _line:
        _waiting -= 1
        _last, _stuck = time.monotonic(), not got
        _line.notify_all()
    if not got:
        raise SemanticUnavailable("the embedding model is loading or busy")


def _take_turn_in_background() -> None:
    """Get the model once no request is waiting for it, or has just used it. A plain lock isn't fair: letting go of it
    for a moment would mostly give it straight back."""
    global _stuck
    with _line:
        while _waiting or time.monotonic() < _last + QUIET:
            _line.wait(QUIET)
    _lock.acquire()
    with _line:
        _stuck = False


def embed(texts: list[str], background: bool = False) -> np.ndarray:
    """Unit-length vectors, one row per text. Loads the model on first use.
    background: nobody is waiting for this, so requests go first, however long it takes."""
    if background and len(texts) > PORTION:
        return np.vstack([embed(texts[i:i + PORTION], True) for i in range(0, len(texts), PORTION)])
    global _model, _failed
    _take_turn_in_background() if background else _take_turn()
    try:
        if _model is None:
            try:
                os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # its own downloader, which private mode couldn't stop
                from fastembed import TextEmbedding

                if private.on():
                    _model = TextEmbedding(MODEL, cache_dir=str(MODELS), local_files_only=True)
                else:
                    with private.out("a download of the model that finds by meaning"):
                        _model = TextEmbedding(MODEL, cache_dir=str(MODELS))
            except Exception as exc:
                _failed = not private.on()  # else it may only have to be downloaded, later
                raise SemanticUnavailable(f"embedding model unavailable: {exc}") from exc
        vecs = np.array(list(_model.embed(list(texts))), dtype=np.float32)
    finally:
        _lock.release()
    return vecs / np.clip(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-9, None)


def warm_up() -> None:
    """Load the model in the background at startup, so the first search is instant."""
    try:
        embed(["hello"], background=True)
    except SemanticUnavailable as exc:
        log.warning("%s", exc)


class Index:
    """A named vector store. Each item: {"text": ..., plus any metadata}.
    shortcut: brute-force numpy search, fine up to ~100K items; move to sqlite-vec beyond that."""

    def __init__(self, name: str):
        self.path = DIR / f"{name}.npz"
        self.old = DIR / f"{name}.json"  # the items had their own file before; the next save moves them
        self.lock = threading.Lock()
        try:
            with np.load(io.BytesIO(config._patiently(self.path.read_bytes))) as saved:
                self.vectors = saved["v"]
                self.items = json.loads(bytes(saved["items"]) if "items" in saved else self.old.read_bytes())
            if len(self.items) != len(self.vectors):
                raise ValueError("vectors and items out of step")
        except FileNotFoundError:
            self.vectors, self.items = np.zeros((0, DIMS), np.float32), []
        except OSError as exc:  # in use: not damaged, so the next search tries again
            raise SemanticUnavailable(f"can't read the index {name} now: {exc}") from exc
        except (ValueError, KeyError, EOFError, zipfile.BadZipFile):
            log.error("the index %s was damaged; it's kept as %s.damaged", name, self.path.name)
            os.replace(self.path, self.path.with_name(self.path.name + ".damaged"))
            self.vectors, self.items = np.zeros((0, DIMS), np.float32), []

    def __len__(self) -> int:
        return len(self.items)

    def _save(self) -> None:
        out = io.BytesIO()
        np.savez(out, v=self.vectors, items=np.frombuffer(json.dumps(self.items, ensure_ascii=False).encode(), np.uint8))
        config.write_file(self.path, out.getvalue())
        self.old.unlink(missing_ok=True)

    def add(self, texts: list[str], metas: list[dict] | None = None, background: bool = False, wanted=None) -> None:
        """wanted(): asked right before they go in; False when they were deleted while the model was busy."""
        if not texts:
            return
        vecs = embed(texts, background)
        metas = metas or [{} for _ in texts]
        with self.lock:
            if wanted and not wanted():
                return
            self.vectors = np.vstack([self.vectors, vecs])
            self.items += [{"text": t, **m} for t, m in zip(texts, metas)]
            self._save()

    def remove(self, keep_if) -> int:
        """Drop every item for which keep_if(item) is False. Returns how many went."""
        with self.lock:
            mask = [bool(keep_if(it)) for it in self.items]
            gone = mask.count(False)
            if gone:
                self.vectors = self.vectors[np.array(mask, dtype=bool)] if self.items else self.vectors
                self.items = [it for it, k in zip(self.items, mask) if k]
                self._save()
        return gone

    def search(self, query: str, k: int = 5, min_score: float = 0.0, where=None) -> list[tuple[float, dict]]:
        """Best matches as (score, item), highest first."""
        if not self.items or not query.strip():
            return []
        q = embed([query])[0]
        with self.lock:
            scores = self.vectors @ q
            order = np.argsort(-scores)
            out = []
            for i in order:
                if scores[i] < min_score or len(out) >= k:
                    break
                if where is None or where(self.items[i]):
                    out.append((float(scores[i]), self.items[i]))
        return out


_indexes: dict[str, Index] = {}


def index(name: str) -> Index:
    """The shared Index for a name (one per process)."""
    if name not in _indexes:
        _indexes[name] = Index(name)
    return _indexes[name]
