"""When Toby may speak up unasked. The windows and the keyboard are fakes (see conftest)."""

import csv
import datetime as dt
import json
from types import SimpleNamespace

import pytest
from test_overlay import hud_ov, ov, stub_window_manager, submit, texts, wait_until  # noqa: F401  (ov, hud_ov: fixtures)

from toby import buddy, config, hud_pages, memory, orchestrator, tools, winapi
from toby.tasks import Runner, Task


@pytest.fixture
def desk(monkeypatch):
    """A pretend desktop: set what's in front, how long you've been idle, and which windows are open."""
    class Desk:
        front, idle, names = None, 999.0, []

        def use(self, exe, idle=0.0, full_screen=False, hwnd=1):
            self.front, self.idle = winapi.Front(hwnd, exe, full_screen), idle

    d = Desk()
    monkeypatch.setattr(winapi, "front_window", lambda: d.front)
    monkeypatch.setattr(winapi, "idle_seconds", lambda: d.idle)
    monkeypatch.setattr(winapi, "window_names", lambda: d.names)
    return d


@pytest.fixture
def shown():
    out = []
    buddy.start(lambda m: out.append(m.text))
    return out


def test_busy_while_typing_or_in_full_screen(desk):
    assert not buddy.is_busy()
    desk.use("WINWORD.EXE")
    assert buddy.is_busy()
    desk.idle = 10
    assert not buddy.is_busy()  # you paused
    desk.use("explorer.exe")
    assert not buddy.is_busy()  # not an app you write in
    desk.use("game.exe", idle=600, full_screen=True)
    assert buddy.is_busy()  # a film or a game needs no typing


@pytest.mark.parametrize("name, sharing", [
    (("meet.google.com is sharing your screen.", "Chrome_WidgetWin_1"), True),
    (("Google Chrome is sharing a window.", "Chrome_WidgetWin_1"), True),
    (("Sharing control bar | Microsoft Teams", "TeamsWebView"), True),
    (("", "ZPToolBarParentWndClass"), True),
    (("Zoom Meeting", "ConfMultiTabContentWndClass"), False),
    (("Sharing photos - Google Chrome", "Chrome_WidgetWin_1"), False)])
def test_sharing_screen(desk, name, sharing):
    desk.names = [("Mail", "x"), name]
    assert buddy.sharing_screen() is sharing and buddy.is_busy() is sharing


def test_shown_at_once_when_free_and_held_until_you_pause(desk, shown):
    assert buddy.notify("free now", "a") and shown == ["free now"]
    desk.use("notepad.exe")
    assert not buddy.notify("later", "a", asked=True)
    buddy.pump()
    assert shown == ["free now"]
    desk.idle = 5
    buddy.pump()
    buddy.pump()
    assert shown == ["free now", "later"]


def test_switching_apps_is_a_natural_break(desk, shown):
    desk.use("notepad.exe")
    buddy.notify("hello", "a")
    buddy.pump()
    desk.use("winword.exe", hwnd=2)
    buddy.pump()
    assert shown == ["hello"]


def test_a_finished_task_is_a_break_but_never_while_sharing_or_full_screen(desk, shown):
    desk.use("notepad.exe")
    desk.names = [("meet.google.com is sharing your screen.", "")]
    buddy.notify("private", "a", asked=True)
    buddy.pump(natural_break=True)
    assert shown == [] and buddy.goodbye() == []
    buddy.notify("private", "a", asked=True)
    desk.names = []
    desk.front = desk.front._replace(full_screen=True)
    buddy.pump(natural_break=True)
    assert shown == []
    desk.front = desk.front._replace(full_screen=False)
    buddy.pump(natural_break=True)
    assert shown == ["private"]


def test_held_messages_you_asked_for_all_arrive_but_suggestions_come_one_at_a_time(desk, shown):
    desk.use("notepad.exe")
    for text, kind, asked in (("old tip", "tip", False), ("new tip", "tip", False), ("disk", "disk", False),
                              ("mail 1", "mail", True), ("mail 2", "mail", True)):
        buddy.notify(text, kind, asked=asked)
    desk.idle = 9
    buddy.pump()
    assert shown == ["mail 1", "mail 2", "new tip"]
    buddy.answer(buddy.current(), never=False)
    buddy.pump()
    assert shown[-1] == "disk" and "old tip" not in shown


