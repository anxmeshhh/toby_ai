"""Watch Toby work (W): messages are typed so you can follow, on a pretend desktop."""

import pytest
from test_driving import quiet_bar  # noqa: F401
from test_hands import CHAT, asked, chat, desk, toby  # noqa: F401  (fixtures)
from test_overlay import ov, texts  # noqa: F401

from toby import details, driving, tasks, tools, uia, winapi


@pytest.fixture
def typed(desk, monkeypatch):  # noqa: F811
    """What was sent to the window, piece by piece, and how long Toby waited after each."""
    monkeypatch.setattr(driving, "watch_typing", True)
    seen, real = [], desk.type_chars
    monkeypatch.setattr(winapi, "type_chars", lambda text: seen.append([text, 0]) or real(text))

    def sleep(seconds):
        if seen:  # a pause is many short ones, so that STOP can end it
            seen[-1][1] += seconds

    monkeypatch.setattr(tools.time, "sleep", sleep)
    return seen


def test_a_message_is_typed_letter_by_letter(toby, desk, chat, typed):  # noqa: F811
    assert toby.run_tool("reply_here", {"text": "at 6 🦊"}) == "Sent to Mom in WhatsApp."
    assert [t for t, _ in typed] == ["a", "t", " ", "6", " ", "🦊"] and desk.got[CHAT] == "at 6 🦊<enter>"
    assert all(wait > driving.OWN if t == " " else 0 < wait < 0.1 for t, wait in typed[:-1])


def test_other_text_and_very_long_text_go_quickly(toby, desk, typed, monkeypatch):  # noqa: F811
    toby.run_tool("type_into", {"window": "notepad", "text": "good morning"})
    toby.run_tool("type_into", {"window": "whatsapp", "text": "x" * 700})
    assert [t for t, _ in typed] == [*"good morning"] and desk.got[CHAT] == "x" * 700  # the long one is pasted
    assert desk.clip == [(8, b"a picture")]  # what you had copied is back
    typed.clear()
    monkeypatch.setattr(driving, "watch_typing", False)
    toby.run_tool("type_into", {"window": "whatsapp", "text": "good morning"})
    assert [t for t, _ in typed] == [*"good morning"]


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


# ---- read it back before sending (W3) --------------------------------------------------

@pytest.fixture
def shows(chat, desk, monkeypatch):  # noqa: F811
    """shows(change): the message box shows change(what was typed)."""
    def use(change):
        monkeypatch.setattr(uia, "message_boxes", lambda hwnd: [b._replace(text=change(desk.box(CHAT))) for b in chat.boxes])

    return use


def reply(toby, text="don't be late"):  # noqa: F811
    return toby.run_tool("reply_here", {"text": text})


@pytest.mark.parametrize("change", [lambda t: t, lambda t: t.replace("'", "\u2019") + "\n"])
def test_sent_without_a_second_question_when_the_box_is_right(toby, desk, events, shows, change):  # noqa: F811
    shows(change)
    assert reply(toby) == "Sent to Mom in WhatsApp." and len(asked(events)) == 1
    assert events.log[-1] == ("end", True, "typed it ✔")


@pytest.mark.parametrize("change, says", [
    (lambda t: t.replace("late", "lame"), "the box says “don't be lame”. Send anyway?"),
    (lambda t: t.replace("n't", "nt"), "the box says “dont be late”. Send anyway?"),
    (lambda t: "", "I can't read the box back. Check that it says “don't be late”. Send anyway?")])
@pytest.mark.parametrize("yes", [True, False])
def test_asks_again_when_it_is_not_what_you_approved(toby, desk, events, shows, change, says, yes):  # noqa: F811
    shows(change)
    questions = []

    def answer(question):
        questions.append(question)
        if len(questions) == 2:
            assert not driving.now() and "<enter>" not in desk.got[CHAT]  # the keyboard is yours, and nothing is sent
            desk.front = 99  # you click in Toby's bar
            return yes
        return True

    events.confirm = answer
    out = reply(toby)
    assert len(questions) == 2 and questions[1] == f"I typed it in WhatsApp, Mom, but {says}"
    assert out == "Sent to Mom in WhatsApp." if yes else "not sent" in out and out.startswith("error")
    assert desk.got[CHAT] == "don't be late" + "<enter>" * yes


@pytest.mark.parametrize("meanwhile, says", [
    (lambda d, c, shows: shows(lambda t: "something else"), "changed"),
    (lambda d, c, shows: setattr(c, "boxes", [uia.Box("Type a message to Boss", "", None)]), "another chat"),
    (lambda d, c, shows: setattr(c, "can_focus", False), "couldn't put the cursor back")])
def test_your_yes_counts_only_for_what_you_saw(toby, desk, events, chat, shows, meanwhile, says):  # noqa: F811
    shows(lambda t: t.replace("late", "lame"))
    events.confirm = lambda question: "anyway" not in question or meanwhile(desk, chat, shows) is None
    out = reply(toby)
    assert out.startswith("error") and says in out and "<enter>" not in desk.got[CHAT]


def test_a_small_view_makes_you_look_at_what_the_box_says(toby, desk, events, shows, monkeypatch):  # noqa: F811
    shows(lambda t: t.replace("late", "lame"))
    task, entries = tasks.Task(1, "x"), []
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    events.confirm = lambda q: entries.append({"question": q, "tool": task.asking[0], "args": task.asking[1]}) or True
    reply(toby)
    assert ("Text", "don't be lame") in details.of(entries[1]) and details.must_read(entries[1])
    assert not details.may_ok_rest(entries[1])


@pytest.mark.parametrize("change, asks", [(lambda t: t, 1), (lambda t: "half a thought " + t, 2), (lambda t: "", 2)])
def test_typing_with_enter_into_a_messenger_is_checked_too(toby, desk, events, shows, change, asks):  # noqa: F811
    shows(change)
    assert toby.run_tool("type_into", {"window": "whatsapp", "text": "on my way", "press_enter": True}).startswith("Sent in")
    assert len(asked(events)) == asks and desk.got[CHAT] == "on my way<enter>"


def test_not_sent_to_another_chat_that_opened_meanwhile(toby, desk, chat):  # noqa: F811
    desk.on_type = lambda: setattr(chat, "boxes", [uia.Box("Type a message to Boss", "", None)])
    out = toby.run_tool("type_into", {"window": "whatsapp", "text": "love you", "press_enter": True})
    assert "another chat" in out and "<enter>" not in desk.got[CHAT]
