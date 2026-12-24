"""Watch Toby work (W): messages are typed so you can follow, on a pretend desktop."""

import pytest
from test_driving import quiet_bar  # noqa: F401
from test_hands import CHAT, chat, desk, toby  # noqa: F401  (fixtures)
from test_overlay import ov, texts  # noqa: F401

from toby import driving, tools, winapi


@pytest.fixture
def typed(desk, monkeypatch):  # noqa: F811
    """What was sent to the window, piece by piece, and how long Toby waited after each."""
    monkeypatch.setattr(driving, "watch_typing", True)
    seen, real = [], desk.type_chars
    monkeypatch.setattr(winapi, "type_chars", lambda text: seen.append([text, 0]) or real(text))

    def sleep(seconds):
        if seen and not seen[-1][1]:
            seen[-1][1] = seconds

    monkeypatch.setattr(tools.time, "sleep", sleep)
    return seen


def test_a_message_is_typed_letter_by_letter(toby, desk, chat, typed):  # noqa: F811
    assert toby.run_tool("reply_here", {"text": "at 6 🦊"}) == "Sent to Mom in WhatsApp."
    assert [t for t, _ in typed] == ["a", "t", " ", "6", " ", "🦊"] and desk.got[CHAT] == "at 6 🦊<enter>"
    assert all(wait > driving.OWN if t == " " else 0 < wait < 0.1 for t, wait in typed[:-1])


def test_other_text_and_very_long_text_go_quickly(toby, desk, typed, monkeypatch):  # noqa: F811
    toby.run_tool("type_into", {"window": "notepad", "text": "good morning"})
    toby.run_tool("type_into", {"window": "whatsapp", "text": "x" * 700})
    assert [t for t, _ in typed] == ["good morning"] + ["x" * 20] * 35
    typed.clear()
    monkeypatch.setattr(driving, "watch_typing", False)
    toby.run_tool("type_into", {"window": "whatsapp", "text": "good morning"})
    assert [t for t, _ in typed] == ["good morning"]


def test_esc_stops_it_after_the_letter_it_was_at(toby, desk, chat, typed):  # noqa: F811
    desk.on_type = lambda: desk.got[CHAT] == "lov" and driving.stop(by_key=True)
    assert "stopped" in toby.run_tool("reply_here", {"text": "love you"})
    assert desk.got[CHAT] == "lov"


def test_it_notices_you_using_the_pc_between_words(toby, desk, chat, typed, monkeypatch):  # noqa: F811
    """On a pretend clock: you keep moving the mouse from the 2nd letter on, until Toby has held still for a while."""
    clock, held = [1000.0], []
    monkeypatch.setattr(tools.time, "time", lambda: clock[0])
    monkeypatch.setattr(tools.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))

    def idle():
        if len(typed) < 2 or len(held) > 3:
            return 999.0
        if driving.now().yours:
            held.append(desk.got[CHAT])
        return 0.0

    monkeypatch.setattr(winapi, "idle_seconds", idle)
    real = winapi.type_chars
    monkeypatch.setattr(winapi, "type_chars", lambda t: real(t) or monkeypatch.setattr(winapi, "last_sent", clock[0]))
    toby.run_tool("reply_here", {"text": "see you"})
    assert held and set(held) == {"see "} and desk.got[CHAT] == "see you<enter>"


def test_it_is_on_until_you_turn_it_off(ov, monkeypatch):  # noqa: F811
    saved = []
    monkeypatch.setattr(ov, "_save_settings", lambda: saved.append(ov.cfg["watch_typing"]))
    assert driving.watch_typing
    ov._show_settings()
    assert "Watch me type" in texts(ov) and "letter by letter" in texts(ov)
    ov._toggle_watch_typing()
    assert saved == [False] and not driving.watch_typing


# ---- the exact words in the bar (W2) ---------------------------------------------------

def test_the_bar_shows_the_app_the_person_and_the_words(ov, quiet_bar, toby, desk, chat, typed):  # noqa: F811
    seen = []
    desk.on_type = lambda: (ov._show_driving(), seen.append(ov.drive_step.cget("text")))
    toby.run_tool("reply_here", {"text": "at\n6"})  # drawn while a letter goes out, so it shows the ones before it
    assert seen[1:] == ["WhatsApp, Mom: “a”", "WhatsApp, Mom: “at”"]


def test_long_text_keeps_the_newest_words_in_the_bar():
    shown = tools._typing_now("WhatsApp, Mom", "word " * 50 + "the end")
    assert shown.startswith("WhatsApp, Mom: “…") and shown.endswith("the end”") and len(shown) < 65
