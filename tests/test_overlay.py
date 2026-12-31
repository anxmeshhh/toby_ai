"""The on-screen bar, tested without ever showing it.

The window is created withdrawn (invisible) and show/hide/focus are switched off, so
nothing appears on screen and no keyboard focus is taken. Instead of typing, tests
call the same handlers the keyboard would, and pump tkinter's event loop by hand.
"""

import threading
import time

import pytest

from toby import core, ears, hud, overlay, theme
from toby.widgets import Chip


def pump(ov, seconds=0.0):
    """Process queued worker messages and let tkinter run its timers for a while."""
    end = time.time() + seconds
    while True:
        while not ov.inbox.empty():
            kind, *args = ov.inbox.get_nowait()
            getattr(ov, f"_on_{kind}")(*args)
        # not root.update(): on a slow PC the HUD's next frame is always due, so it would never return
        limit = time.time() + 0.25
        while ov.root.tk.dooneevent(2) and time.time() < limit:  # 2 = don't wait for new events
            pass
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
    monkeypatch.setattr(overlay.Overlay, "show", lambda self, focus=True: None)
    monkeypatch.setattr(overlay.Overlay, "hide", lambda self: setattr(self, "visible", False))
    monkeypatch.setattr(overlay.Overlay, "_focus", lambda self, ev=None: None)
    monkeypatch.setattr(overlay, "READ_FIRST", 0)  # these tests press Enter at once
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
    o.speak = lambda text, sorry=False, moment=False, called=False: o.spoken.append(text)
    yield o
    if o.pending_confirm:  # never leave a worker thread waiting forever
        o._answer_confirm(False)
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
        t = threading.Thread(target=lambda: result.setdefault("ok", ov.confirm("Toby wants to: x. Allow?")),  # noqa: B023
                             daemon=True)
        t.start()
        assert wait_until(ov, lambda: ov.pending_confirm is not None)
        assert "Toby wants to: x. Allow?" in texts(ov)
        buttons = ov.pending_confirm[2].winfo_children()
        assert len(buttons) == 2 and all(isinstance(b, Chip) for b in buttons)
        assert ov.subtitle.cget("text") == "Waiting for your OK"
        ov._on_enter() if answer else ov._on_escape()
        t.join(2)
        assert result["ok"] is answer
        assert ov.pending_confirm is None


def test_second_request_runs_alongside_the_first(ov, monkeypatch):
    release = threading.Event()
    seen = []

    def handle(text):
        seen.append(text)
        if text == "slow thing":
            release.wait(5)
        return f"{text} done", True

    monkeypatch.setattr(ov.assistant, "handle", handle)
    submit(ov, "slow thing")
    submit(ov, "check my calendar")
    assert wait_until(ov, lambda: "check my calendar done" in texts(ov))
    assert ov.busy and [t.status for t in ov.runner.tasks] == ["running", "done"]
    assert "Still working on 1 more" in ov.subtitle.cget("text")
    release.set()
    assert wait_until(ov, lambda: not ov.busy and ov.typing is None)
    assert sorted(seen) == ["check my calendar", "slow thing"]


