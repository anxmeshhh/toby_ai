"""The HUD: helpers, and a frame drawn in a hidden window (never shown or focused)."""

import tkinter as tk

import pytest

from toby import hud


def test_helpers():
    assert hud.speed(500) == ("500", "B/s")
    assert hud.speed(920_900) == ("920.9", "KB/s")
    assert hud.speed(2_500_000) == ("2.5", "MB/s")
    assert hud.duration(3 * 3600 + 10 * 60) == "3h 10m"
    assert hud.duration(2 * 86400 + 5 * 3600) == "2d 5h"
    assert hud.spaced("TOBY") == "T O B Y"
    assert hud.ease(0) == 0 and hud.ease(1) == 1 and hud.ease(5) == 1


def test_sample_reads_the_pc():
    first = hud.sample()
    second = hud.sample(first)
    for key in ("cpu", "mem", "disk", "disk_free", "uptime", "down", "up"):
        assert second[key] >= 0
    assert 0 <= second["mem"] <= 100


class HiddenTop(tk.Toplevel):
    """A Toplevel that stays hidden: no full screen, no focus stealing during tests."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.withdraw()

    def attributes(self, *a):
        if a[:1] != ("-fullscreen",):
            return super().attributes(*a)

    def focus_force(self):
        pass


@pytest.fixture
def root(monkeypatch):
    monkeypatch.setattr(hud.tk, "Toplevel", HiddenTop)
    for _ in range(5):
        try:
            r = tk.Tk()
            break
        except tk.TclError:
            continue
    r.withdraw()
    yield r
    r.destroy()


def test_draws_and_closes(root, cfg):
    closed = []
    h = hud.Hud(root, cfg, on_close=lambda: closed.append(1))
    h.data.update(bat=15.0, plugged=False)  # low battery path
    h.opened -= 2  # past the intro
    h._frame()
    assert h.c.find_withtag("static") and h.c.find_withtag("live")
    h.close()
    h.closing -= 1  # fade-out finished
    h._frame()
    assert closed == [1] and not h.alive


def test_no_battery(root, cfg):
    h = hud.Hud(root, cfg)
    h.data.update(bat=None)
    h._frame()
    texts = [h.c.itemcget(i, "text") for i in h.c.find_withtag("live") if h.c.type(i) == "text"]
    assert "AC POWER" in texts
    h._destroy()


def test_launch_buttons(root, cfg, monkeypatch):
    opened = []
    monkeypatch.setattr(hud.os, "startfile", lambda p: opened.append(p))
    monkeypatch.setattr(hud.webbrowser, "open", lambda u: opened.append(u))
    h = hud.Hud(root, cfg)
    for key in ("terminal", "browser", "files", "monitor"):
        h.launch(key)
    assert opened[0] == "wt.exe" and "google" in opened[1] and opened[3] == "taskmgr.exe"
    h._destroy()
