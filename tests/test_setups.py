"""Save my setup: windows come from a fake desktop, never the real one."""

from types import SimpleNamespace

import pytest
from test_overlay import hud_ov, ov, stub_window_manager  # noqa: F401  (ov, hud_ov: fixtures)

from toby import buddy, setups, tools, winapi


@pytest.fixture
def desk(monkeypatch, tmp_path, pc):
    """A pretend desktop. open(...) adds a window; starting an app shows its window right away."""
    code = tmp_path / "Code.exe"
    code.write_text("")
    d = SimpleNamespace(windows={}, folders={}, moved=[], code=str(code), notes=tmp_path / "Notes", shows={})
    d.notes.mkdir()

    def show(hwnd, title, exe, path="", rect=(0, 0, 100, 100), state="normal", folder=""):
        d.windows[hwnd] = winapi.AppWindow(hwnd, title, exe, path), (state, list(rect))
        if folder:
            d.folders[hwnd] = [str(folder)]

    def started(what):
        for hwnd, window in d.shows.pop(str(what), {}).items():
            show(hwnd, *window)

    d.open = show
    launched = pc.launched
    monkeypatch.setattr(tools.os, "startfile", lambda p: (pc.opened.append(str(p)), started(p)))
    monkeypatch.setattr(tools, "launch", lambda kind, target: (launched.append((kind, target)), started(target)))
    monkeypatch.setattr(winapi, "app_windows", lambda: [w for w, _ in d.windows.values()])
    monkeypatch.setattr(winapi, "explorer_folders", lambda: d.folders)
    monkeypatch.setattr(winapi, "layout", lambda hwnd: d.windows[hwnd][1])
    monkeypatch.setattr(winapi, "placement", lambda hwnd: f"where {hwnd} was")
    monkeypatch.setattr(winapi, "arrange", lambda hwnd, state, rect: d.moved.append((hwnd, state, rect)))
    monkeypatch.setattr(winapi, "put_back", lambda hwnd, where: d.moved.append((hwnd, where)))
    monkeypatch.setattr(setups, "WAIT", 0.8)
    return d


def test_study_mode_comes_back(desk, assistant, pc):
    desk.open(1, "core.py - toby - Visual Studio Code", "Code.exe", desk.code, (0, 0, 900, 1000))
    desk.open(2, "My bank - Google Chrome", "chrome.exe", "C:/chrome.exe", (900, 0, 1900, 1000), "maximized")
    desk.open(3, "Notes", "explorer.exe", "", (50, 50, 500, 500), folder=desk.notes)
    said, ok = assistant.handle("Save this as study mode")
    assert ok and "3 windows" in said and "can't read browser tabs" in said
    assert "bank" not in setups.SETUPS_FILE.read_text("utf-8")  # a web page's title is private

    # later: VS Code was closed, Chrome moved, the folder was closed
    del desk.windows[1], desk.windows[3], desk.folders[3]
    desk.shows = {desk.code: {11: ("Welcome - Visual Studio Code", "Code.exe", desk.code)},
                  str(desk.notes): {13: ("Notes", "explorer.exe", "", (9, 9, 9, 9), "normal", desk.notes)}}
    said, ok = assistant.handle("Study mode")
    assert ok and said.startswith("Study mode: 3 windows in place, opened Vs Code, Notes")
    assert sorted(desk.moved) == [(2, "maximized", [900, 0, 1900, 1000]), (11, "normal", [0, 0, 900, 1000]),
                                  (13, "normal", [50, 50, 500, 500])]
    assert pc.opened == [desk.code, str(desk.notes)]
    desk.moved.clear()
    assert buddy.undo()[1] and desk.moved == [(2, "where 2 was")]  # only what was moved, not what was opened


def test_two_windows_of_one_app_each_find_their_own_place(desk):
    desk.open(1, "a.py", "Code.exe", desk.code, (0, 0, 1, 1))
    desk.open(2, "b.py", "Code.exe", desk.code, (2, 2, 3, 3))
    setups.save("x")
    desk.windows = {2: desk.windows[2], 1: desk.windows[1]}  # b was used last
    setups.restore("x")
    assert sorted(desk.moved) == [(1, "normal", [0, 0, 1, 1]), (2, "normal", [2, 2, 3, 3])]


