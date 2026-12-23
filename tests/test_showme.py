"""Show me once: what gets noted, with a pretend mouse and screen."""

import ctypes
import os
import threading
from types import SimpleNamespace as NS

import pytest

from toby import config, showme, uia, winapi

KINDS = {f"UIA_{k}ControlTypeId": k for k in ("Button", "SplitButton", "MenuItem", "TabItem", "CheckBox", "RadioButton")}


def thing(kind, name, inside=None, pid=4242):
    return NS(CurrentControlType=kind, CurrentName=name, CurrentProcessId=pid, parent=inside)


@pytest.fixture
def screen(monkeypatch):
    """screen[(x, y)] = the element there. Nothing real is read."""
    at = {}
    auto = NS(ElementFromPoint=lambda p: at[p.x, p.y], ControlViewWalker=NS(GetParentElement=lambda e: e.parent))
    monkeypatch.setattr(uia, "_automation", lambda: (NS(**KINDS), auto))
    monkeypatch.setattr(showme.psutil, "Process", lambda pid: NS(name=lambda: "EXCEL.EXE"))
    monkeypatch.setattr(showme, "_now", None)
    return at


def test_notes_buttons_by_name_even_from_the_icon_inside(screen):
    screen[1, 1] = thing("Image", "", inside=thing("Text", "Export", inside=thing("Button", "Export")))
    screen[2, 2] = thing("MenuItem", "Save As")
    assert showme.pressed(1, 1) == ("excel.exe", "button", "Export")
    assert showme.pressed(2, 2) == ("excel.exe", "menu", "Save As")


def test_text_files_and_chats_are_not_noted(screen):
    screen[1, 1] = thing("Edit", "my secret text", inside=thing("Window", "Letter to Mom - Word"))
    screen[2, 2] = thing("ListItem", "Mom", inside=thing("List", "Chats"))
    screen[3, 3] = thing("Button", "")
    screen[4, 4] = thing("Button", "STOP", pid=os.getpid())
    rec = showme.Recording()
    for spot in ((1, 1), (2, 2), (3, 3), (4, 4), (9, 9)):  # the last can't be read
        showme._note(rec, spot)
    assert rec.steps == [] and rec.missed == 4


def test_off_unless_you_turn_it_on(monkeypatch):
    monkeypatch.setattr(showme, "_now", None)
    assert config.DEFAULTS["show_me"] is False
    with pytest.raises(PermissionError, match="Settings"):
        showme.start(config.load())
    assert showme.recording() is None


def test_records_one_step_per_click_until_stop(screen, monkeypatch):
    screen[1, 1], screen[2, 2] = thing("Button", "Export"), thing("TabItem", "Home")
    looks = [(5, 5), (5, 5), None, (1, 1), (1, 1), (1, 1), None, (2, 2), None]  # first: still holding "Show me"
    seen = threading.Event()

    def mouse():
        if looks:
            return looks.pop(0)
        seen.set()

    monkeypatch.setattr(winapi, "mouse_down", mouse)
    monkeypatch.setattr(showme, "LOOK", 0.001)
    rec = showme.start({"show_me": True})
    assert showme.start({"show_me": True}) is rec and seen.wait(5)
    assert showme.stop() is rec and showme.recording() is None
    assert [s.name for s in rec.steps] == ["Export", "Home"] and rec.missed == 0


@pytest.mark.parametrize("limit", ["MOST", "MINUTES"])
def test_ends_by_itself(screen, monkeypatch, limit):
    screen[1, 1] = thing("Button", "Next")
    looks = iter([None, (1, 1)] * 50)
    monkeypatch.setattr(winapi, "mouse_down", lambda: next(looks))
    monkeypatch.setattr(showme, "LOOK", 0)
    monkeypatch.setattr(showme, limit, {"MOST": 3, "MINUTES": 0}[limit])
    rec = showme.Recording()
    showme._watch(rec)
    assert rec.over.is_set() and len(rec.steps) == {"MOST": 3, "MINUTES": 0}[limit]


@pytest.mark.parametrize("swapped, held, wanted", [(0, 0x01, (7, 8)), (0, 0x02, None), (1, 0x02, (7, 8)), (0, 0, None)])
def test_where_the_main_button_is_held(monkeypatch, swapped, held, wanted):
    def cursor(ref):
        at = ctypes.cast(ref, ctypes.POINTER(ctypes.wintypes.POINT)).contents
        at.x, at.y = 7, 8
        return True

    monkeypatch.setattr(winapi, "user32", NS(GetSystemMetrics=lambda n: swapped, GetCursorPos=cursor,
                                             GetAsyncKeyState=lambda vk: -32768 if vk == held else 0))
    assert winapi.mouse_down() == wanted
