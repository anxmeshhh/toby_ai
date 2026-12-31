"""The mini buddy (M): the beetle in the HUD's corner view. No real window is shown."""

import datetime as dt
import threading
import time
from types import SimpleNamespace

import pytest
from test_overlay import hud_ov, ov, stub_window_manager  # noqa: F401  (fixtures)

from toby import automations, bug, driving, hud, overlay, tasks, theme, tools, voice, winapi


@pytest.fixture
def late(monkeypatch):
    """late(True): it's in your quiet hours."""
    def use(on):
        monkeypatch.setattr(voice, "late", lambda cfg: on)

    use(False)
    return use


def put(o, *tasks_):
    """The task list: (status, seconds since it ended)."""
    o.runner.tasks[:] = [tasks.Task(n, f"job {n}", status=s, started=1.0, finished=time.time() - ago if ago is not None else 0.0)
                         for n, (s, ago) in enumerate(tasks_)]


@pytest.mark.parametrize("listed, mood, move", [
    ([], "idle", "idle"), ([], "listening", "listening"), ([("done", 1)], "talking", "talking"),
    ([("running", None)], "working", "working"), ([("running", None)], "thinking", "thinking"),
    ([("paused", None)], "idle", "idle"), ([("done", 1)], "idle", "done"), ([("done", 60)], "idle", "idle"),
    ([("failed", 1)], "idle", "worried"), ([("failed", 60)], "idle", "idle"), ([], "error", "worried"),
    ([("failed", 1), ("running", None)], "working", "worried"), ([("done", 1), ("running", None)], "working", "working")])
def test_the_beetle_does_what_fits_the_moment(hud_ov, late, listed, mood, move):  # noqa: F811
    hud_ov.bug_state = mood
    put(hud_ov, *listed)
    assert hud_ov.hud.buddy_move == move and move in bug.STATES


def test_it_dozes_only_at_night_with_nothing_to_do(hud_ov, late):  # noqa: F811
    hud_ov.bug_state = "idle"
    late(True)
    assert hud_ov.hud.buddy_move == "dozing"
    put(hud_ov, ("running", None))
    assert hud_ov.hud.buddy_move == "working"


def test_it_watches_the_typing_and_asks_for_you(hud_ov, late):  # noqa: F811
    put(hud_ov, ("running", None))
    with driving.hands("typing into Notepad") as drive:
        assert hud_ov.hud.buddy_move == "watching"
        drive.handed = True  # a login: your turn
        assert hud_ov.hud.buddy_move == "asking"
    hud_ov.pending_confirm = (None, {}, None)
    assert hud_ov.hud.buddy_move == "asking"
    hud_ov.pending_confirm = None


# ---- the corner view (M1.3) ------------------------------------------------------------

@pytest.fixture
def mini(hud_ov, late, monkeypatch):  # noqa: F811
    """The corner view, drawn once. mini.draw(): draw it again; returns its texts."""
    h = hud_ov.hud
    hud_ov.bug_state, h.mini = "idle", True
    monkeypatch.setattr(h.c, "winfo_width", lambda: hud.MINI_W if h.mini else 1920)
    monkeypatch.setattr(h.c, "winfo_height", lambda: h._mini_height() if h.mini else 1080)

    def draw():
        h._frame()
        return [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]

    h.draw = draw
    draw()
    return h


def colors(h, tag):
    kinds = {"rectangle": "fill", "arc": "outline"}
    return {h.c.itemcget(i, kinds[h.c.type(i)]) for i in h.c.find_withtag(tag) if h.c.type(i) in kinds}


def test_the_beetle_sits_inside_the_ring(mini, monkeypatch):
    arcs = [i for i in mini.c.find_withtag("live") if mini.c.type(i) == "arc"]
    x1, y1, x2, y2 = mini.c.bbox("beetle")
    rx1, ry1, rx2, ry2 = mini.c.bbox(*arcs)
    assert len(arcs) == 12 and rx1 < x1 and ry1 < y1 and x2 < rx2 and y2 < ry2 and ry2 <= mini._plate() >= hud.PLATE
    assert bug.PALETTE["C"] in colors(mini, "beetle") and theme.ACCENT in colors(mini, "live")
    items = mini.c.find_withtag("beetle")
    monkeypatch.setattr(bug, "frame", lambda *a, same=list(mini.beetle[1]): same)
    mini.draw()
    assert mini.c.find_withtag("beetle") == items  # the same picture isn't drawn again


