"""The vector store, and memory/chats found by meaning (with the fake embedder)."""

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
    ("message Gungun 1 hi", "Which Gungun 1 chat—individual, “Dance” group, or “Photo” group?", False),
    ("message Gungun hi", "Which one? User cancelled the request.", False),
    ("message Gungun hi", "I couldn’t find that chat.", False),
    ("play a Gungun song", "Let me know if you’d like me to open Spotify.", False),
    ("Yes", "Song queued. Enjoy.", False),
    ("when is Gungun's exam", "It's on Friday.", True)])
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
    import time

    import pytest

    monkeypatch.setattr(semantic, "_model", None)
    assert semantic._lock.acquire()  # the start-up warm-up is still downloading the model
    try:
        started = time.time()
        with pytest.raises(semantic.SemanticUnavailable):
            real_embed(["open notepad"])
        assert time.time() - started < 3
    finally:
        semantic._lock.release()