def test_urgent_never_waits(desk, shown):
    desk.use("game.exe", full_screen=True)
    assert buddy.notify("tea is ready", "timer", asked=True, urgent=True) and shown == ["tea is ready"]


def test_nothing_is_lost_before_the_bar_is_up(desk):
    assert not buddy.notify("early", "a", asked=True)
    assert buddy.goodbye() == ["early"]


def test_the_bar_shows_it_without_taking_the_keyboard(ov, monkeypatch):  # noqa: F811
    calls = []
    monkeypatch.setattr(ov, "show", lambda focus=True: calls.append(focus))
    ov.visible = False
    ov._on_buddy(buddy.Message("Ann replied", "mail", True))
    ov._on_buddy(buddy.Message("By the way", "tip", False))
    assert "Ann replied" in texts(ov) and "By the way" in texts(ov)
    assert calls == [False, False] and ov.spoken == ["Ann replied"]  # suggestions are never spoken


def test_goodbye_shows_what_was_waiting(ov, desk):  # noqa: F811
    desk.use("notepad.exe")
    buddy.notify("Ann replied", "mail", asked=True)
    ov.quit("test")
    assert "Ann replied" in texts(ov)


# ---- the budget, Not now and Never ------------------------------------------------------

@pytest.fixture
def bar(cfg):
    """The bar's settings, and every message shown."""
    out = []
    buddy.start(out.append, cfg)
    return SimpleNamespace(cfg=cfg, shown=out, texts=lambda: [m.text for m in out])


def test_budget_counts_only_suggestions_that_were_shown(bar, desk, monkeypatch):
    monkeypatch.setattr(buddy, "NUDGE_SECONDS", 0)  # don't wait for answers here
    desk.use("game.exe", full_screen=True)
    buddy.notify("held", "a")
    assert buddy.nudges_today() == 0
    desk.front = None
    buddy.pump()
    assert [buddy.notify(str(i), f"k{i}") for i in range(4)] == [True, True, False, False]
    assert buddy.nudges_today() == 3 and bar.texts() == ["held", "0", "1"]
    assert buddy.notify("your mail came", "mail", asked=True)  # free, even with the budget spent

    class Tomorrow(dt.date):
        @classmethod
        def today(cls):
            return cls(2999, 1, 1)

    monkeypatch.setattr(buddy.dt, "date", Tomorrow)
    assert buddy.nudges_today() == 0 and buddy.notify("new day", "a")


def test_no_budget_means_no_suggestions(bar):
    bar.cfg["nudge_budget"] = 0
    assert not buddy.notify("hi", "a") and not bar.shown


def test_held_suggestions_respect_a_budget_spent_meanwhile(bar, desk):
    bar.cfg["nudge_budget"] = 1
    desk.use("notepad.exe")
    buddy.notify("one", "a")
    buddy.notify("two", "b")
    desk.idle = 9
    buddy.pump()
    buddy.answer(buddy.current(), never=False)
    buddy.pump()
    assert bar.texts() == ["one"]


def test_one_suggestion_on_screen_at_a_time(bar):
    assert buddy.notify("one", "a") and not buddy.notify("two", "b")
    buddy.pump()
    assert bar.texts() == ["one"]
    buddy.answer(buddy.current(), never=False)
    buddy.pump()
    assert bar.texts() == ["one", "two"]


def test_not_now_is_for_today_and_never_is_for_good(bar):
    buddy.notify("one", "a")
    buddy.answer(buddy.current(), never=False)
    assert not buddy.current() and not buddy.notify("again", "a")
    buddy.notify("two", "b")
    buddy.answer(buddy.current(), never=True)
    assert config.load()["nudge_never"] == ["b"] and not buddy.notify("again", "b")
    buddy.STATE_FILE.unlink()  # a new day
    assert buddy.notify("again", "a")
    buddy.answer(buddy.current(), never=False)
    assert not buddy.notify("again", "b") and buddy.notify("asked", "b", asked=True)