def test_cancel_a_task(ov, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(ov.assistant, "handle", lambda text: (release.wait(5), ("late answer", True))[1])
    submit(ov, "slow thing")
    task = ov.runner.tasks[-1]
    ov.runner.cancel(task.id)
    release.set()
    assert wait_until(ov, lambda: not ov.busy)
    assert task.status == "cancelled" and "Cancelled: slow thing" in texts(ov)
    assert "late answer" not in texts(ov)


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


def test_welcome_state(ov):
    ov._welcome()
    assert ov.chips.winfo_manager() == "pack"  # suggestions visible
    assert ov.subtitle.cget("text") == overlay.READY_SUBTITLE
    assert ov.title.cget("text").startswith("Good ")
    submit(ov, "what time is it")
    assert ov.chips.winfo_manager() == ""  # suggestions hidden while working
    assert wait_until(ov, lambda: not ov.busy)
    ov._welcome()
    assert ov.chips.winfo_manager() == "pack" and texts(ov) == ""


def test_suggestion_chips_run_commands(ov):
    ov._run_suggestion("/settings")
    assert ov.settings_open
    ov._run_suggestion("how's my system")
    assert wait_until(ov, lambda: not ov.busy and ov.typing is None)
    assert "CPU" in texts(ov)


def test_footer_status(ov):
    ov._on_brain_status("warn", "no API key · run `toby setup`")
    assert "No AI key" in ov.brain_status["text"].cget("text")
    ov._on_brain_status("ok", "groq · x")
    assert ov.brain_status["text"].cget("text") == "AI connected"
    ov.cfg["voice"] = False
    ov._update_voice_status()
    assert ov.voice_status["text"].cget("text") == "Voice off"


def test_status_line_follows_the_work(ov):
    aid = ov.action_start("opening spotify")
    pump(ov)
    assert ov.subtitle.cget("text") == "Opening spotify…"
    ov.action_end(aid, True, "")
    ov._on_reply("Done.", True)
    assert ov.subtitle.cget("text") == overlay.READY_SUBTITLE


def test_placeholder_rotates(ov):
    first = ov.placeholder.cget("text")
    ov._rotate_example()
    assert ov.placeholder.cget("text") != first and ov.placeholder.cget("text").startswith("Try")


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


# ---- settings panel ---------------------------------------------------------------

def test_settings_open_and_close(ov):
    submit(ov, "/settings")
    assert ov.settings_open
    shown = texts(ov)
    assert "Voice" in shown and "Brain" in shown and "Daily tokens" in shown and "Groq key" in shown
    ov._on_escape()
    assert not ov.settings_open and ov.root.state() == "withdrawn"  # esc closed the panel, not the bar


def test_settings_change_and_persist(ov):
    from toby import config

    submit(ov, "/settings")
    ov._cycle_model(1)
    assert ov.assistant.brain.model == ov.cfg["model"] == "openai/gpt-oss-20b"
    ov._change_budget(1)
    ov._change_budget(-1)
    ov._change_budget(-1)
    assert ov.cfg["daily_token_budget"] == 125_000
    for _ in range(10):
        ov._change_budget(1)
    assert ov.cfg["daily_token_budget"] == ov.BUDGET_MAX
    ov._set_name("Ani")
    saved = config.load()
    assert saved["model"] == "openai/gpt-oss-20b" and saved["user_name"] == "Ani"
    assert saved["daily_token_budget"] == ov.BUDGET_MAX
    assert ov.settings_open  # panel redrawn, still open


def test_voice_settings(ov, monkeypatch):
    started = []
    monkeypatch.setattr(ov, "_start_voice", lambda: started.append(1))
    monkeypatch.setattr(ov, "_voice_names", lambda: ["Microsoft David Desktop", "Microsoft Zira Desktop"])
    ov.cfg["voice"] = True
    ov._show_settings()
    ov._cycle_voice(1)
    assert ov.cfg["voice_name"] == "Microsoft Zira Desktop"
    ov._change_rate(20)
    assert ov.cfg["voice_rate"] == 10
    ov._toggle_voice()
    assert ov.cfg["voice"] is False
    pump(ov, 0.1)
    assert len(started) == 2  # restarted for the voice change and the speed change, not for "off"


def test_stale_voice_is_discarded(ov):
    class FakeVoice:
        closed = False

        def close(self):
            self.closed = True

    old = FakeVoice()
    old.wanted = ("Old", 0)
    ov.cfg.update(voice=True, voice_name="New", voice_rate=0)
    ov._on_voice_ready(old)
    assert old.closed and ov.voice is None


def test_hotkey_choice_in_settings(ov, monkeypatch):
    posted = []
    monkeypatch.setattr(overlay.user32, "PostThreadMessageW", lambda *a: posted.append(a) or 1)
    ov.hotkey_thread_id = 1234
    ov._show_settings()
    assert "clashes with VS Code" in texts(ov)
    ov._cycle_hotkey(1)
    assert ov.cfg["hotkey"] == "ctrl+alt+space"
    assert posted == [(1234, overlay.WM_REREGISTER, 0, 0)]
    from toby import config

    assert config.load()["hotkey"] == "ctrl+alt+space"


def test_hotkey_taken_by_another_app(ov):
    ov.cfg["hotkey"] = "ctrl+space"
    ov._on_hotkey("ctrl+alt+space", False)
    assert "taken by another app" in texts(ov) and ov.hint.cget("text") == "ctrl+alt+space"


def test_saved_position_off_screen_is_ignored(ov, monkeypatch):
    from toby import overlay as o

    o.WINDOW_FILE.parent.mkdir(parents=True, exist_ok=True)
    o.WINDOW_FILE.write_text('{"x": 5000, "y": 300}')
    monkeypatch.setattr(o, "on_a_monitor", lambda x, y: x < 3000)
    ov._place()
    assert ov.x != 5000
    o.WINDOW_FILE.write_text('{"x": 100, "y": 300}')
    ov._place()
    assert (ov.x, ov.y) == (100, 300)


# ---- talking -------------------------------------------------------------------------

class FakeRecorder:
    def __init__(self, seconds=1.5, fail=None):
        self.recording, self.level, self._seconds, self.fail = False, 0.0, seconds, fail
        self.started = 0.0

    @property
    def seconds(self):
        return self._seconds if self.recording else 0.0

    def start(self, lender=None):
        self.lender = lender
        if self.fail:
            raise ears.EarsError(self.fail)
        self.recording, self.level = True, 0.6
        self.started += 1

    def so_far(self):
        return b"so far"

    def stop(self):
        self.recording, self.level = False, 0.0
        return ears.to_wav(b"\x00\x00" * int(self._seconds * ears.RATE))


@pytest.fixture
def talk(ov, monkeypatch):
    heard = {"text": "open spotify", "error": None}

    def fake_transcribe(cfg, wav):
        if heard["error"]:
            raise ears.EarsError(heard["error"])
        return heard["text"]

    monkeypatch.setattr(overlay.ears, "transcribe", fake_transcribe)
    ov.recorder = FakeRecorder()
    return heard


def test_hold_to_talk_runs_the_request(ov, talk, pc):
    ov._on_talk_start("hold")
    assert ov.bug_state == "listening" and "release to send" in ov.subtitle.cget("text")
    ov._draw_bug()
    ov._draw_scanner()  # level meter
    ov._on_talk_stop()
    assert wait_until(ov, lambda: not ov.busy and ov.typing is None)
    shown = texts(ov)
    assert "“open spotify”" in shown and "Opening Spotify." in shown
    assert ov.history[-1] == "open spotify"


def test_mic_button_toggles(ov, talk):
    ov._mic_clicked()
    assert ov.recorder.recording and "click the mic" in ov.subtitle.cget("text")
    ov._mic_clicked()
    assert not ov.recorder.recording
    assert wait_until(ov, lambda: not ov.busy)


def test_too_short_recording(ov, talk):
    ov.recorder = FakeRecorder(seconds=0.1)
    ov._on_talk_start("hold")
    ov._on_talk_stop()
    assert "Too short" in texts(ov) and not ov.busy


def test_nothing_heard(ov, talk):
    talk["text"] = ""
    ov._on_talk_start("hold")
    ov._on_talk_stop()
    assert wait_until(ov, lambda: not ov.busy)
    assert "didn't catch that" in texts(ov)


def test_transcription_error_is_shown_and_spoken(ov, talk):
    talk["error"] = "I can't reach Groq to understand speech."
    ov._on_talk_start("hold")
    ov._on_talk_stop()
    assert wait_until(ov, lambda: not ov.busy)
    assert "can't reach Groq" in texts(ov) and "can't reach Groq" in ov.spoken[-1]


def test_no_microphone_message(ov):
    ov.recorder = FakeRecorder(fail="I can't use a microphone.")
    ov._on_talk_start("hold")
    assert "microphone" in texts(ov) and not ov.recorder.recording


def test_escape_cancels_listening(ov, talk):
    ov._on_talk_start("click")
    ov._on_escape()
    assert not ov.recorder.recording and not ov.busy
    assert ov.subtitle.cget("text") == overlay.READY_SUBTITLE


def test_voice_input_can_be_turned_off(ov, talk):
    ov._toggle_voice_input()
    assert ov.cfg["voice_input"] is False
    ov._on_talk_start("hold")
    assert not ov.recorder.recording


def test_hud_command_opens_dashboard(ov, monkeypatch):
    from toby import hud

    opened = []
    monkeypatch.setattr(hud, "Hud", lambda root, cfg, ov=None: opened.append(ov) or type("H", (), {"alive": True, "closing": 0})())
    ov._slash("/hud")
    assert opened


# ---- the HUD as the main screen ------------------------------------------------------

@pytest.fixture
def hud_ov(ov, hidden_hud, monkeypatch):
    monkeypatch.setattr(hud, "alerts", lambda *now: [])  # not this PC's real battery and memory
    ov.cfg["main_screen"] = "hud"
    ov.open_hud()
    ov.hud.whole = 0.0  # on a slow PC the next frame may come so late that it only moves the core: the first one a test asks for is whole
    yield ov
    if ov.hud.alive:
        ov.hud._destroy()


def test_hud_typing_runs_through_the_bar(hud_ov, pc):
    h = hud_ov.hud
    assert h.ov is hud_ov and h.entry is not None
    h.entry.insert(0, "open spotify")
    h._on_enter()
    assert wait_until(hud_ov, lambda: not hud_ov.busy and hud_ov.typing is None)
    texts_seen = [r[2] for r in h.feed_rows()]
    assert "open spotify" in texts_seen and "Opening Spotify." in texts_seen
    assert any(r[0] == "open_app" for r in hud_ov.results)
    h._frame()  # conversation and the firefly carrying the result, drawn without errors
    assert any(c.title == "Opened Spotify" for c in h.cards.values())


def test_hud_mood_follows_toby(hud_ov):
    hud_ov._set_bug("thinking")
    assert hud_ov.hud.mood == "thinking"
    hud_ov.hud._frame()


def test_hud_confirm_with_enter_and_escape(hud_ov):
    done, box = threading.Event(), {}
    hud_ov._on_confirm("Toby wants to: shut down. Allow?", done, box)
    hud_ov.hud._frame()
    hud_ov.hud._on_escape()
    assert done.is_set() and box["ok"] is False and hud_ov.hud.alive  # Esc denied, HUD stays


def test_hotkey_toggles_the_hud(hud_ov):
    hud_ov.toggle()
    assert hud_ov.hud.closing  # closing
    hud_ov.hud._destroy()
    hud_ov.toggle()
    assert hud_ov.hud_open()


def test_main_screen_setting(ov):
    ov._toggle_main_screen()
    assert ov.cfg["main_screen"] == "bar"


def test_hud_task_roster_and_cancel(hud_ov, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(hud_ov.assistant, "handle", lambda text: (release.wait(5), ("ok", True))[1])
    hud_ov._submit("write my essay")
    h = hud_ov.hud
    h._frame()
    shown = [h.c.itemcget(i, "text") for i in h.c.find_withtag("live") if h.c.type(i) == "text"]
    assert "write my essay" in shown and hud.spaced("WORKING") in shown and "1/3" in shown
    assert any(a[1] == "YOU" and a[2] == "write my essay" for a in h.activity)  # logged
    h.close_card("task:1")  # × on the roster cancels it
    release.set()
    assert wait_until(hud_ov, lambda: not hud_ov.busy)
    h._frame()
    shown = [h.c.itemcget(i, "text") for i in h.c.find_withtag("live") if h.c.type(i) == "text"]
    assert hud_ov.runner.tasks[0].status == "cancelled" and hud.spaced("CANCELLED") in shown


def test_hud_approve_and_deny_buttons(hud_ov):
    answers = {}

    def ask(name):
        answers[name] = hud_ov.confirm(f"Toby wants to: {name}. Allow?")

    first = threading.Thread(target=ask, args=("shut down",), daemon=True)
    first.start()
    assert wait_until(hud_ov, lambda: hud_ov.pending_confirm)
    second = threading.Thread(target=ask, args=("empty the bin",), daemon=True)
    second.start()
    assert wait_until(hud_ov, lambda: len(hud_ov.confirm_waiting) == 2)
    h = hud_ov.hud
    h._frame()
    assert h.c.find_withtag("ask_0_APPROVE") and h.c.find_withtag("ask_1_DENY")  # a row each
    assert [text for _, _, text in h.ask_rows] == ["Shut down", "Empty the bin"]
    h._answer_row(1, False)  # deny the second before its turn
    h._answer_row(0, True)
    first.join(2)
    second.join(2)
    assert answers == {"shut down": True, "empty the bin": False}
    assert not hud_ov.pending_confirm and not hud_ov.confirm_waiting
    assert any(fx[0] == "gone" for fx in h.fx)  # the rows slide away


def test_roll_call(hud_ov):
    h = hud_ov.hud
    h.online = True
    h._frame()
    cx, cy, R = h.core_at
    h._on_click(type("E", (), {"x": cx, "y": cy})())
    assert h.roll and h.activity[0][1] == "ROLL"
    h._frame()
    shown = [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    assert hud.spaced("ROLL CALL") in shown



def test_scramble_settles():
    h = type("H", (), {"scrambles": {}, "still": False})()
    first = hud.Hud.scramble(h, "k", "OPEN APP")
    assert len(first) == 8 and first[4] == " "
    h.scrambles["k"] = ("OPEN APP", 0)
    assert hud.Hud.scramble(h, "k", "OPEN APP") == "OPEN APP"


def test_personal_colors(hud_ov):
    h = hud_ov.hud
    hud_ov._set_color("amber")
    h._frame()
    assert theme.ACCENT == theme.PALETTES["amber"][0] and hud_ov.cfg["hud_palette"] == "amber"
    hud_ov._set_color("custom", "#ff00aa")
    h._frame()
    assert theme.ACCENT == "#ff00aa" and hud_ov.cfg["hud_accent"] == "#ff00aa"
    hud_ov._show_settings()
    assert "● custom" in texts(hud_ov) and "mono" in texts(hud_ov)
    assert hud_ov.outline.color == hud_ov.entry.cget("insertbackground") == "#ff00aa"  # the bar follows at once
    theme.use_palette("cyan")


def test_settings_open_on_top_of_the_hud(hud_ov, monkeypatch):
    seen = []
    monkeypatch.setattr(hud_ov, "_appear", lambda: seen.append("bar"))
    hud_ov.hud.entry.insert(0, "/settings")
    hud_ov.hud._on_enter()
    assert seen == ["bar"] and hud_ov.settings_open and "Colors" in texts(hud_ov)


def test_mini_mode(hud_ov, monkeypatch):
    monkeypatch.setattr(hud_ov.assistant, "handle", lambda text: ("Calendar is clear.", True))
    hud_ov._submit("check my calendar")
    assert wait_until(hud_ov, lambda: not hud_ov.busy)
    h = hud_ov.hud
    # Real borderless/fullscreen switches rebuild the native window, and a later Tk
    # window in the same process can then crash; the test checks Toby's side only.
    for wm in ("overrideredirect", "attributes", "geometry"):
        monkeypatch.setattr(h.win, wm, lambda *a, **k: None)
    h.toggle_mini()
    assert h.mini
    h._pointer(True)  # the tasks show while you hover
    h._frame()
    shown = [h.c.itemcget(i, "text") for i in h.c.find_withtag("live") if h.c.type(i) == "text"]
    assert "check my calendar" in shown and "Calendar is clear." in shown
    h.toggle_mini()
    assert not h.mini
    h._frame()


def test_related_memories_become_recall_cards(hud_ov, monkeypatch):
    from toby import memory

    monkeypatch.setattr(memory, "RELATED_MIN", 0.1)
    memory.remember("my physics exam is on friday")
    monkeypatch.setattr(hud_ov.assistant, "handle", lambda text: ("Friday.", True))
    hud_ov._submit("when is my physics exam")
    assert wait_until(hud_ov, lambda: hud_ov.related and not hud_ov.busy)
    hud_ov.hud._frame()
    cards = [c for c in hud_ov.hud.cards.values() if c.kind == "recall"]
    assert cards and cards[0].title == "You told me" and "physics exam" in cards[0].lines[0]


@pytest.mark.parametrize("page", ["overview", "skills", "approvals", "tasks", "schedule", "usage", "connections", "log"])
def test_every_hud_page_draws(hud_ov, monkeypatch, page):
    release = threading.Event()
    monkeypatch.setattr(hud_ov.assistant, "handle", lambda text: (release.wait(5), ("ok", True))[1])
    hud_ov.cfg["hud_after_open"] = "full"  # stay full screen for this test
    hud_ov._submit("write my essay")
    hud_ov.results.append(("open_app", {"name": "notepad"}, "opened"))
    hud_ov.result_times.append(time.time())
    h = hud_ov.hud
    h.set_page(page)
    h._frame()
    shown = [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    assert hud.spaced(dict(hud.PAGE_TITLES)[page]) in shown  # its tab, lit
    if page in ("tasks", "overview"):
        assert "write my essay" in shown
    if page == "skills":
        assert hud.spaced("OPEN APP") in shown and hud.spaced("HOW TOBY IS WIRED") in shown
    release.set()
    assert wait_until(hud_ov, lambda: not hud_ov.busy)


def test_the_usage_page_shows_how_many_requests_are_left_today(hud_ov, monkeypatch):
    h = hud_ov.hud
    monkeypatch.setattr(h, "usage", {"tokens": 900, "calls": 3, "models": {
        "openai/gpt-oss-120b": {"in": 500, "out": 100, "calls": 2, "left": 12, "limit": 100}, "qwen/qwen3.8-27b": {"in": 200, "out": 100, "calls": 1}}})
    h.set_page("usage")
    h._frame()
    shown = {h.c.itemcget(i, "text"): h.c.itemcget(i, "fill") for i in h.c.find_all() if h.c.type(i) == "text"}
    assert shown["12 of 100"] == hud.AMBER and "–" in shown  # few left; and one that didn't say yet


def test_tasks_page_shows_coding_agents_in_pro_mode(hud_ov, monkeypatch):
    from toby import coding

    state = {"branch": "toby/dark-mode-1", "path": "p", "brief": "colors", "commit": "Add colors", "commits": 2,
             "active": time.time(), "gone": False}
    monkeypatch.setattr(coding, "states", lambda: [state])
    h = hud_ov.hud

    def shown():
        h._frame()
        return [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]

    h.set_page("tasks")
    assert "toby/dark-mode-1" not in shown()
    hud_ov._toggle_pro()
    texts = shown()
    assert "toby/dark-mode-1" in texts and hud.spaced("BUSY") in texts and "2 commits, last: Add colors" in texts


def test_a_rule_runs_quietly_and_the_tasks_page_pauses_it(hud_ov, monkeypatch):
    from toby import automations, buddy

    rule = {"id": "r1", "trigger": "time", "value": "09:00", "steps": [{"tool": "open_web", "args": {"query": "lofi"}}],
            "does": "lofi", "paused": False}
    automations._save([rule])
    said, results = [], iter(["opened", "error: no browser"])
    monkeypatch.setattr(buddy, "notify", lambda text, kind, asked: said.append(text))
    monkeypatch.setattr(hud_ov.assistant, "run_tool", lambda name, args: next(results))
    for _ in range(2):
        hud_ov._on_automation(rule)
        assert wait_until(hud_ov, lambda: not hud_ov.busy and not hud_ov.runner.active())
    assert wait_until(hud_ov, lambda: said) and said == ["My rule “every day at 09:00” stopped: no browser"]

    h = hud_ov.hud
    clicks = {}
    monkeypatch.setattr(h, "_clickable", clicks.__setitem__)
    h.set_page("tasks")
    h._frame()
    texts = [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    assert "every day at 09:00: lofi" in texts and hud.spaced("PAUSE") in texts
    clicks["rule_pause:r1"]()
    assert automations.rules()[0]["paused"]
    clicks["rule_delete:r1"]()
    assert automations.rules() == []
    assert buddy.undo()[1] and automations.rules()[0]["paused"]  # back as it was


def test_connections_page_connects_and_disconnects(hud_ov, monkeypatch, vault):
    import json

    from toby import connectors
    from toby.connectors import company, gmail

    main, answered, said = threading.current_thread(), threading.Event(), []
    hud_ov.cfg["hud_after_open"] = "full"
    monkeypatch.setattr(hud_ov, "notify", said.append)

    def sign_in(self, c):
        assert threading.current_thread() is not main  # waiting for the browser must not freeze the screen
        answered.wait(5)
        vault["toby", c.name] = json.dumps({"refresh_token": "r", "scopes": [gmail.READ]})
        return [gmail.READ]

    monkeypatch.setattr(company.Company, "sign_in", sign_in)
    monkeypatch.setattr(company.Company, "sign_out", lambda self, c, others: vault.pop(("toby", c.name)) and "")
    h = hud_ov.hud
    h.set_page("connections")

    def shown():
        h._frame()
        return [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]

    assert shown().count(hud.spaced("CONNECT")) == len(connectors.every()) and hud.spaced("ON") not in shown()
    from toby import hud_pages

    hud_pages.change_connection(h, "gmail", True)
    hud_pages.change_connection(h, "calendar", True)  # one at a time: ignored
    assert hud.spaced("WAITING") in shown() and hud.spaced("CONNECT") not in shown()
    answered.set()
    assert wait_until(hud_ov, lambda: not h.connecting)
    texts = shown()
    assert hud.spaced("ON") in texts and hud.spaced("DISCONNECT") in texts
    assert connectors.granted("gmail") == [gmail.READ] and not connectors.granted("calendar")
    assert said and "Gmail is connected" in said[0]
    hud_pages.change_connection(h, "gmail", False)
    assert wait_until(hud_ov, lambda: not h.connecting)
    assert hud.spaced("ON") not in shown()


@pytest.mark.parametrize("width, height", [(1920, 1080), (1536, 864)])
def test_every_service_fits_on_the_connections_page(hud_ov, width, height):
    h = hud_ov.hud
    h.set_page("connections")
    drawn(h, width, height)
    texts = [(h.c.itemcget(i, "text"), h.c.bbox(i)) for i in h.c.find_all() if h.c.type(i) == "text"]
    for name, (x1, y1, x2, y2) in h.pbox.items():
        low = max(b[3] for t, b in texts if x1 <= b[0] < x2 and y1 <= b[1] < y2 and t != hud.spaced("CONNECT"))
        assert low <= (y2 if name == "safety" else y2 - 43), (name, low, y2)  # the button is there


def test_connecting_without_a_google_app_says_what_to_do(hud_ov):
    from toby import hud_pages

    h = hud_ov.hud
    h.set_page("connections")
    h._frame()
    hud_pages.change_connection(h, "gmail", True)
    assert wait_until(hud_ov, lambda: not h.connecting)
    assert "toby connect gmail" in h.connect_note and not h.mini


@pytest.mark.parametrize("width, height", [(1920, 1080), (1536, 864)])
def test_hud_tabs_fit_in_the_header(hud_ov, width, height):
    h = hud_ov.hud
    drawn(h, width, height)
    boxes = [h.c.bbox(f"tab_{page}") for page in hud.PAGE_KEYS]
    assert all(a[2] <= b[0] + 2 for a, b in zip(boxes, boxes[1:])), boxes  # Tk's boxes are a pixel wider on each side


def drawn(h, width=1920, height=1080):
    """Draw the full-screen HUD at that size, and return its texts as {text: box}."""
    h.c.delete("all")
    h.size = (width, height, False, h.page)
    h._static(width, height)
    h._live(width, height, 1.0, 0.0)
    return {h.c.itemcget(i, "text").replace("\u200a", ""): h.c.bbox(i) for i in h.c.find_all() if h.c.type(i) == "text"}


SCREENS = [(1280, 720), (1366, 768), (1440, 900), (1536, 864), (1920, 1080), (2560, 1440)]


def crowded(h, box) -> list[str]:
    """The texts in that box that touch each other or its edge."""
    x1, y1, x2, y2 = box
    texts = [(h.c.itemcget(i, "text").replace("\u200a", ""), h.c.bbox(i)) for i in h.c.find_all() if h.c.type(i) == "text"]
    texts = [(t, b) for t, b in texts if t and x1 < (b[0] + b[2]) / 2 < x2 and y1 < (b[1] + b[3]) / 2 < y2]
    texts = [(t, (a, b + (d - b) * 0.2, c, d - (d - b) * 0.2)) for t, (a, b, c, d) in texts]  # a line's empty top and bottom
    bad = [t for t, b in texts if b[0] < x1 + 6 or b[2] > x2 - 6 or b[1] < y1 + 6 or b[3] > y2 - 6]
    for n, (t, a) in enumerate(texts):
        bad += [f"{t} / {u}" for u, b in texts[n + 1:] if min(a[2], b[2]) - max(a[0], b[0]) > 1 and min(a[3], b[3]) > max(a[1], b[1])]
    return bad


@pytest.mark.parametrize("size", SCREENS)
def test_nothing_touches_in_the_side_panels(hud_ov, monkeypatch, size):
    h = hud_ov.hud
    monkeypatch.setattr(h, "usage", {"tokens": 148_200, "audio_seconds": 1790.0, "calls": 1240})
    h.shown.update(cpu=100, mem=100)
    h.cards["media"] = hud.Card("media", "media", "Now playing", ["A song with quite a long name, by a band with a long name too"])
    for n in range(6):
        h.cards[f"t{n}"] = hud.Card(f"t{n}", "timer", "Call the landlord about the kitchen", ends=time.time() + 5000 + n)
        h.log("CALENDAR", "Added the dentist on Tuesday at 10:00")
    L = h._layout(*size)
    for alerts in (0, 2):
        for n in range(alerts):
            h.cards[f"alert:{n}"] = hud.Card(f"alert:{n}", "alert", "Your disk is almost full", ["4 GB left."])
        shown = drawn(h, *size)
        assert "NEXT UP" in shown and "BATTERY" in shown and "MODEL" in shown and "CALENDAR" in shown
        for box in (*L["left"], L["right"][0], L["right"][2]):
            assert not crowded(h, box), size


def test_the_ask_box_says_what_it_is_for_and_asks_only_what_you_typed(hud_ov, monkeypatch):
    h, clicks, sent = hud_ov.hud, {}, []
    monkeypatch.setattr(h, "_clickable", lambda tag, action: clicks.__setitem__(tag, action))
    monkeypatch.setattr(h, "_on_enter", lambda: sent.append(h.entry.get()))
    monkeypatch.setattr(h, "_lively", lambda now: False)  # nothing happens: the hint still goes with your first letter
    h.bound.clear()
    drawn(h)
    h._frame()
    assert h.hint.winfo_manager() and h.entry.get() == ""  # the hint is no text of yours
    ask = next(action for tag, action in clicks.items() if tag.startswith("btn_ASK"))
    ask()
    assert not sent  # an empty box would answer the question that waits for your OK
    h.entry.insert(0, "open spotify")
    h._frame()
    assert not h.hint.winfo_manager()
    ask()
    assert sent == ["open spotify"]


@pytest.mark.parametrize("size", SCREENS)
def test_a_question_shows_all_of_it_and_a_yes_takes_a_second(hud_ov, monkeypatch, size):
    from toby import tools
    from toby.connectors import gmail

    monkeypatch.setitem(tools.TOOLS, "gmail_send", gmail.CONNECTOR.tools["gmail_send"])
    h, now = hud_ov.hud, time.time()
    entry = {"question": "Toby wants to: send a mail to Sam. Allow?", "asked": now, "shown": True, "tool": "gmail_send",
             "args": {"to": "sam@example.com", "subject": "Friday?", "body": "Hi Sam, does 14:00 work for you?"}}
    hud_ov.confirm_waiting = [entry]
    shown = drawn(h, *size)
    assert {"sam@example.com", "Friday?", "Hi Sam, does 14:00 work for you?", "REVIEW"} <= set(shown) and "APPROVE" not in shown
    h.c.delete("open_approvals")  # the panel's usual title, which is painted over
    assert not crowded(h, h._layout(*size)["bottom"])
    h.ask_seen = (entry, now - 1.1)
    assert "APPROVE" in drawn(h, *size)
    entry = {**entry, "args": {**entry["args"], "body": "One more line. " * 200}}  # too long to read here
    hud_ov.confirm_waiting, h.ask_seen = [entry], (entry, now - 5)
    assert "APPROVE" not in drawn(h, *size)
    h.c.delete("open_approvals")
    assert not crowded(h, h._layout(*size)["bottom"])
    hud_ov.confirm_waiting = []


@pytest.mark.parametrize("page", [p for p in hud.PAGE_KEYS if p != "overview"])
def test_nothing_touches_on_the_other_pages(hud_ov, monkeypatch, page):
    from toby import memory

    h, now = hud_ov.hud, time.time()
    hud_ov.cfg["hud_after_open"] = "full"
    monkeypatch.setattr(h, "usage", {"tokens": 148_200, "audio_seconds": 1790.0, "calls": 1240})
    monkeypatch.setattr(hud_ov.runner, "tasks", [task(1, "Summarise this week's mail"), task(2, "Tidy up", "waiting"), task(3, "A list of films", "queued")])
    hud_ov.results.extend(("open_app", {"name": "notepad"}, "Opened Notepad and put it on the left side of the screen") for _ in range(9))
    hud_ov.result_times.extend(now - n for n in range(9))
    hud_ov.confirm_waiting = [{"question": "Toby wants to: close Spotify. Allow?", "asked": now, "shown": True, "tool": "close_app",
                               "task": "Tidy up all the windows", "args": {"name": "spotify"}}]
    hud_ov.decisions.append({"question": "Close Spotify", "tool": "close_app", "asked": now - 5, "answered": now, "ok": True, "args": {}})
    for n in range(3):
        h.cards[f"t{n}"] = hud.Card(f"t{n}", "timer", "Call the landlord", ends=now + 5000 + n, total=6000)
        memory.remember(f"fact number {n} about the kitchen")
    h.page = page
    for size in ((1280, 720), (1536, 864), (1920, 1080)):
        shown = drawn(h, *size)
        for name, box in h.pbox.items():
            assert not crowded(h, box), (size, name)
        L, middles = h._layout(*size), {t: ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for t, b in shown.items()}
        end = max(b[3] for b in h.pbox.values())
        assert not crowded(h, (0, 0, *size))
        assert not [t for t, (x, y) in middles.items() if t.strip() and L["y0"] < y < end and not any(
            a < x < c and b < y < d for a, b, c, d in h.pbox.values())], size  # nothing between the panels
    hud_ov.confirm_waiting = []


def test_what_toby_offers_takes_the_place_of_the_greeting(hud_ov, monkeypatch):
    h = hud_ov.hud
    monkeypatch.setattr(hud.voice, "late", lambda cfg: True)
    assert any(t.startswith("I speak softly until") for t in drawn(h))
    h.cards["alert:disk"] = hud.Card("alert:disk", "alert", "Your disk is almost full", ["4 GB left. " * 30], ttl=None)  # cut to two lines
    for page in ("overview", "tasks"):
        h.page = page
        shown = drawn(h)
        L, [text] = h._layout(1920, 1080), [t for t in shown if t.startswith("Your disk is almost full. 4 GB")]
        assert "NOT NOW" in shown and L["head"] < shown[text][1] and shown[text][3] < L["top"]
        assert L["bottom"][0] < shown[text][0] and shown[text][2] < shown["NOT NOW"][0]
        assert not any(t.startswith("Good night") for t in shown)
    h._strip_click("NOT NOW")
    assert not h.strip()


def test_the_header_is_one_row(hud_ov):
    h, now = hud_ov.hud, core.tasks.Task
    shown = drawn(h)
    frame, head = h._layout(1920, 1080)["frame"], h._layout(1920, 1080)["head"]
    row = {t: b for t, b in shown.items() if b[1] >= frame[1] and b[3] <= head}
    assert {"TOBY", "Ready", "SKILLS", time.strftime("%H:%M")} <= set(row)
    assert max(b[1] + b[3] for b in row.values()) - min(b[1] + b[3] for b in row.values()) <= 6  # all on one line
    assert shown[time.strftime("%a %d %b %Y").upper()][1] > 1000  # the date is in the footer
    a, b = now(1, "one"), now(2, "two")
    a.status, b.status = "running", "waiting"
    assert h.status([a, b]) == "1 running" and h.status([b]) == "Waiting for you"
    h.ov = None
    assert h.status([]) == "Asleep"
    h.ov = hud_ov


@pytest.mark.parametrize("presenting", [False, True])
@pytest.mark.parametrize("size", [(1280, 720), (1366, 768), (1536, 864), (1920, 1080), (2560, 1440), (3440, 1440)])
def test_the_fullest_header_still_fits_on_one_row(hud_ov, monkeypatch, size, presenting):
    h = hud_ov.hud
    hud_ov.cfg["presenting"] = presenting
    monkeypatch.setattr(hud_ov.runner, "tasks", [
        *(task(n, "t") for n in range(3)), task(4, "t", "queued"), task(5, "t", "queued"), task(6, "t", "paused")])
    hud_ov.wake = type("Wake", (), {"phrase": "Hey Jarvis", "close": lambda self: None})()
    hud_ov.confirm_waiting = [{"question": "Run X?", "asked": time.time()}]
    drawn(h, *size)
    L = h._layout(*size)
    (x1, y1, x2, _), head = L["frame"], L["head"]
    row = sorted((box, h.c.itemcget(i, "text").replace("\u200a", "")) for i in h.c.find_all()
                 if h.c.type(i) == "text" and (box := h.c.bbox(i)) and y1 < (box[1] + box[3]) / 2 < head)
    words = [t for _, t in row]
    assert words[0] == "TOBY" and words[1].startswith("3 running · 2") and words[2:12] == [t for _, t in hud.PAGE_TITLES]
    assert words[12:-3] == ["● Presenting: end"] * presenting + ["Go private"]
    assert words[-3] == "1 needs you" and words[-2].startswith("Mic on")
    assert all(a[2] < b[0] for (a, _), (b, _) in zip(row, row[1:])), row
    assert x1 < row[0][0][0] and row[-1][0][2] < x2
    hud_ov.wake, hud_ov.confirm_waiting = None, []


def test_the_chips_in_the_header(hud_ov, monkeypatch):
    h, clicks = hud_ov.hud, {}
    monkeypatch.setattr(h, "_clickable", lambda tag, action: clicks.__setitem__(tag, action))
    h.bound.clear()  # the first frame has connected them already
    shown = drawn(h)
    assert "Mic ready" in shown and not any("need" in t for t in shown)
    clicks["chip_mic"]()
    assert "Mic off" in drawn(h) and not hud_ov.settings_open
    clicks["chip_mic"]()
    with monkeypatch.context() as m:
        m.setattr(hud_ov, "recorder", type("Open", (), {"recording": True, "level": 0.0})())
        assert "Mic on" in drawn(h)
    hud_ov.confirm_waiting = [{"question": "Run X?", "asked": time.time()}]
    assert "1 needs you" in drawn(h)
    clicks["chip_need"]()
    assert h.page == "approvals"
    hud_ov.confirm_waiting = []


def test_alerts_come_and_go_under_the_header(hud_ov, monkeypatch):
    h, now = hud_ov.hud, [("battery", "Battery at 15%", "Plug in soon.")]
    monkeypatch.setattr(hud, "alerts", lambda *pc: now)
    assert h.strip() is None
    h._sample()
    assert "Battery at 15%. Plug in soon." in drawn(h)
    h._strip_click("NOT NOW")
    h._sample()
    assert h.strip() is None and "Battery at 15%" in " ".join(drawn(h))  # still in PC pulse
    now.append(("offline", "You're offline", "The AI needs internet."))
    h._sample()
    assert h.strip()[0].startswith("You're offline")
    battery = now.pop(0)
    h._sample()
    h.cards.pop("alert:battery")  # it has faded
    now[:] = [battery]
    h._sample()
    assert h.strip()[0].startswith("Battery")  # it came back, so it says so again


def task(n, text, status="running", finished=0.0):
    t = core.tasks.Task(n, text)
    t.status, t.started, t.finished = status, time.time() - 60, finished and time.time() - finished
    return t


def test_task_cards_come_and_go(hud_ov, monkeypatch):
    h, tasks = hud_ov.hud, []
    monkeypatch.setattr(hud_ov.runner, "tasks", tasks)

    def cards():
        drawn(h)
        return h.card_slots

    def wires(side):
        return h.c.itemcget(h.c.find_withtag(f"wires_{side}")[0], "state")

    assert cards() == {} and wires("left") == "normal"
    core_before = h.core_at
    tasks += [task(1, "sum up my mail"), core.tasks.Task(2, "waits in the queue")]
    assert cards() == {1: 0} and wires("left") == "hidden" and wires("right") == "normal"
    tasks += [task(3, "sort the photos", "waiting"), task(4, "find a free slot")]
    assert cards() == {1: 0, 3: 1, 4: 2} and h.core_at == core_before
    tasks[0].status, tasks[0].finished = "done", time.time()
    assert cards() == {1: 0, 3: 1, 4: 2}  # it stays a moment, and the others stay where they are
    tasks.append(task(5, "one more"))
    assert cards() == {5: 0, 3: 1, 4: 2}  # a running task needs the place more
    for old in (tasks[0], tasks[-1]):
        old.status, old.finished = "failed", time.time() - hud.TASK_SECONDS - 1
    assert cards() == {3: 1, 4: 2}


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080), (2560, 1440)])
def test_the_words_stay_inside_their_card(hud_ov, monkeypatch, size):
    h = hud_ov.hud
    monkeypatch.setattr(hud_ov.runner, "tasks", [
        task(1, "find every invoice from the last three months and put the totals in one sheet"), task(2, "tidy", "waiting")])
    drawn(h, *size)
    places = h.card_places(h._layout(*size), h.card_slots.values())
    assert len(places) == 2
    for x1, y1, x2, y2 in places.values():
        inside = [h.c.bbox(i) for i in h.c.find_overlapping(x1 + 2, y1 + 2, x2 - 2, y2 - 2) if h.c.type(i) == "text"]
        assert len(inside) >= 2 and all(x1 < b[0] and b[2] < x2 and y1 < b[1] and b[3] < y2 for b in inside)


def test_a_small_screen_keeps_the_labels_around_the_core(hud_ov, monkeypatch):
    h = hud_ov.hud
    monkeypatch.setattr(hud_ov.runner, "tasks", [task(1, "tidy")])
    assert "#1 WORKING" in drawn(h, 1024, 768) and not h.carded
    assert h.c.itemcget(h.c.find_withtag("wires_left")[0], "state") == "normal"
    assert "#1 WORKING" in drawn(h) and h.carded  # there the card says it


def test_no_task_card_while_you_share_your_screen(hud_ov, monkeypatch):
    monkeypatch.setattr(hud_ov.runner, "tasks", [task(1, "sum up my mail")])
    assert any(t.startswith("sum up") for t in drawn(hud_ov.hud))
    monkeypatch.setattr(hud.shield, "on", lambda cfg: True)
    assert not any("mail" in t for t in drawn(hud_ov.hud)) and hud_ov.hud.card_slots == {}


def test_approvals_page_queues_and_records_decisions(hud_ov, monkeypatch):
    from toby import config

    task = core.tasks.Task(1, "tidy my pc")
    task.asking = ("run_command", {"command": "Remove-Item junk"})
    monkeypatch.setattr(core.tasks, "current", lambda: task)
    box = {}
    worker = threading.Thread(target=lambda: box.setdefault("ok", hud_ov.confirm("Toby wants to: run X. Allow?")), daemon=True)
    worker.start()
    assert wait_until(hud_ov, lambda: hud_ov.pending_confirm)
    h = hud_ov.hud
    h.set_page("approvals")
    h._frame()
    shown = [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    assert "Run X" in shown and "Remove-Item junk" in shown
    approve = [t for t in h.bound if t.startswith("btn_APPROVE")]
    assert approve  # a live Approve button
    hud_ov._answer_confirm(True)
    worker.join(2)
    assert box["ok"] is True and not hud_ov.confirm_waiting
    saved = config.decisions()[-1]
    assert saved["ok"] and saved["tool"] == "run_command" and saved["task"] == "tidy my pc"


def stub_window_manager(h, monkeypatch):
    for wm in ("overrideredirect", "attributes", "geometry"):
        monkeypatch.setattr(h.win, wm, lambda *a, **k: None)


def test_toby_steps_aside_after_opening_something(hud_ov, monkeypatch):
    h = hud_ov.hud
    stub_window_manager(h, monkeypatch)
    focused = []
    monkeypatch.setattr(h, "focus", lambda: focused.append(1))
    hud_ov._on_result("open_app", {"name": "mail"}, "opened Mail")
    h._frame()
    assert h.mini and not focused  # shrank to the corner; the new app keeps the keyboard
    shown = [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    assert hud.spaced("TOBY") in shown and h.entry.winfo_manager()  # the box has its own input


def test_after_open_setting(hud_ov, monkeypatch):
    h = hud_ov.hud
    stub_window_manager(h, monkeypatch)
    hud_ov.cfg["hud_after_open"] = "full"
    hud_ov._on_result("open_web", {"url": "gmail.com"}, "opened")
    h._frame()
    assert not h.mini and not h.closing
    hud_ov.cfg["hud_after_open"] = "hide"
    hud_ov._on_result("open_web", {"url": "gmail.com"}, "opened")
    h._frame()
    assert h.closing
    hud_ov._cycle_after_open()
    assert hud_ov.cfg["hud_after_open"] == "corner"


def test_write_actions_setting(hud_ov):
    from toby import config

    assert config.DEFAULTS["write_actions"] == "auto"  # changes just run, unless you choose otherwise
    hud_ov.cfg["write_actions"] = "auto"
    hud_ov._toggle_write_actions()
    assert config.load()["write_actions"] == "ask"
    hud_ov._toggle_write_actions()
    assert config.load()["write_actions"] == "auto"


def test_settings_shows_who_gets_messages_at_once_and_ends_it(hud_ov):
    from toby import config, tools

    mom, boss = {"app": "WhatsApp", "to": "Mom"}, {"app": "Signal", "to": "Boss " + "x" * 60}
    hud_ov.cfg.update(write_actions="auto", send_at_once=[mom, boss])
    hud_ov._show_settings()
    assert "Mom, WhatsApp  ✕" in texts(hud_ov) and "after 3 seconds" in texts(hud_ov)
    hud_ov.root.update_idletasks()
    assert not [r for r in hud_ov.feed.winfo_children() if r.winfo_reqwidth() > hud_ov.width]  # nothing is cut off
    hud_ov.cfg["allowed"] = ["run_command: ipconfig"]
    hud_ov._forget_allowed()
    assert config.load()["allowed"] == []
    hud_ov._ask_before_messages(mom)
    assert config.load()["send_at_once"] == [boss]
    hud_ov._ask_before_messages(boss)
    assert not tools.may_send_yours(hud_ov.cfg) and "Toby asks before each one" in texts(hud_ov)


@pytest.mark.parametrize("before, told", [({}, 1), ({"write_actions": "ask"}, 0), ({"ask_messages": True}, 0),
                                          ({"permissions": {"message_contact": "ask"}}, 0), ({"new": True}, 0)])
def test_the_update_tells_once_that_messages_ask_now(hud_ov, monkeypatch, before, told):
    from toby import buddy, config

    said = []
    monkeypatch.setattr(buddy, "notify", lambda text, *a, **k: said.append(text))
    monkeypatch.setattr(buddy, "actions", lambda: [] if "new" in before else [{}])
    hud_ov.cfg.update({"write_actions": "auto", **before})
    for _ in range(2):
        hud_ov._tell_messages_ask()
    assert len(said) == told and config.load()["told_messages_ask"] and not config.load()["send_at_once"]


def test_a_note_from_your_phone_says_where_it_came_from(hud_ov, monkeypatch):
    seen = []
    monkeypatch.setattr(hud_ov.runner, "submit", lambda text, spoken=False, **k: seen.append(k))
    hud_ov._on_handoff("message Mom on WhatsApp that I'll be late")
    assert seen == [{"afar": True, "sees": True}]  # the answer stays at the PC, so it may use your memory


def test_hotkey_brings_toby_back_as_it_was(hud_ov, monkeypatch):
    stub_window_manager(hud_ov.hud, monkeypatch)
    hud_ov.hud.toggle_mini()
    hud_ov.toggle()  # tap: hide
    hud_ov.hud._destroy()
    monkeypatch.setattr(hud.Hud, "toggle_mini", lambda self: setattr(self, "mini", not self.mini))
    hud_ov.toggle()  # tap again: back in the corner, not full screen
    assert hud_ov.hud_open() and hud_ov.hud.mini


def test_corner_box_asks_for_approval(hud_ov, monkeypatch):
    h = hud_ov.hud
    stub_window_manager(h, monkeypatch)
    h.toggle_mini()
    done, box = threading.Event(), {}
    hud_ov._on_confirm("Toby wants to: shut down. Allow?", done, box)
    h._frame()
    assert [t for t in h.bound if t.startswith("btn_APPROVE")]
    hud_ov._answer_confirm(False)
    assert done.is_set() and box["ok"] is False


def test_ask_panel_queue_lanes(hud_ov, monkeypatch):
    release = threading.Event()
    monkeypatch.setattr(hud_ov.assistant, "handle", lambda text: ("Done quick.", True) if text == "quick" else
                        (core.tasks.need_ai(), release.wait(5), ("ok", True))[2])
    monkeypatch.setattr(core.tasks, "MAX_PARALLEL", 1)
    hud_ov._submit("quick")
    assert wait_until(hud_ov, lambda: not hud_ov.busy)
    hud_ov._submit("write my essay")
    hud_ov._submit("check my calendar")
    h = hud_ov.hud
    h._frame()
    shown = [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    for lane in ("EXECUTING", "IN QUEUE", "READY"):
        assert hud.spaced(lane) in shown
    assert "write my essay" in shown and "check my calendar" in shown and hud.spaced("NEXT") in shown
    assert any(t.startswith("quick: Done quick") for t in shown)
    release.set()
    assert wait_until(hud_ov, lambda: not hud_ov.busy)


def test_tasks_page_lists_watches_and_stops_them(hud_ov):
    h = hud_ov.hud
    w = core.tasks.watches.add("mail from sam", lambda: None, 60, print)
    h.set_page("tasks")
    h._frame()
    assert hud.spaced("WATCHING") in [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    assert h.c.tag_bind(f"x_watch:{w.id}")
    assert h.c.find_withtag(f"x_watch:{w.id}")
    core.tasks.watches.cancel(w.id)
    h._frame()
    assert not h.c.find_withtag(f"x_watch:{w.id}")


def test_permissions_panel_lists_accounts_and_links_to_connections(hud_ov, vault):
    import json

    from toby import connectors
    from toby.connectors import calendar, gmail

    for c in (gmail.CONNECTOR, calendar.CONNECTOR):
        vault["toby", c.name] = json.dumps({"refresh_token": "r", "scopes": list(c.scopes)})
    connectors.refresh()
    h = hud_ov.hud
    h.set_page("approvals")
    h._frame()
    assert "Gmail send" in [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    assert not h.c.find_withtag("perm_gmail_send_auto") and h.c.find_withtag("perm_calendar_add_auto")
    link, reset = h.c.bbox("to_connections"), h.c.bbox(next(t for t in h.bound if t.startswith("btn_RESET")))
    assert link[2] < reset[0]  # they don't overlap
    assert h.c.tag_bind("to_connections")
    h.set_page("skills")
    h._frame()


def test_permissions_panel_changes_the_settings(hud_ov, monkeypatch):
    from toby import config, tools

    h, clicks = hud_ov.hud, {}
    bind = h._bind_once
    monkeypatch.setattr(h, "_bind_once", lambda tag, action: clicks.setdefault(tag, action) and bind(tag, action))
    config.add_decision({"asked": time.time(), "answered": time.time(), "ok": True,
                         "question": "Toby wants to: closing chrome. Allow?"})
    hud_ov.decisions[:] = config.decisions()
    h.set_page("approvals")
    h._frame()
    shown = [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    assert hud.spaced("PERMISSIONS") in shown and "Closing chrome" in shown
    for name in tools.names(hud_ov.cfg):
        assert name.replace("_", " ").capitalize() in shown
        assert (f"perm_{name}_auto" in clicks) == (tools.skill_risk(name) != "sensitive")
        assert h.c.tag_bind(f"perm_{name}_off")  # really clickable

    clicks["perm_open_app_off"]()
    clicks["perm_close_app_auto"]()
    assert config.load()["permissions"] == {"open_app": "off", "close_app": "auto"}
    assert hud_ov.assistant.run_tool("open_app", {"name": "spotify"}).startswith("error: You turned off")
    h._frame()
    assert hud.spaced("1 OFF") in [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    hud_ov.cfg["write_actions"] = "ask"
    next(a for t, a in clicks.items() if t.startswith("btn_RESET"))()
    assert config.load()["permissions"] == {} and config.load()["write_actions"] == "auto"


def test_the_mouse_on_a_cards_button(hud_ov, monkeypatch):
    h = hud_ov.hud
    monkeypatch.setattr(hud_ov.runner, "tasks", [task(1, "Write it down")])
    drawn(h)
    x1, y1, x2, y2 = next(h.c.bbox(i) for i in h.c.find_all() if any(t.startswith("card_PAUSE") for t in h.c.gettags(i)))
    h.mouse = ((x1 + x2) // 2, (y1 + y2) // 2)
    assert "PAUSE" in drawn(h)


def test_one_bad_frame_does_not_stop_the_screen(hud_ov, monkeypatch):
    h, planned = hud_ov.hud, []
    monkeypatch.setattr(h.win, "after", lambda ms, call: planned.append((ms, call)))
    monkeypatch.setattr(h, "_take_results", lambda: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        h._frame()
    assert planned == [(1000, h._frame)]


def test_at_the_start_a_problem_comes_with_a_button(ov, monkeypatch):
    from toby import brain, doctor, tools

    told, opened = [], []
    monkeypatch.setattr(overlay.buddy, "notify", lambda text, kind, **how: told.append((text, how["button"])) or True)
    monkeypatch.setattr(brain, "check_connection", lambda cfg: ("ok", "groq · x"))
    monkeypatch.setattr(doctor, "check_microphone", lambda cfg: doctor.Result("fail", "no microphone found"))
    monkeypatch.setattr(tools, "launch", lambda *what: opened.append(what))
    ov._check_brain()
    (said, (label, fix)), = told
    assert "can't find a microphone" in said and label == "Fix it"
    assert "Windows' settings" in fix() and opened == [("uri", "ms-settings:sound")]
    monkeypatch.setattr(overlay.subprocess, "Popen", lambda command, **how: opened.append(command[1:]))
    assert "asks for the key" in ov._fix("setup") and opened[-1] == ["-m", "toby", "setup"]
