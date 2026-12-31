"""Everything you can click, you can also press (toby/widgets.py pressable, toby/hud.py _tab). Nothing here takes the real keyboard."""

import threading
import time
import tkinter as tk
from types import SimpleNamespace as NS

import pytest
from test_overlay import hud_ov, ov, wait_until  # noqa: F401  (fixtures)

from toby import overlay
from toby.widgets import KEYS


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    """Who has the keyboard. Tk only gives it to a window you can see, and these stay hidden."""
    has = {}
    monkeypatch.setattr(tk.Misc, "focus_set", lambda w: has.update({w.winfo_toplevel(): w}))
    monkeypatch.setattr(tk.Misc, "focus_lastfor", lambda w: has.get(w.winfo_toplevel(), w.winfo_toplevel()))


def everything(widget):
    yield widget
    for child in widget.winfo_children():
        yield from everything(child)


def buttons(ov) -> list:  # noqa: F811
    return [w for w in everything(ov.root) if hasattr(w, "press")]


def named(ov, text: str):  # noqa: F811
    chips = [w for w in buttons(ov) if w.winfo_class() == "Canvas"]
    return next(w for w in chips if any(w.type(i) == "text" and text in w.itemcget(i, "text") for i in w.find_all()))


def press(ov, widget) -> None:  # noqa: F811
    """Enter on it, and let go."""
    ov._press(NS(widget=widget))
    ov._enter_up()


def ask(ov, question: str, got: dict, **entry) -> None:  # noqa: F811
    threading.Thread(target=lambda: got.setdefault(question, ov.confirm(question)), daemon=True).start()
    assert wait_until(ov, lambda: ov.pending_confirm is not None)


def test_what_you_can_click_you_can_press(ov):  # noqa: F811
    ov._show_settings()
    ov._on_result("web_answer", {}, "It rains. [1] Weather https://example.com/a")
    hands = [w for w in everything(ov.root) if str(w.cget("cursor")) == "hand2"]
    assert len(hands) > 40
    for w in hands:
        assert hasattr(w, "press") and w.bindtags()[0] == KEYS and str(w.cget("takefocus")) == "1", w
    assert {"<Key-Return>", "<Key-space>"} <= set(ov.root.bind_class(KEYS))
    assert "<Key-Escape>" in ov.root.bind()  # also from a button


def test_a_setting_keeps_the_keyboard_when_it_changes(ov):  # noqa: F811
    ov._show_settings()
    on = next(b for b in ov.settings_buttons if b.press == ov._toggle_voice)
    at, was = ov.settings_buttons.index(on), ov.cfg["voice"]
    on.focus_set()
    press(ov, on)
    assert ov.cfg["voice"] is not was
    assert ov.root.focus_lastfor() is ov.settings_buttons[at] is not on
    ov._feed_clear()
    assert ov.root.focus_lastfor() is ov.entry  # the button is gone: you type in the box again


def test_a_held_key_presses_once(ov):  # noqa: F811
    ov._show_settings()
    for _ in range(3):  # Windows repeats it
        ov._press(NS(widget=next(b for b in ov.settings_buttons if b.press == ov._toggle_voice)))
    assert ov.cfg["voice"] is False


def test_the_keyboard_says_no_and_yes_but_never_too_soon(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(overlay, "READ_FIRST", 0.5)
    got = {}
    ask(ov, "Toby wants to: x. Allow?", got)
    ov.confirm_since = time.monotonic()
    press(ov, named(ov, "Allow"))
    assert ov.pending_confirm  # it only just came up
    ov.confirm_since -= 1
    press(ov, named(ov, "Deny"))
    assert wait_until(ov, lambda: got) and got == {"Toby wants to: x. Allow?": False}
    ask(ov, "Toby wants to: y. Allow?", got)
    ov.confirm_since -= 1
    press(ov, named(ov, "Allow"))
    assert wait_until(ov, lambda: len(got) == 2) and got["Toby wants to: y. Allow?"] is True


# ---- the main screen ------------------------------------------------------------------

@pytest.fixture
def screen(hud_ov):  # noqa: F811
    h = hud_ov.hud
    h._draw()
    return h


def walk(h) -> list[str]:
    """Tab until you're back in the box."""
    seen = []
    while len(seen) < 300:
        h._tab(1)
        if not h.picked:
            return seen
        seen.append(h.picked)
    raise AssertionError("Tab never comes back to the box")


def test_tab_reaches_all_you_can_click_and_comes_back(screen):
    h = screen
    on_screen = {tag for tag in h.presses if tag == "core" or h.c.bbox(tag)}
    seen = walk(h)
    assert len(seen) == len(set(seen)) and set(seen) == on_screen and "core" in seen and len(seen) > 12
    assert h.entry.focus_lastfor() is h.entry
    h._tab(-1)
    assert h.picked == seen[-1]  # and backwards


def test_you_see_where_you_are_and_enter_presses_it(screen):
    h = screen
    h._tab(1)
    while h.picked != "tab_tasks":
        h._tab(1)
    h._draw()
    x1, y1, x2, y2 = h.c.bbox("tab_tasks")
    assert [i for i in h.c.find_withtag("live") if h.c.type(i) == "rectangle" and h.c.itemcget(i, "width") == "2.0"
            and h.c.coords(i) == [x1 - 4, y1 - 3, x2 + 4, y2 + 3]]
    assert h._press(NS()) == "break"
    assert h.page == "tasks"


def test_enter_on_a_button_is_never_a_yes_to_a_question(screen, hud_ov):  # noqa: F811
    h, got = screen, {}
    h._tab(1)
    while h.picked != "tab_tasks":
        h._tab(1)
    ask(hud_ov, "Toby wants to: x. Allow?", got)
    hud_ov.confirm_since -= 1
    h._press(NS())  # a question came since you got here: this one does nothing at all
    hud_ov._enter_up()
    assert h.page == "overview" and hud_ov.pending_confirm and not got
    h.picked = "gone"
    h._press(NS())
    hud_ov._enter_up()
    assert hud_ov.pending_confirm and not got
    h._draw()
    while h.picked != "ask_0_DENY":
        h._tab(1)
    h._press(NS())
    assert wait_until(hud_ov, lambda: got) and list(got.values()) == [False]


def test_a_second_question_isnt_answered_by_the_first_ones_button(screen, hud_ov):  # noqa: F811
    h, got = screen, {}
    ask(hud_ov, "Toby wants to: x. Allow?", got)
    h._draw()
    while h.picked != "ask_0_APPROVE":
        h._tab(1)
    hud_ov._answer_confirm(False)  # answered elsewhere, and the next one takes its place
    assert wait_until(hud_ov, lambda: len(got) == 1)
    ask(hud_ov, "Toby wants to: y. Allow?", got)
    hud_ov.confirm_since -= 1
    h._draw()
    h._press(NS())
    time.sleep(0.05)
    assert hud_ov.pending_confirm and len(got) == 1
