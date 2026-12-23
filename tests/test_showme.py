"""Show me once: what gets noted, with a pretend mouse and screen."""

import ctypes
import os
import threading
from types import SimpleNamespace as NS

import pytest
from test_driving import Buttons, labels, quiet_bar  # noqa: F401
from test_hands import asked, desk, toby  # noqa: F401
from test_overlay import hud_ov, ov, pump, texts  # noqa: F401

from toby import buddy, config, details, recipes, showme, tools, uia, winapi

KINDS = {f"UIA_{k}ControlTypeId": k for k in ("Button", "SplitButton", "MenuItem", "TabItem", "CheckBox", "RadioButton")}


def thing(kind, name, inside=None, pid=4242, menu=None):
    """menu: None (no menu), 3 (it has none to open now) or 0 (closed)."""
    can = NS(QueryInterface=lambda k: NS(CurrentExpandCollapseState=menu)) if menu is not None else None
    return NS(CurrentControlType=kind, CurrentName=name, CurrentProcessId=pid, parent=inside, GetCurrentPattern=lambda k: can)


@pytest.fixture
def screen(monkeypatch):
    """screen[(x, y)] = the element there. Nothing real is read."""
    at = {}
    auto = NS(ElementFromPoint=lambda p: at[p.x, p.y], ControlViewWalker=NS(GetParentElement=lambda e: e.parent))
    names = NS(**KINDS, UIA_ExpandCollapsePatternId=1, IUIAutomationExpandCollapsePattern=1, ExpandCollapseState_LeafNode=3)
    monkeypatch.setattr(uia, "_automation", lambda: (names, auto))
    monkeypatch.setattr(showme.psutil, "Process", lambda pid: NS(name=lambda: "EXCEL.EXE"))
    monkeypatch.setattr(showme, "_now", None)
    return at


def test_notes_buttons_by_name_even_from_the_icon_inside(screen):
    screen[1, 1] = thing("Image", "", inside=thing("Text", "Export", inside=thing("Button", "Export")))
    screen[2, 2], screen[3, 3] = thing("MenuItem", "File", menu=0), thing("MenuItem", "Save As", menu=3)
    assert showme.pressed(1, 1) == ("excel.exe", "button", "Export", False)
    assert showme.pressed(2, 2) == ("excel.exe", "menu", "File", True)
    assert showme.pressed(3, 3) == ("excel.exe", "menu", "Save As", False)


def test_text_files_and_chats_are_not_noted(screen):
    screen[1, 1] = thing("Edit", "my secret text", inside=thing("Window", "Letter to Mom - Word"))
    screen[2, 2] = thing("ListItem", "Mom", inside=thing("List", "Chats"))
    screen[3, 3] = thing("Button", "A > B")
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


# ---- the button and the sign (E8.2) ------------------------------------------------------

@pytest.fixture
def idle_mouse(monkeypatch):
    monkeypatch.setattr(showme, "_now", None)
    monkeypatch.setattr(winapi, "mouse_down", lambda: None)
    yield
    showme.stop()


def test_the_bar_shows_that_steps_are_recorded(ov, quiet_bar, idle_mouse):  # noqa: F811
    buddy.start(ov._on_buddy, ov.cfg)
    ov.visible, ov.cfg["show_me"] = False, True
    ov.show_me()
    ov._show_driving()
    assert labels(ov.drive_row) == ["●  Recording steps", "0 noted"] and quiet_bar == ["up"]
    showme.recording().steps += [showme.Step("excel.exe", "button", "Export")]
    showme.recording().missed = 1
    ov._show_driving()
    assert labels(ov.drive_row)[1] == "1 noted, 1 can't be"
    showme.stop()
    ov._show_driving()
    pump(ov)
    assert not ov.drive_row.winfo_children()
    assert "I noted: “Export” in excel. 1 other click, like on a file or a link" in texts(ov)


def test_the_show_me_button_is_there_only_when_turned_on(hud_ov, idle_mouse, monkeypatch):  # noqa: F811
    monkeypatch.setitem(hud_ov.cfg, "hud_after_open", "full")
    h = hud_ov.hud
    h.set_page("skills")
    h._frame()
    assert not h.c.find_withtag("show_me")
    hud_ov.cfg["show_me"] = True
    h._frame()
    assert h.c.find_withtag("show_me") and h.c.tag_bind("show_me", "<Button-1>")
    hud_ov.show_me()
    assert h.mini and h.strip()[0] == "Recording steps: 0 noted"
    h._strip_click("STOP")
    assert showme.recording() is None


