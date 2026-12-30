"""Undo that lasts: after a restart, and never over what you did since (ways.py)."""

import json
import time

import pytest
from test_journal import desktop, killed_at, rows  # noqa: F401  (desktop: a fixture)
from test_pc_settings import win  # noqa: F401  (a fixture)
from test_survive import pc_was_on, restarted  # noqa: F401  (fixtures)

from toby import automations, buddy, config, journal, memory, reminders, setups, survive, tools, ways


def restart():
    journal.close()
    buddy.start(None)


@pytest.fixture
def do(assistant, desktop):  # noqa: F811
    return lambda **a: assistant.run_tool("desktop_doc", {"action": "replace", "name": "a.txt", "text": "new", **a})


# ---- after a restart -------------------------------------------------------------------------------

@pytest.mark.parametrize("action", ["replace", "append"])
def test_undo_a_file_after_a_restart(do, desktop, action):  # noqa: F811
    file = desktop / "a.txt"
    file.write_bytes(b"old\r\n")
    do(action=action)
    restart()
    assert buddy.undoable(buddy.actions()[-1]["id"])
    assert buddy.undo()[1] and file.read_bytes() == b"old\r\n"
    restart()
    assert buddy.undo() == ("There's nothing to undo.", True) and rows("undo") == []


def test_undo_a_new_file_after_a_restart(do, desktop):  # noqa: F811
    do(action="create")
    restart()
    assert buddy.undo()[1] and not (desktop / "a.txt").exists()


def test_undo_other_changes_after_a_restart(assistant, win):  # noqa: F811
    assistant.run_tool("pc_setting", {"setting": "mouse_speed", "change": "more"})
    restart()
    assert buddy.undo()[1] and win.speed == 10
    assistant.run_tool("pc_setting", {"setting": "dark_mode", "change": "on"})
    restart()
    assert buddy.undo()[1] and win.reg == {}
    assistant.handle("remember that I like tea")
    restart()
    assert buddy.undo()[1] and memory.facts() == []
    setups._change({"study": {"name": "study", "windows": []}})
    buddy.record("saving the setup", buddy.take_undo())
    restart()
    assert buddy.undo()[1] and setups.saved() == {}
    rule = {"id": "r1", "trigger": "time", "value": "09:00", "steps": [], "paused": False}
    automations._add(rule)
    buddy.record("deleting the rule", automations.change("delete", [rule]))
    restart()
    assert buddy.undo()[1] and automations.rules() == [rule]


def test_tidying_is_undone_after_a_restart(desktop, monkeypatch):  # noqa: F811
    from toby import tidy

    old, new = desktop / "a.pdf", desktop / "Documents" / "a.pdf"
    old.write_text("x")
    tidy.tidy_folder(moves=[(old, new)])
    buddy.record("tidying", buddy.take_undo())
    assert new.exists()
    restart()
    assert buddy.undo()[1] and old.exists() and not new.parent.exists()


def test_what_cannot_last_is_not_skipped(do, desktop):  # noqa: F811
    (desktop / "a.txt").write_text("old")
    do()
    buddy.record("moving a window", lambda: None)
    restart()
    said, ok = buddy.undo()  # never quietly the older one
    assert not ok and "moving a window" in said and (desktop / "a.txt").read_text().strip() == "new"


def test_what_he_did_by_himself_stays_his_after_a_restart(do, desktop, monkeypatch):  # noqa: F811
    do(action="create")
    buddy.record("learned: you like tea", lambda: None, himself=True)
    now = time.time()
    monkeypatch.setattr(buddy.time, "time", lambda: now + 60)
    restart()
    assert buddy.undo()[0].startswith("Undone: creating")


def test_an_old_log_still_opens():
    old = [{"id": "x", "when": 1.0, "what": "creating 'a'", "tool": "desktop_doc", "changed": True, "allowed": "", "task": "", "ok": True, "undone": False}]
    buddy.ACTIONS_FILE.write_text(json.dumps(old))
    restart()
    assert buddy.actions() == old and buddy.undo() == ("I can't undo the last change: creating 'a'.", False)


def test_only_known_ways_back_are_ever_run():
    ran = []
    ways.save("a", ways.partial(ran.append, 1))
    assert rows("undo") == []
    journal.keep_undo("b", json.dumps(["os.system", ["echo"], {}]), [])
    assert ways.saved() == {} and not ran


def test_copies_are_encrypted(do, desktop):  # noqa: F811
    (desktop / "a.txt").write_text("my old private words")
    do()
    journal.close()
    on_disk = b"".join(f.read_bytes() for f in config.HOME.glob("journal*"))
    assert len(rows("copy")) == 1 and b"private" not in on_disk and b"file_back" not in on_disk


# ---- a file you changed since ------------------------------------------------------------------------

@pytest.mark.parametrize("again", [False, True])
def test_a_file_you_changed_is_never_overwritten(do, desktop, again):  # noqa: F811
    file = desktop / "a.txt"
    file.write_text("old")
    do()
    file.write_text("today's work")
    if again:
        restart()
    said, ok = buddy.undo()
    assert not ok and "next to it: a (from before).txt" in said
    assert file.read_text() == "today's work" and (desktop / "a (from before).txt").read_text() == "old"


