"""The on-screen bar, tested without ever showing it.

The window is created withdrawn (invisible) and show/hide/focus are switched off, so
nothing appears on screen and no keyboard focus is taken. Instead of typing, tests
call the same handlers the keyboard would, and pump tkinter's event loop by hand.
"""

import threading
import time

import pytest

from toby import core, overlay


def pump(ov, seconds=0.0):
    """Process queued worker messages and let tkinter run its timers for a while."""
    end = time.time() + seconds
    while True:
        while not ov.inbox.empty():
            kind, *args = ov.inbox.get_nowait()
            getattr(ov, f"_on_{kind}")(*args)
        ov.root.update()
        if time.time() >= end:
            break
        time.sleep(0.01)


def texts(ov):
    """All text currently shown in the feed."""
    out = []

    def walk(w):
        try:
            t = w.cget("text")
            if t:
                out.append(t)
        except Exception:
            pass
        for c in w.winfo_children():
            walk(c)

    walk(ov.feed)
    return " | ".join(out)


@pytest.fixture
def ov(cfg, monkeypatch):
    monkeypatch.setattr(overlay.Overlay, "show", lambda self: None)
    monkeypatch.setattr(overlay.Overlay, "hide", lambda self: setattr(self, "visible", False))
    monkeypatch.setattr(overlay.Overlay, "_focus", lambda self, ev=None: None)
    # Creating many Tk windows in one process sometimes fails while Tcl loads its
    # library ("invalid command name tcl_findLibrary"), a known Windows quirk. Retry.
    for attempt in range(5):
        try:
            o = overlay.Overlay(cfg)
            break
        except overlay.tk.TclError:
            if attempt == 4:
                raise
            time.sleep(0.1)
    o.assistant = core.Assistant(cfg, o)
    o.spoken = []
    o.speak = o.spoken.append
    yield o
    try:
        o.root.destroy()
    except Exception:
        pass


def submit(ov, text):
    ov.entry.delete(0, "end")
    ov.entry.insert(0, text)
    ov._on_enter()


def wait_until(ov, cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        pump(ov, 0.02)
        if cond():
            return True
    return False


def test_window_starts_hidden(ov):
    assert ov.root.state() == "withdrawn"


def test_local_command_round_trip(ov):
    submit(ov, "what time is it")
    assert ov.busy
    assert wait_until(ov, lambda: not ov.busy and ov.typing is None)
    assert "It's " in texts(ov)
    assert ov.spoken and ov.spoken[-1].startswith("It's ")
    assert ov.entry.get() == ""


def test_actions_show_spinner_then_tick(ov, pc):
    submit(ov, "open spotify")
    assert wait_until(ov, lambda: not ov.busy and ov.typing is None)
    shown = texts(ov)
    assert "✓" in shown and "opening spotify" in shown and "Opening Spotify." in shown


def test_confirm_allow_and_deny(ov):
    for answer in (True, False):
        result = {}
        t = threading.Thread(target=lambda: result.setdefault("ok", ov.confirm("Toby wants to: x. Allow?")))
        t.start()
        assert wait_until(ov, lambda: ov.pending_confirm is not None)
        assert "Allow  ⏎" in texts(ov)
        ov._on_enter() if answer else ov._on_escape()
        t.join(2)
        assert result["ok"] is answer
        assert ov.pending_confirm is None


def test_busy_bar_refuses_a_second_request(ov, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(ov.assistant, "handle", lambda text: (release.wait(5), ("done", True))[1])
    submit(ov, "slow thing")
    submit(ov, "another")
    pump(ov)
    assert "Still working on the last one" in texts(ov)
    release.set()
    assert wait_until(ov, lambda: not ov.busy)


def test_errors_turn_the_beetle_red(ov, monkeypatch):
    monkeypatch.setattr(ov.assistant, "handle", lambda text: ("I can't reach Groq.", False))
    submit(ov, "joke")
    assert wait_until(ov, lambda: ov.bug_state == "error", timeout=6)


def test_slash_commands(ov):
    submit(ov, "/usage")
    assert "tokens" in texts(ov)
    submit(ov, "/mute")
    assert ov.muted and "muted" in texts(ov)
    submit(ov, "/unmute")
    assert not ov.muted
    submit(ov, "/nope")
    assert "Unknown command" in texts(ov)
    submit(ov, "/help")
    assert "/clear" in texts(ov)


def test_history_recall(ov):
    for t in ("/usage", "/status"):
        submit(ov, t)
    ov._recall(-1)
    assert ov.entry.get() == "/status"
    ov._recall(-1)
    assert ov.entry.get() == "/usage"
    ov._recall(1)
    ov._recall(1)
    assert ov.entry.get() == ""


def test_timer_notification(ov):
    ov.notify("Time's up: tea")
    pump(ov)
    assert "Time's up: tea" in texts(ov) and ov.spoken[-1] == "Time's up: tea"


def test_goodbye_puts_the_beetle_to_sleep(ov):
    submit(ov, "go to sleep")
    assert ov.quitting and ov.bug_state == "sleeping"
    assert str(ov.entry["state"]) == "disabled"


def test_stop_file_triggers_sleep(ov):
    from toby import config

    config.STOP_FILE.write_text("stop")
    ov._watch_files()
    assert ov.quitting and not config.STOP_FILE.exists()


def test_beetle_canvas_draws_frames(ov):
    ov._set_bug("happy")
    ov._draw_bug()
    colors = {c for row in ov.cell_colors for c in row}
    assert "#5fd7ff" in colors and len(colors) > 4
