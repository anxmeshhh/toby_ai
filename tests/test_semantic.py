"""The vector store, and memory/chats found by meaning (with the fake embedder)."""

import threading
import time

import pytest

from toby import brain, memory, semantic
from toby.semantic import embed as real_embed  # taken before the fake embedder replaces it


def test_index_add_search_remove_and_persist():
    ix = semantic.index("t")
    ix.add(["my physics exam is on friday", "I like green tea", "the wifi password is on the fridge"],
           [{"kind": "fact"}, {"kind": "fact"}, {"kind": "chat"}])
    best = ix.search("when is my exam", k=1)
    assert best[0][1]["text"] == "my physics exam is on friday" and best[0][0] > 0.3
    assert ix.search("exam", where=lambda it: it["kind"] == "chat", min_score=0.5) == []
    assert ix.remove(lambda it: "tea" not in it["text"]) == 1
    again = semantic.Index("t")  # reloaded from disk
    assert len(again) == 2 and again.vectors.shape == (2, semantic.DIMS)


def test_damaged_store_starts_empty():
    semantic.DIR.mkdir(parents=True, exist_ok=True)
    (semantic.DIR / "bad.json").write_text("{nope", "utf-8")
    assert len(semantic.Index("bad")) == 0


def test_facts_and_chats_are_searchable_by_meaning():
    memory.remember("my physics exam is on friday")
    memory.remember_chat("help me plan my exam week", "Sure: physics on Friday, maths on Monday.")
    found = [it["text"] for it in memory.related("what did I say about my exam", min_score=0.1)]
    assert any("physics exam" in t for t in found) and any("exam week" in t for t in found)
    memory.forget("physics exam")
    assert not any(it["text"] == "my physics exam is on friday" for it in semantic.index("memory").items)


@pytest.mark.parametrize("said, reply, kept", [
    ("message Robin 1 hi", "Which Robin 1 chat—individual, “Dinner” group, or “Travel” group?", False),
    ("message Robin hi", "Which one? User cancelled the request.", False),
    ("message Robin hi", "I couldn’t find that chat.", False),
    ("play a Robin song", "Let me know if you’d like me to open Spotify.", False),
    ("Yes", "Song queued. Enjoy.", False),
    ("when is Robin's exam", "It's on Friday.", True)])
def test_old_questions_and_failures_do_not_steer_a_new_request(said, reply, kept):
    memory.remember_chat(said, reply)
    assert bool(memory.related(said, min_score=0.0)) is kept
    assert len(memory.chats()) == 1  # still on the MEMORY page, for you to delete


def test_related_memories_reach_the_prompt(cfg, events, monkeypatch):
    from test_brain import FakeGroq, answer

    monkeypatch.setattr(memory, "RELATED_MIN", 0.1)  # the fake embedder scores lower than the real model
    for i in range(12):
        memory.remember(f"unrelated fact number {i} about cooking pasta")
    memory.remember_chat("my exam is on friday", "Good luck with the exam on Friday!")
    b = brain.Brain(cfg, lambda n, a: "ok", events)
    b.client = FakeGroq(answer("Friday."))
    b.ask("when is my exam")
    system = b.client.requests[0]["messages"][0]["content"]
    assert "Related from earlier conversations" in system and "exam on Friday" in system


def test_ai_replies_are_kept_for_later(cfg, events):
    from toby import core

    a = core.Assistant(cfg, events)
    a.brain.ask = lambda text: "Your exam is on Friday."
    a.handle("when is my exam?")
    assert any("exam is on Friday" in it["text"] for it in semantic.index("memory").items)


def test_works_without_semantic(monkeypatch):
    monkeypatch.setattr(semantic, "available", lambda: False)
    assert memory.remember("still saved as a plain fact")
    assert memory.related("anything") == []


def test_a_task_does_not_wait_while_the_model_loads(monkeypatch):
    monkeypatch.setattr(semantic, "_model", None)
    assert semantic._lock.acquire()  # the start-up warm-up is still downloading the model
    try:
        started = time.time()
        with pytest.raises(semantic.SemanticUnavailable):
            real_embed(["open notepad"])
        assert time.time() - started < 3
    finally:
        semantic._lock.release()