def test_amber_when_it_needs_you(mini):
    assert theme.AMBER not in colors(mini, "live")
    put(mini.ov, ("failed", 1))
    mini.draw()
    assert theme.AMBER in colors(mini, "live") and bug.PALETTE["B"] in colors(mini, "beetle")


def test_it_comes_back_after_the_full_screen(mini):
    mini.mini = False
    mini.draw()
    assert not mini.c.find_withtag("beetle")
    mini.mini = True
    mini.draw()
    assert mini.c.find_withtag("beetle")


# ---- the info strip (M2) -----------------------------------------------------------------

def test_it_says_what_toby_does_and_how_much_there_is(mini, monkeypatch):
    monkeypatch.setattr(driving, "SHOW_AFTER", 0.0)
    put(mini.ov)
    assert {mini.ov.subtitle.cget("text"), "No tasks running"} <= set(mini.draw())
    put(mini.ov, ("running", None), ("running", None), ("queued", None))
    mini.ov.runner.tasks[1].steps = [["searching your documents", None, ""]]
    assert {"Searching your documents…", "2 running, 1 queued"} <= set(mini.draw())
    with driving.hands("replying in WhatsApp") as drive:
        drive.step = "WhatsApp, Mom: “hi”"
        assert "WhatsApp, Mom: “hi”" in mini.draw()
    put(mini.ov, ("running", None), ("failed", 1))
    assert {"Problem: job 1", "1 running, 1 with a problem"} <= set(mini.draw())
    mini.ov.pending_confirm = (None, {}, None)
    assert "I need your OK" in mini.draw()
    mini.ov.pending_confirm = None


@pytest.mark.parametrize("statuses, cards", [((), 0), (("running",), 0), (("running", "done"), 0), (("running", "queued"), 1),
                                             (("running", "failed", "waiting", "paused"), 2)])
def test_more_tasks_look_like_a_stack(mini, monkeypatch, statuses, cards):
    put(mini.ov, *[(s, 1 if s in ("done", "failed") else None) for s in statuses])
    mini.draw()
    behind = [i for i in mini.c.find_withtag("static") if mini.c.type(i) == "rectangle" and mini.c.itemcget(i, "fill") == theme.SURFACE]
    assert len(behind) == cards and mini._mini_top("plate") == cards * hud.LEAF
    boxes = [mini.c.coords(i) for i in behind]
    assert all(0 < x1 and x2 < hud.MINI_W for x1, _, x2, _ in boxes) and len({b[0] for b in boxes}) == cards
    monkeypatch.setattr(hud.shield, "on", lambda cfg: True)
    mini.draw()
    assert mini._mini_parts()["stack"] == 0  # a note is on top now


def test_no_task_is_left_out_of_the_count_or_hidden_when_it_needs_you(mini):
    put(mini.ov, ("waiting", None), ("running", None), *[("queued", None)] * 5, ("done", 1))
    mini._pointer(True)
    texts = mini.draw()
    assert "1 running, 1 waiting for you, 5 queued" in texts
    assert {"job 0", "job 1", "job 2", "job 3", "and 4 more"} <= set(texts) and "job 7" not in texts  # next in line first
    end = mini.c.bbox("more_tasks")[3]
    assert end <= mini._mini_top("ask") + 3
    assert mini.c.tag_bind("more_tasks", "<Button-1>")


def test_long_words_stay_inside_two_lines(mini):
    put(mini.ov, ("failed", 1))
    mini.ov.runner.tasks[0].text = "a very long request " * 20
    mini.draw()
    lines = [i for i in mini.c.find_withtag("live") if mini.c.type(i) == "text" and 130 <= mini.c.coords(i)[0] < 150]
    texts = [mini.c.itemcget(i, "text") for i in lines]
    assert texts[0].startswith("Problem: a very") and texts[1].endswith("…") and "problem" in texts[2] and len(texts) == 5
    x1, y1, x2, y2 = mini.c.bbox(*lines)
    assert x2 <= hud.MINI_W and y2 <= mini._plate()


