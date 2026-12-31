"""Offers to fix the PC. Its memory, disk, battery and windows are fakes; nothing is closed or emptied."""

import threading
from types import SimpleNamespace

import pytest
from test_hands import toby  # noqa: F401  (a fixture)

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
    monkeypatch.setattr(fixes, "_closer", {})
    state.free, state.bin, state.battery, state.light = 100e9, (0, 0), None, 80
    monkeypatch.setattr(fixes.psutil, "disk_usage", lambda drive: SimpleNamespace(free=state.free))
    monkeypatch.setattr(fixes.psutil, "sensors_battery", lambda: state.battery)
    monkeypatch.setattr(winapi, "recycle_bin", lambda drive: state.bin)
    monkeypatch.setattr(winapi, "empty_recycle_bin", lambda drive: setattr(state, "bin", (0, 0)))
    monkeypatch.setattr(fixes, "brightness", lambda: state.light)
    monkeypatch.setattr(fixes, "set_brightness", lambda percent: setattr(state, "light", percent))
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
    assert not pc_state.shown  # nothing is wrong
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


def test_empties_the_recycle_bin_when_the_disk_is_full(pc_state, pc):
    pc_state.free, pc_state.bin = 3.2e9, (8 * 10**9, 231)
    fixes.look(pc_state.cfg)
    assert "Only 3.2 GB is left" in pc_state.shown[0].text and "holds 8.0 GB (231 things)" in pc_state.shown[0].text
    assert "The recycle bin is empty" in yes(pc_state) and pc_state.bin == (0, 0)


def test_leaves_a_recycle_bin_that_changed_since_he_asked(pc_state):
    pc_state.free, pc_state.bin = 3.2e9, (8 * 10**9, 231)
    fixes.look(pc_state.cfg)
    pc_state.bin = (9 * 10**9, 232)
    assert "left it alone" in yes(pc_state) and pc_state.bin == (9 * 10**9, 232)


def test_opens_windows_page_when_the_bin_would_not_help(pc_state, pc):
    pc_state.free = 3.2e9
    fixes.look(pc_state.cfg)
    assert "you choose there" in yes(pc_state) and pc.launched == [("uri", "ms-settings:storagesense")]


def test_dims_the_screen_on_a_low_battery_and_undoes_it(pc_state):
    pc_state.battery = SimpleNamespace(percent=18, power_plugged=True)
    fixes.look(pc_state.cfg)
    assert not pc_state.shown
    pc_state.battery.power_plugged = False
    fixes.look(pc_state.cfg)
    assert "The battery is at 18%. Shall I dim" in pc_state.shown[0].text
    assert "darker now" in yes(pc_state) and pc_state.light == fixes.DIM
    assert buddy.undo()[1] and pc_state.light == 80


@pytest.mark.parametrize("light", [None, 30])
def test_only_says_plug_in_when_dimming_is_no_use(pc_state, light):
    pc_state.battery, pc_state.light = SimpleNamespace(percent=9, power_plugged=False), light
    fixes.look(pc_state.cfg)
    assert pc_state.shown[0].text.endswith("Plug in soon.") and not pc_state.shown[0].button


def test_windows_own_answers_are_read(pc, monkeypatch):
    said = {"out": b"70\r\n"}
    monkeypatch.setattr(fixes.subprocess, "run", lambda cmd, **k: SimpleNamespace(stdout=said["out"]))
    assert fixes.brightness() == 70
    said["out"] = b""  # a screen on a desk
    assert fixes.brightness() is None


def test_yes_and_no_in_words(pc_state, toby):  # noqa: F811
    pc_state.memory, pc_state.apps = 93, {"chrome.exe": 4 * 2**30}
    fixes.look(pc_state.cfg)
    assert toby.handle("yes please") == ("Okay, I'm on it.", True) and pc_state.done.wait(5) and pc_state.closed == ["chrome.exe"]
    assert "wasn't waiting" in toby.handle("yes")[0]  # it was answered


def test_no_means_no_for_today(pc_state, toby, monkeypatch):  # noqa: F811
    pc_state.memory, pc_state.apps = 93, {"chrome.exe": 4 * 2**30}
    fixes.look(pc_state.cfg)
    assert toby.handle("no thanks") == ("Okay, not today.", True) and not pc_state.closed
    pc_state.free = 1e9  # and something else goes wrong
    fixes.look(pc_state.cfg)
    assert len(pc_state.shown) == 1

    class Tomorrow(buddy.dt.date):
        @classmethod
        def today(cls):
            return super().today() + buddy.dt.timedelta(days=1)

    monkeypatch.setattr(buddy.dt, "date", Tomorrow)
    monkeypatch.setattr(fixes, "_closer", {})
    fixes.look(pc_state.cfg)
    assert len(pc_state.shown) == 2 and pc_state.shown[1].text == pc_state.shown[0].text  # the same words again are fine


def test_one_offer_at_a_time_and_each_once_a_day(pc_state, monkeypatch):
    pc_state.memory, pc_state.apps, pc_state.free = 93, {"chrome.exe": 4 * 2**30}, 1e9
    fixes.look(pc_state.cfg)
    fixes.look(pc_state.cfg)
    assert [m.text[:6] for m in pc_state.shown] == ["Memory"]
    monkeypatch.setattr(buddy, "current", lambda: None)  # a minute later, and nobody answered
    fixes.look(pc_state.cfg)
    fixes.look(pc_state.cfg)
    assert [m.text[:6] for m in pc_state.shown] == ["Memory", "Only 1"]


def test_words_do_not_empty_the_recycle_bin(pc_state, toby):  # noqa: F811
    pc_state.free, pc_state.bin = 1e9, (8 * 10**9, 5)
    fixes.look(pc_state.cfg)
    assert "use its buttons" in toby.handle("yes")[0] and pc_state.bin[1] == 5