# ---- a request never waits for Toby's own reading (MN2.9) ------------------------------------------

REAL_QUIET = semantic.QUIET


class SlowModel:
    """Takes `each` seconds per text. .order: the first word of every portion it got."""

    def __init__(self, each=0.02):
        self.each, self.order, self.started = each, [], threading.Event()

    def embed(self, texts):
        self.order.append(texts[0].split()[0])
        self.started.set()
        time.sleep(self.each * len(texts))
        return [[1.0] + [0.0] * (semantic.DIMS - 1) for _ in texts]


@pytest.fixture
def slow(monkeypatch):
    model = SlowModel()
    monkeypatch.setattr(semantic, "embed", real_embed)
    monkeypatch.setattr(semantic, "_model", model)
    monkeypatch.setattr(semantic, "QUIET", 0.1)
    monkeypatch.setattr(semantic, "_last", float("-inf"))
    monkeypatch.setattr(semantic, "_stuck", False)
    yield model
    wait_for(lambda: not memory._late and not semantic._lock.locked())


def wait_for(done, seconds=10):
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "it took too long"
        time.sleep(0.01)


def index_in_background(parts):
    ix = semantic.index("project")
    work = threading.Thread(target=lambda: ix.add([f"part {n}" for n in range(parts)], background=True), daemon=True)
    work.start()
    return ix, work


def test_a_request_goes_before_the_indexing_which_still_gets_done(slow, monkeypatch):
    monkeypatch.setattr(semantic, "QUIET", REAL_QUIET)  # on a busy PC, more than 0.1 s can pass between two of these requests
    ix, work = index_in_background(60)  # 1.2 seconds in one go
    assert slow.started.wait(5)
    began = time.monotonic()
    for _ in range(3):  # one request needs the model a few times
        semantic.embed(["request"])
    assert time.monotonic() - began < 0.6 and work.is_alive()
    asked = [i for i, word in enumerate(slow.order) if word == "request"]
    assert asked[-1] - asked[0] == 2  # no part of the index in between
    work.join(10)
    assert [it["text"] for it in ix.items] == [f"part {n}" for n in range(60)] and len(ix.vectors) == 60


def test_a_busy_model_holds_a_request_up_only_once_and_the_chat_is_still_kept(slow, monkeypatch):
    monkeypatch.setattr(semantic, "WAIT", 0.2)
    with semantic._lock:  # it's loading, for as long as this lasts
        began = time.monotonic()
        for _ in range(5):
            with pytest.raises(semantic.SemanticUnavailable):
                semantic.embed(["request"])
        memory.remember_chat("when is my exam", "It's on Friday.", others=True)
        assert time.monotonic() - began < 0.5 and memory.chats() == []
    wait_for(memory.chats)
    [kept] = memory.chats()
    assert "exam" in kept["text"] and kept["others"] is True
    semantic.embed(["request"])  # and the next request uses the model again


@pytest.mark.parametrize("forget", [memory.forget_chats, lambda: memory.forget_chats("You said: a secret\nToby answered: Okay.")])
def test_a_chat_you_delete_before_it_is_stored_does_not_come_back(slow, monkeypatch, forget):
    monkeypatch.setattr(semantic, "WAIT", 0.05)
    with semantic._lock:
        memory.remember_chat("a secret", "Okay.")
        assert forget() == 1
        memory.remember("I like tea")  # a fact comes later too
    wait_for(lambda: len(semantic.index("memory")))
    wait_for(lambda: not memory._late)
    assert [it["text"] for it in semantic.index("memory").items] == ["I like tea"]


def test_deleting_it_while_the_model_works_on_it_counts_too(slow):
    slow.each = 0.3
    memory._late.append({"text": "a secret", "kind": "chat"})
    work = threading.Thread(target=memory._add_late, daemon=True)
    work.start()
    assert slow.started.wait(5)
    memory.forget_chats()
    work.join(10)
    assert memory.chats() == [] and memory._late == []


def test_a_model_that_cannot_load_leaves_nothing_waiting(monkeypatch):
    def broken(texts, background=False):
        raise semantic.SemanticUnavailable("no model")

    monkeypatch.setattr(semantic, "embed", broken)
    memory.remember_chat("hi", "Hello.")
    wait_for(lambda: not memory._late)