def at(hour, minute=0):
    return dt.datetime(2026, 12, 24, hour, minute).timestamp()


def test_when_a_daily_rule_runs_next():
    rule = {"trigger": "time", "value": "19:30", "paused": False}
    assert automations.next_at(rule, at(9)) == at(19, 30)
    assert automations.next_at(rule, at(19, 30)) == at(19, 30) + 86400  # it just ran: tomorrow
    assert automations.next_at({**rule, "paused": True}, at(9)) is None
    assert automations.next_at({**rule, "trigger": "app_opens", "value": "Word"}, at(9)) is None


def test_the_next_reminder_is_the_soonest(mini, monkeypatch):
    assert "No reminders" in mini.draw()
    now = time.time()
    clock = lambda ts: f"{dt.datetime.fromtimestamp(ts):%H:%M}"  # noqa: E731
    monkeypatch.setattr(tools, "active_timers", lambda: [SimpleNamespace(label="call the landlord", ends=now + 7200, total=9000),
                                                         SimpleNamespace(label="tea", ends=now + 9000, total=9000)])
    assert f"{clock(now + 7200)}  Call the landlord" in mini.draw()
    soon = now + 3600
    monkeypatch.setattr(automations, "rules", lambda: [{"id": "1", "trigger": "time", "value": clock(soon), "does": "play lofi",
                                                        "paused": False, "steps": []}])
    assert f"{clock(soon)}  Play lofi" in mini.draw()


def test_the_mic_line_is_honest_and_a_click_switches_it(mini, monkeypatch):
    o, did = mini.ov, []

    def dot():
        return {mini.c.itemcget(i, "fill") for i in mini.c.find_withtag("mic") if mini.c.type(i) == "oval"}

    monkeypatch.setattr(o, "_mic_clicked", lambda: did.append("talk"))
    monkeypatch.setattr(o, "_toggle_wake", lambda: did.append("wake off"))
    assert "Mic off" in mini.draw() and theme.MINT not in dot()
    mini._mic_click()
    monkeypatch.setattr(o, "wake", SimpleNamespace(phrase="Hey Jarvis", close=lambda: None))
    assert "Mic on: waiting for “Hey Jarvis”" in mini.draw() and theme.MINT in dot()
    mini._mic_click()
    monkeypatch.setattr(type(o.recorder), "recording", property(lambda self: True))
    assert "Mic on: listening to you" in mini.draw()
    mini._mic_click()
    mini.cfg["voice_input"] = False
    assert "Mic off in the settings" in mini.draw()
    mini._mic_click()
    assert did == ["talk", "wake off", "talk"]


# ---- what must stay in the corner view (M2.3) --------------------------------------------

def buttons(h):
    return {t for t in h.bound if h.c.find_withtag(t)}


def test_you_can_stop_toby_and_go_on_from_here(mini, monkeypatch):
    monkeypatch.setattr(driving, "SHOW_AFTER", 0.0)
    with driving.hands("typing into Notepad") as drive:
        mini.draw()
        assert "strip_STOP" in buttons(mini) and "strip_GO ON" not in buttons(mini)
        drive.handed, drive.yours = True, "it asks for your password"
        assert "Your turn: it asks for your password" in " ".join(mini.draw())
        assert {"strip_STOP", "strip_GO ON"} <= buttons(mini)
        mini._strip_click("STOP")
        assert drive.stopped.is_set()


def test_a_question_is_read_before_it_is_approved(mini, monkeypatch):
    answers, o = [], mini.ov
    monkeypatch.setattr(o, "_answer_confirm", answers.append)
    o.confirm_waiting.append({"question": "Toby wants to: run X. Allow?", "shown": True, "asked": time.time(),
                              "tool": "run_command", "args": {"command": "del x"}})
    o.pending_confirm = (None, {}, None)
    assert hud.spaced("REVIEW") in mini.draw() and hud.spaced("APPROVE") not in mini.draw()
    assert hud.spaced("DENY") in mini.draw()
    monkeypatch.setattr(mini, "review", lambda: answers.append("look first"))
    mini.approve()
    assert answers == ["look first"]
    o.pending_confirm = None


