"""Continue where you left off: a pretend desktop, clock and list of recent files, never the real ones."""

import datetime as dt
import json
from types import SimpleNamespace

import pytest
from test_overlay import hud_ov, ov, stub_window_manager  # noqa: F401  (ov, hud_ov: fixtures)
from test_setups import desk  # noqa: F401  (a fixture)

from toby import config, leftoff, private, rewind, setups, tools, winapi, work
from toby.apps import spotify

DOCX = "report.docx - Word"


@pytest.fixture
def day(desk, monkeypatch, tmp_path, cfg):  # noqa: F811
    """A desktop with a folder, Word with a report, Chrome and the bank. .later(minutes) lets time go by, .look() looks."""
    clock = SimpleNamespace(now=dt.datetime(2030, 3, 5, 17, 0).timestamp())
    monkeypatch.setattr(leftoff, "time", SimpleNamespace(time=lambda: clock.now))  # only his: setups.py waits by the real one
    monkeypatch.setattr(leftoff, "_looked", 0.0)
    monkeypatch.setattr(leftoff, "_fresh", True)
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 0.0)
    monkeypatch.setattr(rewind, "_browsers", lambda: {"chrome.exe"})
    monkeypatch.setattr(spotify, "window", lambda: None)
    recent = tmp_path / "Microsoft/Windows/Recent"
    recent.mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    report = tmp_path / "report.docx"
    report.write_text("x")
    (recent / "report.docx.lnk").write_text("")
    monkeypatch.setattr(winapi, "link_target", lambda link: str(report) if "report" in link.name else str(tmp_path / "bad.exe"))
    monkeypatch.setattr(tools.os, "startfile", lambda p, *how: desk.opened.append((str(p), *how)))
    desk.opened, desk.report, desk.cfg = [], report, {**cfg, "left_off": True}
    for exe in ("chrome.exe", "WINWORD.EXE"):
        (tmp_path / exe).write_text("")
    desk.open(1, DOCX, "WINWORD.EXE", str(tmp_path / "WINWORD.EXE"))
    desk.open(2, "My bank - Google Chrome", "chrome.exe", str(tmp_path / "chrome.exe"))
    desk.open(3, "Notes", "explorer.exe", folder=desk.notes)
    desk.open(4, "Secret page - Google Chrome (Incognito)", "chrome.exe", str(tmp_path / "chrome.exe"))

    def look(times=1):
        for _ in range(times):
            clock.now += leftoff.EVERY + 1
            leftoff.tick(desk.cfg)

    desk.look, desk.later = look, lambda minutes: setattr(clock, "now", clock.now + minutes * 60)

    def restart():
        leftoff._looked, leftoff._fresh = 0.0, True
    desk.restart = restart
    return desk


def test_yesterday_comes_back_after_a_restart(day, assistant, monkeypatch):
    assistant.cfg.update(left_off=True)
    day.look(4)
    kept = leftoff.FILE.read_text("utf-8")
    assert "bank" not in kept and "Secret" not in kept  # pages are private, and a private window isn't kept at all
    for hwnd in (1, 2, 3):  # you close them one by one, and the PC restarts
        del day.windows[hwnd]
        day.look()
    day.folders.clear()
    day.windows.clear()
    day.restart()
    day.later(15 * 60)
    said, ok = assistant.handle("Continue where I left off")
    assert ok and said.startswith("Where you left off")
    assert day.opened == [(str(day.report),), (str(day.report.parent / "chrome.exe"), "open", "--restore-last-session"), (str(day.notes),)]


def test_what_is_open_isnt_opened_twice(day):
    day.look(4)
    day.later(120)
    leftoff.restore()
    assert day.opened == [] and [m[0] for m in day.moved] == [1, 2, 3]
    day.moved.clear()
    day.windows[1] = (day.windows[1][0]._replace(title="other.docx - Word"), day.windows[1][1])  # Word is open, but not your report
    leftoff.restore()
    assert day.opened == [(str(day.report),)]


def test_a_file_that_is_gone_is_said_and_skipped(day):
    day.look(4)
    day.later(120)
    day.report.unlink()
    day.windows.clear()
    said = leftoff.restore()
    assert "report.docx isn't there any more" in said and len(day.opened) == 2


def test_only_documents_come_back_as_files(day, tmp_path):
    (tmp_path / "Microsoft/Windows/Recent/tool.txt.lnk").write_text("")
    assert leftoff._file("notepad.exe", "tool.txt - Notepad") == ""  # that shortcut leads to a program
    assert leftoff._file("cmd.exe", "report.docx - Word") == "" and leftoff._file("WINWORD.EXE", r"..\..\report.docx - Word") == ""
    assert leftoff._file("WINWORD.EXE", "*report.docx - Word") == str(day.report)


def test_a_short_sitting_doesnt_replace_the_long_one(day):
    day.look(5)
    day.windows.clear()
    for _ in range(2):  # Toby is restarted twice in a row
        day.restart()
        day.look()
    assert len(leftoff.last()["windows"]) == 3


def test_he_keeps_nothing_before_you_ask_and_nothing_after_off(day, assistant):
    day.cfg["left_off"] = False
    day.look(3)
    assert not leftoff.FILE.exists()
    said = assistant.handle("pick up where we left off")[0]
    assert "From now on I remember" in said and config.load()["left_off"] and day.opened == []
    assert "nothing from an earlier time" in assistant.handle("continue where I left off")[0]
    day.cfg["left_off"] = True
    day.look()
    assert leftoff.FILE.exists()
    leftoff.switch(day.cfg, False)
    assert not leftoff.FILE.exists() and not day.cfg["left_off"]


def test_not_in_private_mode(day, assistant):
    day.look(4)
    private.go()
    assert assistant.handle("continue where I left off")[0] == private.NO and day.opened == []


def test_music_and_the_next_step_of_your_project(day, monkeypatch, assistant):
    assistant.cfg.update(left_off=True)
    day.look(4)
    data = json.loads(leftoff.FILE.read_text("utf-8"))
    data["now"][-1]["music"] = True
    leftoff.FILE.write_text(json.dumps(data), "utf-8")
    at = data["now"][-1]["at"]
    monkeypatch.setattr(work, "_all", lambda: {"C:/app": [{"started": at - 3600, "ended": at, "next": "the login page"}]})
    monkeypatch.setattr(work, "_music", lambda run_tool: True)
    day.later(700)
    said = assistant.handle("continue where I left off")[0]
    assert said.endswith("Your music plays. You wanted to go on with this: the login page.")


@pytest.mark.parametrize("text, wanted", [("continue where i left off", True), ("let's pick up where we left off", True), ("bring back everything i had open yesterday", True),
                                          ("jahan chhoda tha wahin se shuru kar", True), ("continue", False), ("open the last session notes", False)])
def test_what_you_say(text, wanted):
    assert leftoff.understand(text) == wanted


def test_a_saved_setup_still_starts_the_browser_as_usual(day):
    setups.save("x")
    day.windows.clear()
    setups.restore("x")
    assert (str(day.report.parent / "chrome.exe"),) in day.opened


def test_settings(hud_ov):  # noqa: F811
    hud_ov._show_settings("Left off")
    hud_ov._set_left_off(True)
    assert config.load()["left_off"] is True
