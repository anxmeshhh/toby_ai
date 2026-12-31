"""Offers to fix the PC. Its memory, disk, battery and windows are fakes; nothing is closed or emptied."""

import threading
from types import SimpleNamespace

import pytest

from toby import buddy, fixes, tools, winapi


@pytest.fixture
def pc_state(cfg, monkeypatch):
    """A PC with nothing wrong. shown: what he said."""
    windows = [winapi.Window(1, "Report - Word", "winword.exe"), winapi.Window(2, "Shop - Google Chrome", "chrome.exe"),
               winapi.Window(3, "Files", "explorer.exe")]
    state = SimpleNamespace(memory=50, apps={}, windows=windows, closed=[], stays=False, shown=[], cfg=cfg, done=threading.Event())

    def close(exe):
        state.closed.append(exe)
        if not state.stays:
            state.windows = [w for w in state.windows if w.exe != exe]

    monkeypatch.setattr(fixes.psutil, "virtual_memory", lambda: SimpleNamespace(percent=state.memory))
    monkeypatch.setattr(tools, "memory_by_app", lambda: state.apps)
    monkeypatch.setattr(tools, "ask_to_close", close)
    monkeypatch.setattr(winapi, "windows", lambda: state.windows)
    monkeypatch.setattr(winapi, "front_window", lambda: state.windows[0])
    monkeypatch.setattr(buddy, "is_busy", lambda: False)
    monkeypatch.setattr(fixes, "WAIT", 0)
    monkeypatch.setattr(fixes, "_done", state.done.set)
    buddy.start(state.shown.append, cfg)
    return state


def yes(state):
    assert buddy.accept(state.shown[-1]) == "Okay, I'm on it."
    assert state.done.wait(5)
    return state.shown[-1].text


def test_offers_to_close_what_fills_the_memory(pc_state):
    pc_state.apps = {"chrome.exe": 4 * 2**30, "explorer.exe": 9 * 2**30, "winword.exe": 6 * 2**30, "service.exe": 8 * 2**30}
    fixes.look(pc_state.cfg)
    assert not pc_state.shown  # there's enough memory
    pc_state.memory = 93
    fixes.look(pc_state.cfg)  # not Windows itself, not the app you're in, and nothing without a window
    assert "Chrome uses 4.0 GB. Shall I close it?" in pc_state.shown[0].text and not pc_state.closed
    assert yes(pc_state) == "Chrome is closed. Memory is at 93% now." and pc_state.closed == ["chrome.exe"]
    assert buddy.actions()[-1]["what"] == "closed Chrome" and buddy.actions()[-1]["allowed"] == "you"


def test_says_so_when_the_app_stays_open(pc_state):
    pc_state.memory, pc_state.apps, pc_state.stays = 93, {"chrome.exe": 4 * 2**30}, True
    fixes.look(pc_state.cfg)
    assert "it's still open" in yes(pc_state)


@pytest.mark.parametrize("apps, off", [({"chrome.exe": 2**30}, False), ({"chrome.exe": 4 * 2**30}, True), ({}, False)])
def test_no_offer_that_would_not_help_or_is_not_allowed(pc_state, apps, off):
    pc_state.memory, pc_state.apps = 95, apps
    if off:
        tools.set_permission("close_app", "off", pc_state.cfg)
    fixes.look(pc_state.cfg)
    assert not pc_state.shown
