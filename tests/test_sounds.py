"""Small sounds: made in memory here, never played."""

import io
import threading
import time
import wave
from types import SimpleNamespace

import pytest
from test_moments import scene  # noqa: F401  (a fixture)
from test_overlay import hud_ov, ov, stub_window_manager  # noqa: F401  (ov, hud_ov: fixtures)

from toby import buddy, config, private, sounds, tasks

PLAY = sounds.play  # conftest.py replaces it, so no test makes a noise


@pytest.fixture
def out(monkeypatch):
    """What would come out of the speakers."""
    heard = []
    monkeypatch.setattr(sounds, "_out", heard.append)
    monkeypatch.setattr(sounds, "late", lambda cfg: False)
    return heard


def played(name, cfg):
    said = PLAY(name, cfg)
    for thread in threading.enumerate():
        if thread.name == "toby-sound":
            thread.join(5)
    return said


@pytest.mark.parametrize("name", sounds.NOTES)
def test_each_is_short_quiet_and_does_not_click(name):
    with wave.open(io.BytesIO(sounds.made(name, sounds.LOUD))) as w:
        assert w.getnframes() / w.getframerate() < 0.6
        values = memoryview(w.readframes(w.getnframes())).cast("h")
    assert 1000 < max(map(abs, values)) < 32767 * 0.2
    assert abs(values[0]) < 50 and abs(values[-1]) < 50 and max(abs(a - b) for a, b in zip(values, values[1:])) < 2500


def test_when_it_stays_quiet(out, cfg, scene, monkeypatch):  # noqa: F811
    assert played("done", cfg) and len(out) == 1
    for busy in ({"call": True}, {"full": True}):  # a call; a film or a game
        scene(**busy)
        assert not played("done", cfg)
    scene()
    cfg["quiet_by_hand"] = ["quiet", time.time() + 60]
    assert not played("ask", cfg)
    cfg["quiet_by_hand"] = []
    cfg["presenting"] = True
    assert not played("ask", cfg)
    cfg["presenting"] = False
    monkeypatch.setattr(private, "on", lambda: True)
    assert not played("ring", cfg)
    monkeypatch.setattr(private, "on", lambda: False)
    cfg["sounds"] = False
    assert not played("done", cfg) and len(out) == 1
    cfg["sounds"] = True
    monkeypatch.setattr(sounds, "late", lambda cfg: True)
    assert played("done", cfg) and out[1] == sounds.made("done", sounds.LOUD / 2) != out[0]


def finish(ov, ok=True, took=buddy.LONG_TASK + 1):  # noqa: F811
    ov._on_task_done(tasks.Task(1, "write a report", reply="It's ready.", ok=ok, status="done", started=time.time() - took))


def test_the_bar_makes_them_only_when_he_does_not_say_it(hud_ov, pc):  # noqa: F811
    del hud_ov.speak  # the real one, not the fixture's
    hud_ov.voice, hud_ov.muted = None, False
    finish(hud_ov)
    finish(hud_ov, ok=False)
    finish(hud_ov, took=3)  # you're still looking at it
    hud_ov._on_notify("Time's up: tea.")
    assert pc.sounds == ["done", "wrong", "ring"]
    done, box = threading.Event(), {}
    hud_ov._on_confirm("Allow this?", done, box)
    hud_ov._answer_confirm(False)
    assert pc.sounds.pop() == "ask"
    hud_ov.voice = SimpleNamespace(say=lambda text, **k: None, stop=lambda: None, talking=lambda: False)
    finish(hud_ov)
    hud_ov._on_notify("Time's up: tea.")
    assert pc.sounds == ["done", "wrong", "ring"]  # he said both aloud
    hud_ov.muted = True
    finish(hud_ov)
    assert len(pc.sounds) == 3


def test_the_switch(hud_ov, pc):  # noqa: F811
    hud_ov.muted = False
    hud_ov._show_settings("Sounds")
    hud_ov._toggle_sounds()
    assert config.load()["sounds"] is False
    hud_ov._toggle_sounds()
    assert config.load()["sounds"] is True and pc.sounds == ["done", "done"]  # play() itself says no while they're off


def test_a_job_from_your_phone_makes_no_sound_in_the_room(hud_ov, pc):  # noqa: F811
    hud_ov.quiet_reply = True
    hud_ov.sound("done")
    hud_ov.quiet_reply, hud_ov.phone_ask = False, ("phone", "1")
    hud_ov.sound("wrong")
    assert pc.sounds == []
    hud_ov.phone_ask = None
    hud_ov.sound("done")
    assert pc.sounds == ["done"]