def test_nudge_buttons_and_settings_in_the_bar(ov):  # noqa: F811
    buddy.start(ov._on_buddy, ov.cfg)
    buddy.notify("By the way", "tips")
    assert len(ov.nudge_row.winfo_children()) == 2  # Not now, Never
    ov._answer_nudge(buddy.current(), True)
    assert not buddy.current() and "never again" in texts(ov) and ov.cfg["nudge_never"] == ["tips"]
    ov._show_settings()
    assert "1 so far today" in texts(ov) and "Allow again" in texts(ov)
    ov._allow_nudge("tips")
    ov._change_nudges(1)
    saved = config.load()
    assert saved["nudge_never"] == [] and saved["nudge_budget"] == 4


@pytest.mark.parametrize("mini", [False, True])
def test_nudge_buttons_in_the_control_room(hud_ov, monkeypatch, mini):  # noqa: F811
    h = hud_ov.hud
    stub_window_manager(h, monkeypatch)
    if mini:
        h.toggle_mini()
    plain = h._mini_height()
    buddy.start(hud_ov._on_buddy, hud_ov.cfg)
    buddy.notify("By the way", "tips")
    assert h._mini_height() == plain + 64
    for page in ("overview", "usage"):
        h.set_page(page)
        h._frame()
        assert "By the way" in [h.c.itemcget(i, "text") for i in h.c.find_withtag("live") if h.c.type(i) == "text"]
        assert h.c.tag_bind("strip_NOT NOW") and h.c.find_withtag("strip_NEVER")
    h._strip_click("NOT NOW")
    h._strip_click("NEVER")  # already answered: nothing happens
    h._frame()
    assert not h.c.find_withtag("strip_NEVER") and hud_ov.cfg["nudge_never"] == []


# ---- tips -------------------------------------------------------------------------------

def test_one_tip_a_day_and_each_only_once(bar, desk):
    desk.use("notepad.exe")
    assert not buddy.tip("voice", "talk") and not buddy.tip("search", "find")  # one is already waiting
    desk.idle = 9
    buddy.pump()
    assert bar.texts() == ["talk"] and buddy.nudges_today() == 1
    buddy.answer(buddy.current(), never=False)

    def next_day(n):
        state = json.loads(buddy.STATE_FILE.read_text("utf-8"))
        state["date"] = f"2000-01-{n:02d}"
        state["tips"] = dict.fromkeys(state["tips"], state["date"])
        buddy.STATE_FILE.write_text(json.dumps(state), "utf-8")

    assert not buddy.tip("search", "find")  # enough for today
    next_day(1)
    assert not buddy.tip("voice", "talk")  # you know that one
    assert buddy.tip("search", "find")
    buddy.answer(buddy.current(), never=True)
    next_day(2)
    assert not buddy.tip("steer", "steer")  # Never means no more tips


def test_a_tip_that_was_never_shown_can_come_back(bar, desk):
    desk.use("game.exe", full_screen=True)
    buddy.tip("voice", "talk")
    buddy.goodbye()
    desk.front = None
    assert buddy.tip("voice", "talk")


def test_tips_come_at_the_right_moment(ov, monkeypatch):  # noqa: F811
    offered = []
    monkeypatch.setattr(buddy, "tip", lambda key, text: offered.append(key))
    first = Task(1, "find my resume", status="done", started=1.0)
    ov.runner.tasks = [first]
    ov._offer_tip(first)
    assert offered == []
    ov._on_result("find_files", {"name": "resume"}, "no files matching 'resume'")
    ov._offer_tip(first)
    assert offered == []  # the documents were never indexed, so it wouldn't work
    monkeypatch.setattr("toby.semantic.index", lambda name: ["a page"])
    ov._offer_tip(first)
    ov._on_result("open_app", {"name": "word"}, "opened")
    ov.runner.tasks = [Task(i, "x", status="done", started=1.0) for i in range(5)]
    ov._offer_tip(first)
    ov.runner.tasks[0].status = "running"
    ov._offer_tip(first)
    assert offered == ["search", "voice", "steer"]


# ---- tone -------------------------------------------------------------------------------

