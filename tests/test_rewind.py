"""Rewind: the clock and the windows are pretend. The encryption is real, in the throwaway folder."""

import datetime as dt
import json

import pytest
from test_overlay import hud_ov, ov, stub_window_manager  # noqa: F401  (ov, hud_ov: fixtures)

from toby import config, rewind, shield, winapi

NOW = dt.datetime(2030, 3, 6, 12, 0)  # a Wednesday


@pytest.fixture
def desk(monkeypatch):
    """desk(exe, title, seconds) is you working in that window. desk.now is the time."""
    class Clock(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return desk.now

    class Day(dt.date):
        @classmethod
        def today(cls):
            return desk.now.date()

    class Desk:
        now, idle = NOW, 0.0

        def __call__(self, exe, title, seconds=60, cfg=None):
            monkeypatch.setattr(winapi, "front_window", lambda: winapi.Front(1, exe, False))
            monkeypatch.setattr(winapi, "title_of", lambda hwnd: title)
            for _ in range(seconds // 5):
                rewind.tick(cfg or {"rewind": True})
                self.now += dt.timedelta(seconds=5)

    desk = Desk()
    monkeypatch.setattr(rewind.dt, "datetime", Clock)
    monkeypatch.setattr(rewind.dt, "date", Day)
    monkeypatch.setattr(rewind.time, "time", lambda: desk.now.timestamp())
    monkeypatch.setattr(winapi, "idle_seconds", lambda: desk.idle)
    return desk


def kept():
    return [tuple(e[2:]) for e in rewind._all()]


def test_off_until_you_turn_it_on(desk, cfg):
    assert cfg["rewind"] is False and cfg["rewind_pages"] is False
    desk("Code.exe", "core.py", cfg=cfg)
    assert not kept() and not rewind._files()
    said = rewind.handle("turn on rewind", cfg)
    assert "No screenshots, nothing you type" in said and "7 days" in said
    assert config.load()["rewind"] is True
    desk("Code.exe", "core.py", cfg=cfg)
    assert kept() == [("Code.exe", "core.py")]
    rewind.handle("turn off rewind", cfg)
    desk("Code.exe", "other.py", cfg=cfg)
    assert config.load()["rewind"] is False and kept() == [("Code.exe", "core.py")]


def test_the_file_is_encrypted_and_only_has_names_and_times(desk):
    desk("Code.exe", "● secret plan.py")
    rewind.flush()
    [path] = rewind._files()
    assert path.name == "2030-03-06.bin"
    raw = path.read_bytes()
    assert b"secret" not in raw and b"Code" not in raw
    [entry] = json.loads(rewind._dpapi(rewind._crypt32.CryptUnprotectData, raw))
    assert entry == [NOW.timestamp(), NOW.timestamp() + 55, "Code.exe", "secret plan.py"]


@pytest.mark.parametrize("exe, title, keeps", [
    ("KeePassXC.exe", "Passwords.kdbx", None), ("1Password.exe", "Bank", None), ("Bitwarden.exe", "Vault", None),
    ("LockApp.exe", "Windows Default Lock Screen", None), ("", "runs as admin", None),
    ("ApplicationFrameHost.exe", "Bank login - Enpass", None), ("ApplicationFrameHost.exe", "Settings", "Settings"),
    ("msedge.exe", "Gifts - [InPrivate] - Microsoft Edge", None), ("chrome.exe", "Gifts (Incognito)", None),
    ("firefox.exe", "Gifts — Mozilla Firefox Private Browsing", None),
    ("firefox.exe", "Cadeaux — Mozilla Firefox Navigation privée", ""),  # not sure, so only the app
    ("firefox.exe", "News — Mozilla Firefox", "News — Mozilla Firefox"),
    ("chrome.exe", "Gifts - Google Chrome", ""),  # could be Incognito: the title doesn't say
    ("Code.exe", "x" * 500, "x" * 200)])
def test_what_is_never_kept(exe, title, keeps):
    assert rewind._keep(exe, title, {}) == keeps


def test_page_names_only_if_you_ask():
    cfg = {"rewind_pages": True}
    assert rewind._keep("chrome.exe", "News - Google Chrome", cfg) == "News - Google Chrome"
    assert rewind._keep("msedge.exe", "Gifts - [InPrivate] - Microsoft Edge", cfg) is None


@pytest.mark.parametrize("name, exe, title", [
    ("whatsapp", "WhatsApp.Root.exe", "WhatsApp"), ("visual studio code", "Code.exe", "core.py"),
    ("word", "WINWORD.EXE", "letter.docx"), ("calculator", "ApplicationFrameHost.exe", "Calculator"),
    ("微信", "微信.exe", "chat")])
def test_leaving_an_app_out_also_forgets_it(desk, cfg, name, exe, title):
    cfg["rewind"] = True
    desk.now = NOW - dt.timedelta(days=1)
    desk(exe, title, cfg=cfg)
    desk.now = NOW
    desk(exe, title, cfg=cfg)
    desk("notepad.exe", "list.txt", cfg=cfg)
    assert f"leaves out the app {name}" in rewind.handle(f"don't record {name}", cfg)
    desk(exe, title, cfg=cfg)
    assert kept() == [("notepad.exe", "list.txt")]
    assert rewind._read("2030-03-05") == []
    assert config.load()["rewind_exclude"] == [name]
    rewind.handle(f"record {name} again", cfg)
    desk(exe, title, cfg=cfg)
    assert (exe, title) in kept()


def test_an_unreadable_name_does_not_leave_out_everything():
    assert rewind._keep("Code.exe", "core.py", {"rewind_exclude": ["!!"]}) == "core.py"


def test_away_or_asleep_is_not_working(desk):
    desk("Code.exe", "core.py", 60)
    desk.idle = 400
    desk("Code.exe", "core.py", 600)
    desk.idle = 0
    desk("Code.exe", "core.py", 60)
    desk.now += dt.timedelta(hours=3)  # the PC slept
    desk("Code.exe", "core.py", 60)
    assert [round(e[1] - e[0]) for e in rewind._all()] == [55, 55, 55]


def test_a_new_day_gets_its_own_file_and_old_days_go_also_when_off(desk):
    desk("Code.exe", "core.py")
    desk.now += dt.timedelta(days=6)
    desk("Code.exe", "new.py")
    rewind.flush()
    assert [p.stem for p in rewind._files()] == ["2030-03-06", "2030-03-12"]
    desk.now += dt.timedelta(days=1)
    desk("Code.exe", "more.py", cfg={"rewind": False})
    assert [p.stem for p in rewind._files()] == ["2030-03-12"]


def test_it_survives_a_restart_and_a_broken_file(desk, monkeypatch):
    desk("Code.exe", "core.py")
    rewind.flush()
    monkeypatch.setattr(rewind, "_day", "")
    monkeypatch.setattr(rewind, "_entries", [])
    desk("notepad.exe", "list.txt")
    assert kept() == [("Code.exe", "core.py"), ("notepad.exe", "list.txt")]
    (rewind.FOLDER / "2030-03-05.bin").write_bytes(b"from another PC")
    assert len(kept()) == 2


def test_wipe_leaves_nothing(desk, cfg):
    desk.now = NOW - dt.timedelta(days=1)
    desk("Code.exe", "core.py")
    desk.now = NOW
    desk("Code.exe", "core.py")
    assert "Wiped" in rewind.handle("wipe my rewind history", cfg)
    rewind.flush()
    assert not kept() and not rewind._files()


@pytest.mark.parametrize("text, label, start, end", [
    ("yesterday at 4", "Yesterday around 16:00", "05 15:40", "05 16:20"),
    ("yesterday morning at 4", "Yesterday around 04:00", "05 03:40", "05 04:20"),
    ("at 9", "Today around 09:00", "06 08:40", "06 09:20"),
    ("yesterday at 9 pm", "Yesterday around 21:00", "05 20:40", "05 21:20"),
    ("two hours ago", None, None, None), ("2 hours ago", "Today around 10:00", "06 09:40", "06 10:20"),
    ("half an hour ago", "Today around 11:30", "06 11:10", "06 11:50"),
    ("this morning", "This morning", "06 05:00", "06 12:00"),
    ("on monday afternoon", "On Monday afternoon", "04 12:00", "04 17:00"),
    ("last night", "Last night", "05 18:00", "06 04:00"),
    ("yesterday", "Yesterday", "05 00:00", "06 00:00"), ("earlier", "Most recently", None, None),
    ("", "Most recently", None, None), ("at the party", None, None, None), ("yesterday at 25", None, None, None)])
def test_times(text, label, start, end):
    got = rewind._when(text, NOW)
    if label is None:
        assert got is None
    else:
        assert got == (label, *(t and dt.datetime.strptime(f"2030-03-{t}", "%Y-%m-%d %H:%M") for t in (start, end)))


def test_questions_are_answered_without_the_ai(desk, assistant):
    ask = lambda text: assistant.handle(text)[0]  # noqa: E731
    question = "What PDF did I have open yesterday at 4?"
    assert "Rewind is off" in ask(question)
    desk.now = dt.datetime(2030, 3, 5, 16, 0)
    desk("Acrobat.exe", "Lease.pdf - Adobe Acrobat", 300)
    desk("Code.exe", "core.py - toby", 600)
    desk("chrome.exe", "Bank - Google Chrome", 60)
    desk.now = NOW
    said = ask(question)
    assert said.startswith("Yesterday around 16:00: Lease.pdf - Adobe Acrobat (") and "core.py" not in said
    said = ask("What was I working on yesterday afternoon?")
    assert said.index("core.py") < said.index("Lease.pdf") and "Bank" not in said
    assert "no spreadsheet that I can see. I don't keep page names" in ask("which spreadsheet did I have open yesterday")
    assert "nothing from then" in ask("what was I doing on Monday?")


@pytest.mark.parametrize("text", [
    "don't record this meeting", "record my voice again", "what song was i working on yesterday", "stop the music",
    "what was i working on with sam", "turn on the lights"])
def test_other_requests_are_left_alone(cfg, text):
    assert rewind.handle(text, cfg) is None
    assert cfg["rewind_exclude"] == []


def signs(hud):
    return [hud.c.itemcget(i, "text").replace("\u200a", "").replace(" ", "") for i in hud.c.find_all()
            if hud.c.type(i) == "text"]


def test_the_control_room_says_so_while_it_records(hud_ov, monkeypatch):  # noqa: F811
    hud = hud_ov.hud
    hud._frame()
    assert not any("REWINDON" in s for s in signs(hud))
    hud_ov._set_rewind(True)
    hud._frame()
    assert any("REWINDON" in s for s in signs(hud)) and {"rewind_PAUSE", "rewind_WIPE"} <= hud.bound
    monkeypatch.setattr(shield, "on", lambda cfg: True)  # also while you share your screen
    hud._frame()
    assert any("REWINDON" in s for s in signs(hud))
    hud_ov._set_rewind(False)
    hud._frame()
    assert not any("REWINDON" in s for s in signs(hud))


def test_settings_and_the_bars_tick(hud_ov, desk):  # noqa: F811
    hud_ov._show_settings()
    hud_ov._set_rewind(True)
    hud_ov._toggle_pages()
    assert config.load()["rewind"] and config.load()["rewind_pages"]
    desk("Code.exe", "core.py", 5, cfg=hud_ov.cfg)
    desk.now += dt.timedelta(seconds=5)
    hud_ov._pump_buddy()
    assert kept() == [("Code.exe", "core.py")]
    hud_ov._wipe_rewind()
    assert not kept()