def test_nothing_private_beside_the_beetle_while_you_share(mini, monkeypatch):
    from toby import shield

    put(mini.ov, ("failed", 1))
    mini.ov.runner.tasks[0].text = "SECRET"
    monkeypatch.setattr(tools, "active_timers", lambda: [SimpleNamespace(label="SECRET", ends=time.time() + 60, total=60)])
    assert "SECRET" in " ".join(mini.draw())
    monkeypatch.setattr(shield, "on", lambda cfg: True)
    shown = mini.draw()
    assert "SECRET" not in " ".join(shown) and {"Hidden while you share your screen.", "1 with a problem"} <= set(shown)


# ---- hover for details (M3.1) ------------------------------------------------------------

def test_hovering_opens_the_tasks_and_the_ask_box_above_the_beetle(mini):
    put(mini.ov, ("running", None), ("queued", None))
    closed = mini.draw()
    assert not {"job 0", "job 1"} & set(closed)
    assert not any(mini.c.type(i) == "window" for i in mini.c.find_all())
    low = mini._mini_height()
    assert low == mini._plate() + hud.LEAF  # two tasks: one card behind it

    def from_bottom():
        return mini._mini_height() - min(mini.c.bbox(i)[1] for i in mini.c.find_withtag("live") if mini.c.type(i) == "arc")

    ring = from_bottom()
    mini._pointer(True)
    assert {"job 0", "job 1"} <= set(mini.draw())
    assert any(mini.c.type(i) == "window" for i in mini.c.find_all())  # the Ask Toby box
    assert mini._mini_height() > low and from_bottom() == ring  # it didn't move


def test_the_details_close_soon_after_you_leave(mini, monkeypatch):
    mini._pointer(True)
    mini._pointer(False)
    assert mini.details_open  # you may only be on the way to the box
    mini._pointer(True)
    mini.left = 0.0
    assert mini.details_open
    mini._pointer(False)
    mini.left -= hud.STAY + 1
    assert not mini.details_open
    monkeypatch.setattr(mini.entry, "focus_get", lambda: mini.entry)
    assert mini.details_open  # you're typing there


def test_every_part_has_its_own_place(mini):
    """Nothing is drawn over something else, with everything there is at once."""
    o = mini.ov
    put(o, ("running", None), ("queued", None), ("failed", 1))
    o.confirm_waiting.append({"question": "Toby wants to: x. Allow?", "shown": True, "asked": 1.0, "tool": "", "args": {}})
    o.pending_confirm = (None, {}, None)
    mini._pointer(True)
    with driving.hands("typing into Notepad") as drive:
        drive.since = 1.0
        mini.draw()
        assert all(height for part, height in mini._mini_parts().items() if part != "stack")
        edges = [mini._mini_top(part) for part in mini._mini_parts()][1:]
        for i in mini.c.find_all():
            if mini.c.type(i) == "text" and mini.c.itemcget(i, "text"):
                x1, y1, x2, y2 = mini.c.bbox(i)
                assert 0 <= x1 and x2 <= hud.MINI_W and y2 <= mini._mini_height(), mini.c.itemcget(i, "text")
                assert not any(y1 + 3 < edge < y2 - 3 for edge in edges), mini.c.itemcget(i, "text")
    o.confirm_waiting.clear()
    o.pending_confirm = None


def test_pause_resume_and_stop_from_the_corner(mini, monkeypatch):
    clicks = {}
    monkeypatch.setattr(mini, "_bind_once", lambda tag, action: clicks.setdefault(tag, action))
    put(mini.ov, ("running", None), ("waiting", None), ("done", 1))
    first, asks, _ = mini.ov.runner.tasks
    mini._pointer(True)
    mini.draw()
    assert {t for t in clicks if t.startswith("mini_")} == {"mini_PAUSE:0", "mini_STOP:0", "mini_STOP:1"}
    clicks["mini_PAUSE:0"]()
    assert not first.resume.is_set() and hud.spaced("PAUSING") in mini.draw()  # its step isn't over yet
    first.status = "paused"
    assert hud.spaced("PAUSED") in mini.draw()
    clicks["mini_RESUME:0"]()
    assert first.resume.is_set()
    first.status = "running"
    clicks["mini_STOP:0"]()
    clicks["mini_STOP:1"]()
    assert first.cancelled.is_set() and asks.cancelled.is_set()
    assert mini.draw().count(hud.spaced("STOPPING")) == 2
    assert not [i for i in mini.c.find_withtag("live") if any(t.startswith("mini_") for t in mini.c.gettags(i))]