def test_a_long_task_says_it_is_done_and_uses_your_name_sparingly(bar, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(buddy.time, "monotonic", lambda: clock[0])
    now = buddy.time.time()
    quick = Task(1, "x", reply="Opening Word.", started=now - 2)
    long = Task(2, "read my mail", reply="Two are urgent.", started=now - 90)
    broken = Task(3, "x", reply="No internet.", ok=False, started=now - 90)
    assert buddy.finished(quick) == "Opening Word." and buddy.finished(broken) == "No internet."
    assert buddy.finished(long) == "That's done, Tester. Two are urgent."
    assert buddy.finished(long) == "That's done. Two are urgent."
    clock[0] += buddy.NAME_EVERY
    assert "Tester" in buddy.finished(long)


def test_the_same_suggestion_is_never_made_twice(bar):
    buddy.notify("Chrome uses 4 GB", "memory")
    buddy.answer(buddy.current(), never=False)
    state = json.loads(buddy.STATE_FILE.read_text("utf-8"))
    buddy.STATE_FILE.write_text(json.dumps({**state, "date": "2000-01-01"}), "utf-8")  # shown days ago
    assert not buddy.notify("Chrome uses 4 GB", "memory") and buddy.notify("Chrome uses 6 GB", "memory")
    assert buddy.notify("Ann replied", "mail", asked=True) and buddy.notify("Ann replied", "mail", asked=True)


# ---- undo -------------------------------------------------------------------------------

@pytest.fixture
def desktop(tmp_path, monkeypatch, assistant):
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path)

    def doc(action, text, name="ideas.txt"):
        out = assistant.run_tool("desktop_doc", {"action": action, "name": name, "text": text})
        assert not out.startswith("error"), out

    return SimpleNamespace(doc=doc, file=tmp_path / "ideas.txt")


def test_undo_walks_back_through_a_document(desktop):
    desktop.doc("create", "one")
    first = desktop.file.read_bytes()
    desktop.doc("append", "two")
    second = desktop.file.read_bytes()
    desktop.doc("replace", "three")
    assert buddy.undo() == ("Undone: replacing everything in 'ideas.txt' on your Desktop.", True)
    assert desktop.file.read_bytes() == second
    buddy.undo()
    assert desktop.file.read_bytes() == first
    buddy.undo()
    assert not desktop.file.exists()
    assert buddy.undo() == ("There's nothing to undo.", True)
    assert [a["undone"] for a in buddy.actions()] == [True] * 3


def test_undo_never_touches_your_own_edits(desktop):
    desktop.doc("create", "one")
    desktop.file.write_text("my own words", "utf-8")
    said, ok = buddy.undo()
    assert not ok and "has changed since" in said and desktop.file.read_text("utf-8") == "my own words"
    assert not buddy.actions()[-1]["undone"]


def test_undo_twice_on_one_button_undoes_one_thing(desktop):
    desktop.doc("create", "one")
    desktop.doc("append", "two")
    action_id, _ = buddy.just_changed()
    assert buddy.undo(action_id)[1]
    assert buddy.undo(action_id) == ("That's already undone.", True)
    assert desktop.file.read_text("utf-8") == "one\n"


def test_undo_says_so_when_the_last_change_cannot_be_undone(desktop, assistant):
    desktop.doc("create", "one")
    assistant.run_tool("run_command", {"command": "dir"})
    assert buddy.just_changed() is None
    said, ok = buddy.undo()
    assert not ok and said.startswith("I can't undo the last change") and desktop.file.exists()


def test_looking_things_up_is_logged_but_is_not_a_change(desktop, assistant):
    desktop.doc("create", "one")
    assistant.run_tool("notes", {"action": "read"})
    assert [a["changed"] for a in buddy.actions()] == [True, False]
    assert buddy.undo()[1] and not desktop.file.exists()


def test_undo_the_clipboard(assistant, monkeypatch):
    box = {"text": "mine"}
    monkeypatch.setattr(winapi, "get_clipboard", lambda: box["text"])
    monkeypatch.setattr(winapi, "set_clipboard", lambda text: box.update(text=text.replace("\n", "\r\n")))
    assistant.run_tool("clipboard", {"action": "write", "text": "a\nb"})
    assert buddy.undo()[1] and box["text"] == "mine"
    assistant.run_tool("clipboard", {"action": "write", "text": "a\nb"})
    box["text"] = "copied later"
    assert not buddy.undo()[1] and box["text"] == "copied later"
    box["text"] = ""  # an image: it can't be put back
    assistant.run_tool("clipboard", {"action": "write", "text": "x"})
    assert not buddy.undo()[1] and box["text"] == "x"