# ---- saving and repeating (E8.3) ---------------------------------------------------------

def press(app, name, opens=False):
    return showme.Step(app, "menu" if opens else "button", name, opens)


@pytest.fixture
def showed(monkeypatch):
    """You just showed Toby: File > Save As, then OK, in Notepad."""
    rec = showme.Recording()
    rec.steps = [press("notepad.exe", "File", True), press("notepad.exe", "Save As"), press("notepad.exe", "OK")]
    rec.over.set()
    monkeypatch.setattr(showme, "_now", rec)
    return rec


STEPS = [["click_button", {"button": "File > Save As", "window": "notepad", "shown": True}],
         ["click_button", {"button": "OK", "window": "notepad", "shown": True}]]


def test_a_menu_and_its_choice_are_one_step(showed):
    assert showme.as_steps(showed) == STEPS
    showed.steps = [press("a.exe", "File", True), press("b.exe", "Save"), press("a.exe", "Edit", True)]
    assert [s[1]["button"] for s in showme.as_steps(showed)] == ["File", "Save", "Edit"]


def test_saved_under_your_name_and_undone(assistant, showed):
    said, ok = assistant.handle("Hey Toby, save these steps as Save my notes.")
    assert ok and said.startswith('Saved. Say "Save my notes"')
    (key, recipe), = recipes.saved().items()
    assert recipe["steps"] == STEPS and recipe["text"] == "Save my notes"
    assert "no steps" in assistant.handle("save these steps as something else")[0]
    recipes.learn("save my notes", [("open_app", {"name": "word"}, "ok"), ("system_status", {}, "ok")])
    assert recipes.saved()[key] == recipe  # the AI doesn't change what you showed
    assert buddy.undo()[1] and recipes.saved() == {}


def test_a_name_that_says_nothing_keeps_the_steps(assistant, showed):
    assert "won't work" in assistant.handle("save these steps as please")[0]
    assert assistant.handle("forget these steps")[0] == "Forgotten." and showme._now is None
    assert recipes.saved() == {}


@pytest.fixture
def app(desk, monkeypatch):  # noqa: F811
    """Notepad's buttons. The Save As choice and OK are there only after what opens them."""
    monkeypatch.setattr(winapi, "family", lambda hwnd: [hwnd])
    return Buttons(monkeypatch, "File", "OK", "Export", File=["Save As"])


def test_repeats_the_steps_and_asks_for_each_final_button(toby, app, showed, events):  # noqa: F811
    toby.cfg["write_actions"] = "auto"
    toby.brain.ask = lambda text: pytest.fail(f"asked the AI: {text}")
    toby.handle("save these steps as save my notes")
    said, ok = toby.handle("save my notes")  # right away is fine: you taught it
    assert ok and said.startswith("Done") and app.pressed == ["File", "Save As", "OK"]
    assert len(asked(events)) == 1 and "“OK”" in asked(events)[0]
    events.allow, app.pressed, app.names = False, [], ["File", "OK"]  # the menu closed again
    assert toby.handle("save my notes") == ("Okay, I won't.", True) and "OK" not in app.pressed


def test_presses_nothing_like_it_instead(toby, app, showed, monkeypatch):  # noqa: F811
    toby.cfg["write_actions"] = "auto"
    showed.steps = [press("notepad.exe", "Exp")]
    toby.handle("save these steps as send it out")
    toby.brain.ask = lambda text: f"AI: {text}"
    assert "clicking “Exp”" in toby.handle("send it out")[0] and not app.pressed


def test_the_card_names_the_button_and_no_yes_covers_the_rest(toby, app):  # noqa: F811
    args = tools._prepare_click(dict(STEPS[1][1]))
    rows = dict(details.rows("click_button", args))
    assert rows["Button"] == "OK" and not any("shown" in label.lower() for label in rows)
    assert not details.rest_ok("click_button", args)


def test_turned_on_in_settings(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ov, "_save_settings", lambda: None)
    ov._show_settings()
    assert "Show me once" in texts(ov) and not ov.cfg["show_me"]
    ov._toggle_show_me()
    assert ov.cfg["show_me"] is True