def test_the_buttons_fit_beside_a_long_step(mini):
    put(mini.ov, ("running", None))
    mini.ov.runner.tasks[0].text, mini.ov.runner.tasks[0].steps = "a long request " * 9, [["searching every folder " * 9, None]]
    mini._pointer(True)
    mini.draw()
    pause, stop = mini.c.bbox("mini_PAUSE:0"), mini.c.bbox("mini_STOP:0")
    step = next(mini.c.bbox(i) for i in mini.c.find_withtag("live") if mini.c.type(i) == "text" and "Searching" in mini.c.itemcget(i, "text")
                and mini.c.coords(i)[0] != 130)
    assert step[2] < pause[0] and pause[2] <= stop[0] and stop[2] <= hud.MINI_W and stop[3] <= mini._mini_top("ask")


def test_ask_with_nothing_typed_allows_nothing(mini, monkeypatch):
    allowed, sent = [], []
    monkeypatch.setattr(mini, "approve", lambda: allowed.append(True))
    monkeypatch.setattr(mini.ov, "_on_enter", lambda *a: sent.append(mini.ov.entry.get()))
    clicks = {}
    monkeypatch.setattr(mini, "_bind_once", clicks.__setitem__)
    mini.ov.pending_confirm = (None, {}, None)
    mini._pointer(True)
    mini.draw()
    ask = next(action for tag, action in clicks.items() if tag.startswith("btn_ASK"))
    ask()
    assert not allowed and not sent
    mini.entry.insert(0, "what's next?")
    ask()
    assert sent == ["what's next?"] and not allowed
    mini.ov.pending_confirm = None


# ---- click to open (M3.2) ----------------------------------------------------------------

@pytest.fixture
def click(mini, monkeypatch):
    """click(tag): what a click there opens: (full screen?, page)."""
    stub_window_manager(mini, monkeypatch)
    monkeypatch.setattr(mini, "focus", lambda: None)

    def use(tag):
        mini.draw()
        assert mini.c.find_withtag(tag) and mini.c.tag_bind(tag, "<Button-1>")
        {"home": mini._open_home, "next": lambda: mini.open_page("schedule")}[tag]()
        return not mini.mini, mini.page

    return use


def test_a_click_opens_the_page_it_is_about(mini, click):
    mini.page = "log"
    assert click("home") == (True, "overview")
    mini.mini = True
    assert click("next") == (True, "schedule")
    mini.mini, mini.ov.pending_confirm = True, (None, {}, None)
    assert click("home") == (True, "approvals")
    mini.ov.pending_confirm = None


def test_the_whole_ring_can_be_clicked(mini):
    mini.draw()
    top = mini._mini_top("plate") + mini._ring()
    for x, y in ((64, top + 52), (46, top + 14), (15, top + 5)):
        item = mini.c.find_overlapping(x, y, x, y)[-1]
        assert "home" in mini.c.gettags(item)


def test_a_click_does_not_cover_the_app_toby_types_in(mini, click):
    with driving.hands("typing into Notepad") as drive:
        assert click("home") == (False, "overview")
        drive.handed = True  # your turn: now you may
        assert click("home") == (True, "overview")


# ---- never the keyboard (M3.3) -----------------------------------------------------------

REAL_LEAVE = winapi.leave_keyboard
REAL_FOCUS, REAL_SHOW = overlay.Overlay._focus, overlay.Overlay.show  # test_overlay's bar has them switched off