def test_what_cannot_come_back_is_said(desk, pc, monkeypatch):
    desk.open(1, "Game", "python.exe", desk.code)
    desk.open(2, "Notes", "explorer.exe", folder=desk.notes)
    desk.open(3, "Admin", "Tool.exe", "C:/gone/Tool.exe")
    desk.open(4, "Spotify", "Spotify.exe", "C:/Program Files/WindowsApps/Spotify.exe")
    desk.open(5, "Old Store Thing", "ApplicationFrameHost.exe", "C:/x.exe")
    setups.save("x")
    buddy.take_undo()
    desk.windows, desk.folders = {}, {}
    desk.notes.rmdir()
    said = setups.restore("x")
    assert "0 windows in place, opened Spotify" in said  # a Store app starts by name; no window showed up in time
    assert "couldn't open python, Notes, Tool, Old Store Thing" in said and "place for Spotify" in said
    assert pc.launched == [("appsfolder", "SpotifyAB.SpotifyMusic!Spotify")] and pc.opened == []
    assert buddy.take_undo() is None  # nothing was moved


def test_a_window_that_will_not_move_does_not_stop_the_rest(desk, monkeypatch):
    desk.open(1, "Task Manager", "Taskmgr.exe")
    desk.open(2, "a.py", "Code.exe", desk.code)
    setups.save("x")

    def arrange(hwnd, state, rect):
        if hwnd == 1:
            raise PermissionError
        desk.moved.append(hwnd)

    monkeypatch.setattr(winapi, "arrange", arrange)
    assert "1 window in place. Windows wouldn't let me move Task Manager" in setups.restore("x")
    assert desk.moved == [2]


def test_rename_delete_and_undo(desk, assistant):
    desk.open(1, "a.py", "Code.exe", desk.code)
    assistant.handle("save my setup as Study Mode")
    assert "is now called exam mode" in assistant.handle("rename study mode to exam mode")[0]
    assert list(setups.saved()) == ["exam"]
    assert "exam mode (Vs Code)" in assistant.handle("what setups do I have?")[0].lower().replace("vs code", "Vs Code")
    assert "Deleted" in assistant.handle("delete the exam setup")[0] and not setups.saved()
    buddy.undo()
    assert list(setups.saved()) == ["exam"]
    setups.save("other")
    with pytest.raises(tools.ToolError, match="already"):
        setups.rename("other", "exam mode")


def test_deleting_asks_first():
    assert tools.risk_of("window_setup", {"action": "delete"}) == "write"
    assert tools.risk_of("window_setup", {"action": "restore"}) == "read"


@pytest.mark.parametrize("text, action", [
    ("study", "restore"), ("study mode", "restore"), ("open my study setup", "restore"),
    ("delete study mode", "delete"), ("save these windows as work", "save"), ("my setups", "list"),
    ("open study", None),  # could be an app or a folder
    ("save this as a note", None), ("delete the study notes", None), ("rename report to final", None),
    ("gaming mode", None)])
def test_only_setups_are_taken_as_setups(desk, text, action):
    desk.open(1, "a.py", "Code.exe", desk.code)
    setups.save("study mode")
    assert (setups.understand(text) or {}).get("action") == action


def test_a_damaged_file_or_an_empty_desktop(desk):
    with pytest.raises(tools.ToolError, match="no open windows"):
        setups.save("x")
    setups.SETUPS_FILE.write_text("[oops", "utf-8")
    assert setups.saved() == {} and setups.names() == "no setups saved yet"
    setups.SETUPS_FILE.write_text("[1, 2, 3]", "utf-8")
    assert setups.saved() == {}


def test_setups_on_the_skills_page(hud_ov, desk):  # noqa: F811
    desk.open(1, "a.py", "Code.exe", desk.code)
    setups.save("study & rest!")
    h = hud_ov.hud
    hud_ov.cfg["hud_after_open"] = "full"
    key = next(iter(setups.saved()))
    tag = key.encode().hex()
    h.set_page("skills")
    h._frame()
    assert "study & rest!" in [h.c.itemcget(i, "text") for i in h.c.find_withtag("live") if h.c.type(i) == "text"]
    for link in ("setrun", "setren", "setdel"):
        assert h.c.tag_bind(f"{link}_{tag}", "<Button-1>")
