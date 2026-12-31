"""How long Toby himself needs for everyday commands that need no AI, from your sentence to the start of the action.

The goal is 95 of 100 under 0.2 seconds. The skills themselves are pretend, so what Windows and the apps need isn't in here. For the
numbers of your PC:

    TOBY_REAL_MODEL=1 python -m pytest tests/test_local_speed.py -s

TOBY_REAL_MODEL: with the small language model that Toby downloaded, which matches most of these. It's only read, and never downloaded here.
"""

import functools
import os
import statistics
import time
from pathlib import Path

import pytest

from toby import buddy, chat, intents, limits, semantic, tools

EMBED = semantic.embed  # before conftest puts the pretend one in its place

SAY = ["mute", "minimize this", "volume 30", "pause", "next song", "open spotify", "open notepad", "close notepad", "what time is it?", "what's the date",
       "how's my battery", "set a 10 minute timer", "open youtube", "open downloads", "lock my pc", "take a note: buy milk", "volume kam karo",
       "spotify kholo", "what are you doing?", "remind me in 5 minutes to stretch", "what do you know about me", "good evening",
       "take a screenshot", "undo that", "my routines", "what am I working on?"]
ROUNDS = 5
GOAL = 0.2


@pytest.fixture
def quick(assistant, monkeypatch):
    """Every skill answers at once, and the AI is noted instead of asked."""
    began = {}

    def at_once(skill):
        @functools.wraps(skill)  # it still says which arguments it takes
        def fn(**args):
            began.setdefault("at", time.perf_counter())
            return "done"
        return fn

    for name, spec in tools.TOOLS.items():
        monkeypatch.setitem(tools.TOOLS, name, {**spec, "fn": at_once(spec["fn"]), "prepare": None, "state": None})
    if os.environ.get("TOBY_REAL_MODEL"):
        monkeypatch.setenv("HF_HUB_OFFLINE", "1")
        monkeypatch.setattr(semantic, "MODELS", Path.home() / ".toby" / "models")
        monkeypatch.setattr(semantic, "embed", EMBED)
        monkeypatch.setattr(semantic, "WAIT", 30)
        monkeypatch.setattr(intents, "_table", None)
    monkeypatch.setattr(limits, "check", lambda task: None)
    needed = []
    assistant.brain.ask = lambda text: needed.append(text) or "The AI."
    assistant.cfg["write_actions"] = "auto"
    return assistant, began, needed


def test_everyday_commands_start_within_the_goal(quick):
    toby, began, needed = quick
    toby.handle("hello")  # the first one loads what the others share
    took = {}
    for _ in range(ROUNDS):
        for text in SAY:
            began.clear()
            chat.close()
            start = time.perf_counter()
            toby.handle(text)
            took.setdefault(text, []).append(began.get("at", time.perf_counter()) - start)
            buddy.take_undo()
    own = {text: times for text, times in took.items() if text not in needed}
    every = sorted(t for times in own.values() for t in times)
    p50, p95 = statistics.median(every), every[int(len(every) * 0.95) - 1]
    slowest = max(own, key=lambda text: statistics.median(own[text]))
    print(f"\n{len(every)} commands: p50 {p50 * 1000:.0f} ms, p95 {p95 * 1000:.0f} ms, worst {every[-1] * 1000:.0f} ms. "
          f"Slowest: {slowest!r}, {statistics.median(own[slowest]) * 1000:.0f} ms. Needed the AI: {sorted(set(needed) & set(SAY))}")
    assert len(own) >= (len(SAY) - 6 if os.environ.get("TOBY_REAL_MODEL") else 8)  # else it measures nothing
    assert p95 < GOAL
