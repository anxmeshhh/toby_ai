"""Clipboard history and snippets, with a fake clipboard. Encryption is Windows' own, on throwaway files."""

import time

import pytest
from test_overlay import ov, texts  # noqa: F401  (ov: a fixture)

from toby import buddy, clips, config, semantic, tools, winapi


@pytest.fixture
def board(monkeypatch, cfg):
    """.copy(text) is you copying something, and Toby noticing."""
    class Board:
        text, count, owner, private = "before", 1, "chrome.exe", False
        front = winapi.Window(5, "Chat - WhatsApp", "WhatsApp.exe")

        def put(self, text):
            self.text, self.count = text, self.count + 1

        def copy(self, text):
            self.put(text)
            self.looks()

        def looks(self):
            clips.look(cfg)
            clips.look(cfg)

    b = Board()
    cfg["clipboard_history"] = True
    config.save(cfg)
    monkeypatch.setattr(clips, "_seen", None)
    monkeypatch.setattr(clips, "_new", None)
    monkeypatch.setattr(winapi, "clipboard_count", lambda: b.count)
    monkeypatch.setattr(winapi, "copied", lambda: ("", "", True) if b.private else (b.text, b.owner, False))
    monkeypatch.setattr(winapi, "get_clipboard", lambda: b.text)
    monkeypatch.setattr(winapi, "set_clipboard", b.put)
    monkeypatch.setattr(winapi, "front", lambda: b.front.hwnd if b.front else 0)
    monkeypatch.setattr(winapi, "window", lambda hwnd: b.front)

    def no_model(texts):
        raise semantic.SemanticUnavailable

    monkeypatch.setattr(semantic, "embed", no_model)
    b.looks()
    return b


def kept():
    return [c[3] for c in clips._history()]


def test_find_it_by_words_and_put_it_back(board, assistant):
    board.copy("12 Baker Street, London")
    board.copy("the meeting is at six")
    board.copy("12 Baker Street, London")  # again: moves up, no double
    assert kept() == ["the meeting is at six", "12 Baker Street, London"]
    found = assistant.run_tool("clips", {"action": "find", "words": "baker street address"})
    assert found.startswith("3. ") and "in WhatsApp: 12 Baker Street" in found.splitlines()[0]
    board.copy("something else")
    assert "on the clipboard" in assistant.run_tool("clips", {"action": "copy", "number": 3})
    assert board.text == "12 Baker Street, London"
    assert buddy.undo()[1] and board.text == "something else"


def test_off_until_turned_on_and_turning_it_off_wipes(board, cfg):
    assert config.DEFAULTS["clipboard_history"] is False and kept() == []  # "before" was copied earlier
    board.copy("hello there")
    assert b"hello" not in clips.HISTORY.read_bytes()
    clips.turn(False, cfg)
    config.save(cfg)
    board.copy("not this")
    assert not clips.HISTORY.exists()
    with pytest.raises(tools.ToolError, match="/settings"):
        clips.clips("find")


def test_private_things_are_never_kept(board, cfg, monkeypatch):
    board.private = True
    board.copy("marked private by the app")
    board.private, board.owner = False, "KeePassXC.exe"
    board.copy("from a password manager")
    board.owner = ""
    for exe, title in (("Bitwarden.exe", "Bitwarden"), ("chrome.exe", "Bank - Google Chrome (Incognito)"), ("", "Admin")):
        board.front = winapi.Window(6, title, exe)
        board.copy(f"from {title}")
    monkeypatch.setattr(clips.uia, "private", lambda hwnd, exe: hwnd == 7)  # its title doesn't say so
    board.front = winapi.Window(7, "Bank - Google Chrome", "chrome.exe")
    board.copy("from a private window")
    board.front = None
    board.copy("from nowhere")
    assert kept() == []


@pytest.mark.parametrize("text, secret", [
    ("hunter2!x", True), ("Tr0ub4dor&3", True), ("492 113", True), ("583920", True), ("4111 1111 1111 1111", True),
    ("gsk_abcdefghijklmnop1234", True), ("aB3dE5fG7hJ9kL1mN3pQ", True), ("-----BEGIN PRIVATE KEY-----\nabc", True),
    ("Report_v2.pdf", False), ("https://a.com/?q=Abc1&x=2", False), ("sam.lee+1@mail.com", False), ("hello", False),
    ("+91 98765 43210", False), ("see you at 6!", False), ("C:\\Users\\Me\\Doc1+2.txt", False)])
def test_what_looks_like_a_secret(text, secret):
    assert clips.looks_secret(text) is secret


def test_tobys_own_use_of_the_clipboard_is_not_a_copy(board, monkeypatch):
    monkeypatch.setattr(winapi, "save_clipboard", lambda: board.text)
    monkeypatch.setattr(winapi, "put_clipboard", board.put)
    with tools._borrowed_clipboard():
        board.put("the text Toby is rewriting")
    board.looks()
    assert kept() == []


def test_old_and_too_many_copies_drop_off(board, monkeypatch):
    monkeypatch.setattr(clips, "KEEP", 3)
    for i in range(5):
        board.copy(f"note number {i}")
    assert kept() == ["note number 2", "note number 3", "note number 4"]
    now = time.time()
    monkeypatch.setattr(clips.time, "time", lambda: now + 8 * 86400)
    assert kept() == []


def test_clearing_always_asks(board, assistant, events):
    board.copy("hello there")
    assert tools.risk_of("clips", {"action": "clear"}) == "sensitive"
    events.allow = False
    assistant.run_tool("clips", {"action": "clear"})
    assert kept() == ["hello there"]
    events.allow = True
    assistant.run_tool("clips", {"action": "clear"})
    assert kept() == []


def test_snippets(board, assistant):
    run = lambda action, **a: assistant.run_tool("clips", {"action": action, **a})  # noqa: E731
    assert "no snippets" in run("list_snippets")
    run("save_snippet", name="Address snippet", text="12 Baker Street")
    board.text = "Best, Sam"
    run("save_snippet", name="sign off")
    assert "- address: 12 Baker Street\n- sign off: Best, Sam" == run("list_snippets")
    run("copy_snippet", name="my address")
    assert board.text == "12 Baker Street"
    assert "no snippet 'bank'" in run("copy_snippet", name="bank")
    run("save_snippet", name="address", text="new")
    assert buddy.undo()[1] and "12 Baker Street" in run("list_snippets")
    run("delete_snippet", name="address")
    assert "Baker" not in run("list_snippets")
    assert buddy.undo()[1] and "Baker" in run("list_snippets")


def test_a_file_that_cant_be_read_is_never_overwritten(board, assistant):
    config.ensure_home()
    clips.SNIPPETS.write_bytes(b"damaged")
    assert "left it alone" in assistant.run_tool("clips", {"action": "save_snippet", "name": "a", "text": "b"})
    assert clips.SNIPPETS.read_bytes() == b"damaged"


def test_the_switch(ov, board):  # noqa: F811
    ov.cfg["clipboard_history"] = False
    ov._show_settings()
    assert "remember what you copy" in texts(ov)
    ov._toggle_clips()
    assert config.load()["clipboard_history"] is True and "Clear now" in texts(ov)
    ov._toggle_clips()
    assert config.load()["clipboard_history"] is False