@pytest.fixture
def grabs(mini, monkeypatch):
    """Every time Toby takes the keyboard."""
    seen = []
    stub_window_manager(mini, monkeypatch)
    monkeypatch.setattr(mini.win, "focus_force", lambda: seen.append("hud"))
    monkeypatch.setattr(mini.ov.root, "focus_force", lambda: seen.append("bar"))
    monkeypatch.setattr(mini.win, "lift", lambda: None)
    monkeypatch.setattr(overlay, "user32", SimpleNamespace(GetParent=lambda h: 1, GetForegroundWindow=lambda: 1))
    monkeypatch.setattr(overlay.Overlay, "_focus", REAL_FOCUS)
    monkeypatch.setattr(overlay.Overlay, "show", REAL_SHOW)
    return seen


def test_a_question_does_not_take_the_keyboard(mini, grabs):
    """You may be typing elsewhere: your next Enter must not be a yes."""
    done, box = threading.Event(), {}
    mini.ov._on_confirm("Toby wants to: shut down. Allow?", done, box)
    assert not grabs and "Enter / Esc" not in mini.draw()
    mini.ov._answer_confirm(False)


@pytest.mark.parametrize("comes", ["question", "timer", "listening"])
@pytest.mark.parametrize("elsewhere", [True, False])
def test_the_big_screen_never_covers_the_app_you_work_in(mini, grabs, monkeypatch, comes, elsewhere):
    word = winapi.Window(5, "letter - Word", "WINWORD.EXE")
    monkeypatch.setattr(winapi, "front", lambda: 5 if elsewhere else 1)
    monkeypatch.setattr(winapi, "window", lambda hwnd: word if hwnd == 5 else None)  # None: it's Toby's own
    monkeypatch.setattr(mini.ov.recorder, "start", lambda *a: None)
    mini.toggle_mini()  # to the full screen
    grabs.clear()
    if comes == "question":
        mini.ov._on_confirm("Toby wants to: shut down. Allow?", threading.Event(), {})
    elif comes == "timer":
        mini.ov._on_notify("Time's up: tea")
    else:
        mini.ov._on_talk_start("hold")
    assert mini.mini == elsewhere and bool(grabs) != elsewhere
    mini.ov._answer_confirm(False)


@pytest.mark.parametrize("elsewhere", [True, False])
def test_the_bar_asks_without_taking_the_keyboard_from_your_app(mini, grabs, monkeypatch, elsewhere):
    monkeypatch.setattr(winapi, "window", lambda hwnd: elsewhere and winapi.Window(5, "letter - Word", "WINWORD.EXE"))
    mini.alive = False  # only the bar
    mini.ov._on_confirm("Toby wants to: shut down. Allow?", threading.Event(), {})
    assert mini.ov.visible and bool(grabs) != elsewhere
    chips = mini.ov.pending_confirm[2].winfo_children()
    allow = next(c.itemcget(i, "text") for c in chips for i in c.find_all() if c.type(i) == "text")
    assert allow == ("Allow" if elsewhere else "Allow  ⏎")  # no word about Enter while it goes to your app
    mini.ov._answer_confirm(False)
    mini.alive = True


def test_appearing_and_listening_leave_the_keyboard_alone(mini, grabs, monkeypatch):
    mini.ov.show()
    mini.ov.open_hud()
    monkeypatch.setattr(mini.ov.recorder, "start", lambda *a: None)
    mini._mic_click()
    mini.toggle_mini()  # to the full screen: that one may
    assert grabs == ["hud"]
    mini.toggle_mini()
    assert mini.mini and grabs == ["hud"]


def test_clicks_leave_it_alone_too_until_the_full_screen(mini, grabs, monkeypatch):
    told = []
    monkeypatch.setattr(winapi, "leave_keyboard", lambda hwnd, on=True: told.append((hwnd, on)))
    monkeypatch.setattr(mini.win, "frame", lambda: "0x2a")
    mini.draw()
    mini.draw()
    assert told == [(42, True)]  # once per window
    mini.toggle_mini()
    assert told[-1] == (42, False)


def test_the_window_style_for_that(monkeypatch):
    styles = {5: 0x80}
    monkeypatch.setattr(winapi, "user32", SimpleNamespace(GetWindowLongW=lambda h, i: styles[h],
                                                          SetWindowLongW=lambda h, i, v: styles.update({h: v})))
    REAL_LEAVE(5)
    assert styles[5] == 0x08000080
    REAL_LEAVE(5, False)
    assert styles[5] == 0x80
