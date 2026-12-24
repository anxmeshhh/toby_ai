"""Ctrl+K: one search for every page, setting and skill."""

import re
import tkinter as tk
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_overlay import hud_ov, ov  # noqa: F401  (fixtures)

from toby import ahead, finder, hud, overlay, tools
from toby.finder import everything, search


@pytest.fixture
def h(hud_ov):  # noqa: F811
    return hud_ov.hud


def names(hits):
    return [name for name, *_ in hits]


def look_for(h, text):
    h.find()
    h.finder.entry.insert(0, text)
    return h.finder


def test_it_finds_pages_settings_and_skills(h):
    items = everything(h)
    assert {kind for _, kind, *_ in items} == {"PAGE", "SETTING", "SKILL"}
    assert len(items) == len(hud.PAGE_TITLES) + len(finder.SETTINGS) + len(tools.names(h.cfg))
    assert names(search(items, "undo page")) == ["Log"]  # by another word for it
    assert names(search(items, "VOICE"))[0] == "Voice"  # the name itself comes first
    assert search(items, "zzzz") == []


def test_every_row_in_settings_can_be_found(h):
    h.ov._show_settings()
    rows = {w.cget("text") for r in h.ov.feed.winfo_children() for w in r.winfo_children()
            if isinstance(w, tk.Label) and str(w.cget("width")) == "11"} - {""}
    assert len(rows) > 15 and rows <= set(finder.SETTINGS), rows - set(finder.SETTINGS)
    # rows that only show sometimes, like "Mix in"
    rows = set(re.findall(r'= row\("([^"]+)"\)', Path(overlay.__file__).read_text(encoding="utf-8")))
    assert "Mix in" in rows and rows <= set(finder.SETTINGS), rows - set(finder.SETTINGS)
    code = Path(overlay.__file__).read_text(encoding="utf-8") + Path(ahead.__file__).read_text(encoding="utf-8")
    assert not [name for name in finder.SETTINGS if f'"{name}"' not in code]  # and nothing that isn't there any more


def test_opening_a_page_and_a_skill(h):
    look_for(h, "schedule").open()
    assert h.page == "schedule" and h.finder is None
    look_for(h, "set timer").open()
    assert h.page == "skills" and h.sel_skill == "set_timer"
    h._frame()


def test_opening_a_setting_shows_it_lit_in_the_bar(h, monkeypatch):
    seen = []
    monkeypatch.setattr(h.ov, "_appear", lambda: seen.append("bar"))
    monkeypatch.setattr(h.ov, "_focus", lambda: seen.append("focus"))
    look_for(h, "hotkey").open()
    lit = [w.cget("text") for r in h.ov.feed.winfo_children() for w in r.winfo_children()
           if isinstance(w, tk.Label) and w.cget("bg") == finder.theme.HOVER]
    assert seen == ["bar", "focus"] and not h.closing  # on top of the main screen, which stays open
    assert h.ov.settings_open and lit == ["Hotkey"]


def test_arrows_move_and_new_words_start_at_the_top(h):
    f = look_for(h, "")
    f.move(-1)
    assert f.at == len(f.hits) - 1
    h._frame()  # scrolled to the last one, drawn without errors
    f.entry.insert(0, "voice")
    f._typed()
    assert f.at == 0
    f.entry.insert("end", " zzzz")
    f.open()  # nothing to open: it stays
    assert h.finder is f
    h._frame()


def test_enter_in_the_search_never_answers_a_question(h, monkeypatch):
    answers = []
    monkeypatch.setattr(h.ov, "_answer_confirm", answers.append)
    h.ov.pending_confirm = SimpleNamespace()
    f = look_for(h, "memory")
    assert "break" in f.entry.bind("<Return>") and "break" in f.entry.bind("<Escape>")  # Tk stops there
    f.open()
    h.ov.pending_confirm = None
    assert h.page == "memory" and not answers


def test_ctrl_k_keeps_what_you_were_typing(h):
    h.entry.insert(0, "summarise my mail")
    h.entry.icursor(0)
    assert "break" in h.entry.bind("<Control-k>") and h.find() == "break"
    h.finder.close()
    assert h.entry.get() == "summarise my mail" and h.finder is None


def test_from_the_corner_it_opens_the_full_screen(h):
    h.toggle_mini()
    h.find()
    assert not h.mini and h.finder
    h.toggle_mini()
    assert h.finder is None  # and shrinking closes it


def test_without_the_bar_there_are_no_settings(hidden_hud):
    assert "SETTING" not in {kind for _, kind, *_ in everything(SimpleNamespace(ov=None, cfg={}))}
