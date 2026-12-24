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
import json
import logging
import os
import threading

import numpy as np

from . import config

# Toby runs without a window: there, the download's progress bars freeze it for good (tqdm's lock)
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

log = logging.getLogger("toby.semantic")

MODEL = "BAAI/bge-small-en-v1.5"
DIMS = 384
DIR = config.HOME / "vectors"
MODELS = config.HOME / "models"  # not fastembed's default in Temp, which Windows cleans out

_model = None
_lock = threading.Lock()
_failed = False


class SemanticUnavailable(Exception):
    pass


def available() -> bool:
    return not _failed and importlib.util.find_spec("fastembed") is not None


def embed(texts: list[str]) -> np.ndarray:
    """Unit-length vectors, one row per text. Loads the model on first use."""
    global _model, _failed
    # the first load may download for minutes: a task doesn't wait for it, it works without meaning-search
    if not _lock.acquire(timeout=-1 if _model is not None else 1):
        raise SemanticUnavailable("embedding model still loading")
    try:
        if _model is None:
            try:
                from fastembed import TextEmbedding

                _model = TextEmbedding(MODEL, cache_dir=str(MODELS))
            except Exception as exc:
                _failed = True
                raise SemanticUnavailable(f"embedding model unavailable: {exc}") from exc
        vecs = np.array(list(_model.embed(list(texts))), dtype=np.float32)
    finally:
        _lock.release()
    return vecs / np.clip(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-9, None)


def warm_up() -> None:
    """Load the model in the background at startup, so the first search is instant."""
    try:
        embed(["hello"])
    except SemanticUnavailable as exc:
        log.warning("%s", exc)


class Index:
    """A named vector store. Each item: {"text": ..., plus any metadata}.
    shortcut: brute-force numpy search, fine up to ~100K items; move to sqlite-vec beyond that."""

    def __init__(self, name: str):
        self.path = DIR / f"{name}.npz"
        self.meta_path = DIR / f"{name}.json"
        self.lock = threading.Lock()
        try:
            self.vectors = np.load(self.path)["v"]
            self.items = json.loads(self.meta_path.read_text("utf-8"))
            if len(self.items) != len(self.vectors):
                raise ValueError("vectors and items out of step")
        except (OSError, ValueError, KeyError):
            self.vectors, self.items = np.zeros((0, DIMS), np.float32), []

    def __len__(self) -> int:
        return len(self.items)

    def _save(self) -> None:
        DIR.mkdir(parents=True, exist_ok=True)
        np.savez(self.path, v=self.vectors)
        self.meta_path.write_text(json.dumps(self.items, ensure_ascii=False), "utf-8")

    def add(self, texts: list[str], metas: list[dict] | None = None) -> None:
        if not texts:
            return
        vecs = embed(texts)
        metas = metas or [{} for _ in texts]
        with self.lock:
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