def test_the_copy_never_replaces_another_one(do, desktop):  # noqa: F811
    file, mine = desktop / "a.txt", desktop / "a (from before).txt"
    mine.write_text("something of yours")
    file.write_text("old")
    do()
    file.unlink()  # moved or deleted
    assert "a (from before) (2).txt" in buddy.undo()[0] and mine.read_text() == "something of yours" and not file.exists()


def test_a_new_file_you_wrote_in_stays(do, desktop):  # noqa: F811
    do(action="create")
    (desktop / "a.txt").write_text("mine now")
    assert "left it alone" in buddy.undo()[0] and (desktop / "a.txt").read_text() == "mine now"


def test_a_file_that_is_open_can_be_undone_later(do, desktop, monkeypatch):  # noqa: F811
    file = desktop / "a.txt"
    file.write_text("old")
    do()
    write = config.write_file

    def locked(path, data):
        if path == file:
            raise PermissionError(13, "in use")
        write(path, data)

    monkeypatch.setattr(config, "write_file", locked)
    assert not buddy.undo()[1] and file.read_text().strip() == "new"
    monkeypatch.setattr(config, "write_file", write)
    assert buddy.undo()[1] and file.read_text() == "old"


# ---- a crash halfway through a change ------------------------------------------------------------------

def test_the_old_version_survives_a_crash_right_after_the_change(tmp_path, monkeypatch):
    killed_at(tmp_path, "written")
    monkeypatch.setattr(journal, "FILE", tmp_path / "home" / "journal.db")
    journal.close()
    (back,) = survive.come_back()
    assert back.changed and buddy.undo()[1] and (tmp_path / "desktop" / "report.txt").read_text() == "the old report"
    journal.close()


# ---- cleaning up ---------------------------------------------------------------------------------------

def test_old_copies_are_cleaned_up(do, desktop, monkeypatch):  # noqa: F811
    (desktop / "a.txt").write_text("old")
    do()
    journal.tidy()
    assert len(rows("undo")) == len(rows("copy")) == 1
    now = time.time()
    monkeypatch.setattr(journal.time, "time", lambda: now + 31 * 86400)
    journal.tidy()
    assert rows("undo") == rows("copy") == []


def test_together_they_stay_under_the_limit(do, desktop, monkeypatch):  # noqa: F811
    monkeypatch.setattr(journal, "ALL_COPIES", 250)
    for n in range(5):
        (desktop / "a.txt").write_text(str(n) * 100)
        do()
    assert len(rows("copy")) == 2 and buddy.undo()[1] and (desktop / "a.txt").read_text() == "4" * 100


def test_a_big_file_and_undo_days_0_can_be_undone_until_he_stops(do, desktop, monkeypatch):  # noqa: F811
    file = desktop / "a.txt"
    file.write_text("old")
    monkeypatch.setattr(journal, "BIGGEST_COPY", 2)
    do()
    assert rows("copy") == rows("undo") == [] and buddy.undo()[1] and file.read_text() == "old"
    monkeypatch.setattr(journal, "BIGGEST_COPY", 1000)
    monkeypatch.setattr(config, "load", lambda: {**config.DEFAULTS, "undo_days": 0})
    do()
    assert rows("copy") == rows("undo") == [] and buddy.undo()[1] and file.read_text() == "old"


def test_the_list_of_changes_and_the_kept_ones_go_together(desktop, monkeypatch):  # noqa: F811
    monkeypatch.setattr(buddy, "KEEP_UNDOS", 3)
    for n in range(5):
        buddy.record(f"change {n}", ways.partial(memory.forget, f"fact {n}", exact=True))
    assert len(rows("undo")) == 3


# ---- a change whose check failed, and timers ----------------------------------------------------------------

def test_a_change_that_half_happened_can_be_undone_after_a_restart(assistant, desktop):  # noqa: F811
    (desktop / "a.txt").write_text("half")
    buddy.record("adding to 'a.txt'", ways.partial(ways.file_back, str(desktop / "a.txt"), None, ways.fingerprint(desktop / "a.txt")),
                 ok=False, checked=[False])
    buddy.record("typing into Notepad", None, ok=False, checked=[False])  # no way back, and it didn't happen
    restart()
    assert buddy.undo()[1] and not (desktop / "a.txt").exists()


def test_a_timer_is_undone_now_and_after_a_restart_he_says_he_cannot(assistant):
    assistant.run_tool("set_timer", {"minutes": 5, "label": "tea"})
    assert tools.active_timers() and buddy.undo()[1] and not tools.active_timers()
    assistant.run_tool("set_timer", {"minutes": 5, "label": "tea"})
    reminders.reset()
    restart()
    reminders.tick()
    said, ok = buddy.undo()
    assert not ok and "I can't undo the last change" in said and "timer" in said
    assert [i["text"] for i in reminders._load()] == ["tea"]  # and it still goes off


def test_a_copy_that_a_stopped_task_needs_is_not_cleaned_up(desktop, monkeypatch):  # noqa: F811
    (desktop / "a.txt").write_text("old")
    restarted(monkeypatch, steps=[("desktop_doc", {"action": "replace", "name": "a.txt", "text": "new"}, "changing 'a.txt'", "doing")])
    now = time.time()
    monkeypatch.setattr(journal.time, "time", lambda: now + 3 * 86400)
    journal.tidy()
    assert len(rows("copy")) == 1