def test_undo_a_window_move_a_timer_and_a_note(assistant, monkeypatch):
    done = []
    monkeypatch.setattr(winapi, "windows", lambda: [winapi.Window(4, "Mail", "mail.exe")])
    monkeypatch.setattr(winapi, "placement", lambda hwnd: "before")
    monkeypatch.setattr(winapi, "put_back", lambda hwnd, where: done.append((hwnd, where)))
    monkeypatch.setattr(winapi, "snap", lambda hwnd, side: None)
    assistant.run_tool("window_control", {"action": "snap_left", "name": "mail"})
    assert buddy.undo()[1] and done == [(4, "before")]
    assistant.run_tool("set_timer", {"minutes": 5, "label": "tea"})
    assert tools.active_timers()
    buddy.undo()
    for t in tools.active_timers():
        t.join(2)
    assert not tools.active_timers()
    assistant.run_tool("notes", {"action": "add", "text": "buy milk"})
    buddy.undo()
    assert not config.NOTES_FILE.exists()


def test_undo_what_toby_remembers(assistant):
    assistant.handle("remember that tea is in the kitchen")
    assistant.handle("remember that green tea is in the kitchen cupboard")
    memory.remember("tea is in the kitchen drawer")
    buddy.undo()
    buddy.undo()
    assert [f["fact"] for f in memory.facts()] == ["tea is in the kitchen drawer"]  # only its own fact went
    assistant.handle("forget tea")
    buddy.undo()
    assert [f["fact"] for f in memory.facts()] == ["tea is in the kitchen drawer"]


def test_failed_changes_are_logged_but_not_undoable(assistant, monkeypatch):
    def broken(command):
        raise OSError("disk full")

    monkeypatch.setitem(tools.TOOLS["run_command"], "fn", broken)
    assistant.run_tool("run_command", {"command": "x"})
    last = buddy.actions()[-1]
    assert not last["ok"] and last["allowed"] == "you" and "nothing to undo" in buddy.undo()[0]


def test_who_allowed_it(assistant, events):
    assistant.run_tool("notes", {"action": "read"})
    assistant.cfg["write_actions"] = "auto"
    assistant.run_tool("clipboard", {"action": "write", "text": ""})  # fails: nothing to write
    events.allow = False
    assistant.run_tool("run_command", {"command": "x"})  # you said no: nothing was done
    assert [(a["tool"], a["allowed"], a["ok"]) for a in buddy.actions()] == [
        ("notes", "", True), ("clipboard", "auto", False)]


def test_toby_says_what_it_cannot_undo_before_doing_it(assistant, events, tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path)
    (tmp_path / "a.md").write_text("x")
    assistant.run_tool("run_command", {"command": "del x"})
    assistant.run_tool("desktop_doc", {"action": "replace", "name": "a", "text": "y"})
    first, second = [e[1] for e in events.log if e[0] == "confirm"]
    assert first.endswith("I can't undo this. Allow?") and "can't undo" not in second


@pytest.mark.parametrize("name, args, says", [
    ("clips", {"action": "clear"}, True), ("clips", {"action": "delete_snippet"}, False), ("window_control", {"action": "close", "name": "x"}, True),
    ("close_app", {"name": "x"}, True), ("power", {"action": "shutdown"}, True), ("power", {"action": "lock"}, False),
    ("type_into", {"window": "x", "text": "x", "press_enter": True}, True),
    ("type_into", {"window": "x", "text": "x", "box": 5}, False), ("desktop_doc", {"action": "replace"}, False), ("tidy_folder", {}, False), ("find_files", {"name": "x"}, False)])
def test_which_steps_have_no_way_back(name, args, says):
    from toby import plans

    assert plans.final(name, args) == says


@pytest.mark.parametrize("text, kind", [
    ("undo that", "undo"), ("Toby, undo that!", "undo"), ("Oops, undo that", "undo"), ("undo", "undo"),
    ("undo the last change please", "undo"), ("take that back", "undo"), ("undo the git commit", "new"),
    ("how do I undo in Word", "new")])
def test_saying_undo(text, kind):
    assert orchestrator.route(text, Runner(None, None)) == (kind, None)


def test_undo_by_text_and_by_button(hud_ov, desktop):  # noqa: F811
    desktop.doc("create", "one")
    submit(hud_ov, "undo that")
    assert wait_until(hud_ov, lambda: "Undone: creating" in texts(hud_ov))
    assert not desktop.file.exists() and not hud_ov.runner.tasks  # no task, so no AI
    desktop.doc("create", "one")
    hud_ov.hud._frame()
    assert hud_ov.hud.c.find_withtag("strip_UNDO")
    hud_ov.hud._strip_click("UNDO")
    assert wait_until(hud_ov, lambda: not desktop.file.exists())
    assert wait_until(hud_ov, lambda: hud_ov.hud.strip() is None)


# ---- "what did you do today?" --------------------------------------------------------------

def test_today_in_one_paragraph(bar):
    assert buddy.today() == "Nothing yet today. What can I do for you?"
    buddy.start(None, bar.cfg)
    for what, extra in (("opening spotify", {"changed": False}), ("creating 'a'", {}), ("creating 'a'", {}),
                        ("adding to 'b'", {"undo": lambda: None}), ("running x", {"ok": False})):
        buddy.record(what, extra.pop("undo", None), **extra)
    undone = buddy.actions()[3]["id"]
    assert buddy.undo(undone)[1]
    buddy._actions.insert(0, {**buddy.actions()[0], "when": 0, "what": "long ago"})
    now = buddy.time.time()
    for ok, when in ((True, now), (True, now), (False, now), (False, 0)):
        config.add_decision({"asked": when, "answered": when, "ok": ok})
    assert orchestrator.route("What did you do today?", Runner(None, None)) == ("today", (
        "Today I did 4 things for you, Tester. What I changed: creating 'a' (twice). I opened or looked something "
        "up once. You had me undo something once. 1 thing didn't work. When I asked, you said yes twice and no once."))


def test_a_long_day_is_kept_short(bar):
    for i in range(8):
        buddy.record(f"thing {i}")
    buddy.record("running " + "a long command " * 50)
    said = buddy.today()
    assert len(said) < 300
    assert "and 4 more" in said and "thing 7" in said and "thing 3;" not in said


def test_the_log_survives_a_restart_and_a_damaged_file(bar):
    buddy.record("creating 'a'")
    buddy.start(None)
    assert buddy.actions()[0]["what"] == "creating 'a'" and not buddy.undoable(buddy.actions()[0]["id"])
    buddy.ACTIONS_FILE.write_text("{oops", "utf-8")
    buddy.start(None)
    assert buddy.actions() == []


def test_export_is_a_safe_spreadsheet(bar, tmp_path):
    buddy.record("=HYPERLINK(1)", allowed="you")
    buddy.record("adding \"Café, 3pm\"", ok=False)
    text = buddy.export(tmp_path).read_text("utf-8-sig")
    rows = list(csv.reader(text.splitlines()))
    assert rows[0][0] == "When" and rows[1][1] == "'=HYPERLINK(1)" and rows[1][3:] == ["You said yes", "done"]
    assert rows[2][1] == "adding \"Café, 3pm\"" and rows[2][4] == "didn't work"


def test_the_log_page(hud_ov, desktop, monkeypatch):  # noqa: F811
    hud_ov.cfg["hud_after_open"] = "full"
    desktop.doc("create", "one")
    hud_ov.assistant.run_tool("notes", {"action": "read"})
    h = hud_ov.hud
    h.set_page("log")

    def shown():
        h._frame()
        return [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]

    texts_now = shown()
    assert "Creating 'ideas.txt' on your Desktop" in texts_now and "You said yes" in texts_now
    assert any(t.startswith("Today I did 2 things") for t in texts_now)
    action = buddy.actions()[0]["id"]
    assert h.c.tag_bind(f"undo_{action}") and not h.c.find_withtag(f"undo_{buddy.actions()[1]['id']}")
    hud_ov._undo(action)
    assert wait_until(hud_ov, lambda: not desktop.file.exists() and buddy.actions()[0]["undone"])
    assert "UNDONE" in [t.replace("\u200a", "") for t in shown()]
    hud_pages.export_log(h)
    assert "Toby log" in h.export_note and list(desktop.file.parent.glob("Toby log *.csv"))
    monkeypatch.setattr(tools, "known_folder", lambda name: desktop.file.parent / "gone")
    hud_pages.export_log(h)
    assert h.export_note.startswith("Couldn't save")
