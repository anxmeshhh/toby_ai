"""Hindi and Hinglish without the AI: the right steps in order, a question when a time isn't clear, and nothing on a "don't"."""

import datetime as dt

import pytest

from toby import hinglish, private, reminders, tools, work

NOW = dt.datetime(2026, 12, 30, 15, 0)  # a Wednesday, 3 PM


def at(day, hour, minute=0):
    return dt.datetime(2026 if day > 20 else 2027, 12 if day > 20 else 1, day, hour, minute)


@pytest.mark.parametrize("text, kinds", [
    ("volume kam kar aur spotify chala", [("key", "volume_down"), ("open", "spotify")]), ("Volume thoda kam kar do!", [("key", "volume_down")]),
    ("volume 40 pe kar do", [("volume", 40)]), ("awaaz badhao", [("key", "volume_up")]), ("आवाज़ कम करो", [("key", "volume_down")]),
    ("chrome khol do aur volume kam karo", [("open", "chrome"), ("key", "volume_down")]), ("स्पॉटिफाई खोलो", [("open", "spotify")]),
    ("gaana band karo", [("music", "pause")]), ("agla gaana chala do", [("music", "next")]), ("laptop lock kar do", [("lock",)]),
    ("chai ke liye 10 minute ka timer lagao", [("timer", 10.0, "chai")]), ("kal wala project khol de", [("project", -1)]),
    ("कल वाला प्रोजेक्ट खोलो", [("project", -1)])])
def test_commands(text, kinds):
    assert [s[:len(k)] for s, k in zip(hinglish.understand(text, NOW), kinds, strict=True)] == kinds


@pytest.mark.parametrize("text, when, what", [
    ("kal subah 8 baje meeting ke liye remind kar dena", at(31, 8), "meeting"), ("कल सुबह 8 बजे मीटिंग याद दिला देना", at(31, 8), "मीटिंग"),
    ("aaj raat 9 baje mujhe dawai yaad dila dena", at(30, 21), "dawai"), ("aaj raat 12 baje call yaad dilana", at(31, 0), "call"),
    ("aadhe ghante baad remind karo", at(30, 15, 30), "reminder"), ("5 minute baad chai yaad dila do", at(30, 15, 5), "chai"),
    ("mujhe yaad dilana ki kal shaam saadhe 6 baje Sam ko call karna hai", at(31, 18, 30), "Sam ko call"),
    ("somvar subah 9 baje report yaad dila dena", at(4, 9), "report"), ("8 baje dinner yaad dila dena", at(30, 20), "dinner"),
    ("parso 5 pm gym yaad dila dena", at(1, 17), "gym")])
def test_reminders_get_the_right_moment(text, when, what):
    assert hinglish.understand(text, NOW) == [("remind", when, what)]


@pytest.mark.parametrize("text, now", [
    ("kal 8 baje meeting ke liye remind kar dena", NOW), ("kal subah meeting remind kar dena", NOW), ("mujhe meeting yaad dila dena", NOW),
    ("aaj subah 8 baje meeting yaad dila dena", NOW), ("kal subah 8 baje meeting yaad dila dena", NOW.replace(hour=1)),
    ("aaj raat 3 baje match yaad dila dena", NOW)])
def test_an_unclear_time_is_a_question(text, now):
    assert [s[0] for s in hinglish.understand(text, now)] == ["ask"]


@pytest.mark.parametrize("answer, when", [("subah", at(31, 8)), ("8 PM", at(31, 20)), ("shaam 6 baje", at(31, 18)), ("raat", at(31, 20))])
def test_the_answer_completes_it(answer, when):
    assert hinglish.answered("kal 8 baje Sam ki meeting yaad dila dena", answer, NOW) == [("remind", when, "Sam ki meeting")]


@pytest.mark.parametrize("text", [
    "volume kam mat karo", "kal kya hua tha", "spotify kaise khole", "Sam ko message bhej do kal aaunga", "delete kar do sab files", "tum band karo",
    "har roz subah 8 baje remind karo", "open chrome", "play the next song", "start the music", "mein ghar ja raha hu", "kal wali file khol do",
    "spotify chala aur kal 8 baje remind karo", "gaana chala do arijit ka", "remind me tomorrow at 8", "kal subah 8 baje aur shaam 6 baje yaad dila dena",
    "volume kam kar aur Sam ko message bhej do", "what a good band", "chrome band karo", ""])
def test_everything_else_is_for_the_ai(text):
    assert hinglish.understand(text, NOW) is None


def test_nothing_that_is_no_answer_completes_a_reminder():
    for text in ("open chrome", "kal ka weather", "thanks", "8 baje dinner"):
        assert hinglish.answered("kal 8 baje meeting yaad dila dena", text, NOW) is None


# ---- through Toby --------------------------------------------------------------------------------

@pytest.fixture
def ran(monkeypatch):
    did = []
    monkeypatch.setitem(tools.TOOLS["media_keys"], "fn", lambda action, level=0: did.append(action) or "ok")
    monkeypatch.setitem(tools.TOOLS["open_app"], "fn", lambda name: did.append(name) or "asked Windows to open it")
    monkeypatch.setattr(tools, "way_to", lambda name, score=70: (name.title(), "appsfolder", name) if name in ("spotify", "chrome") else None)
    return did


def test_two_steps_in_order(assistant, ran):
    assert "Turning it down." in assistant.quick_intent("volume kam kar aur spotify chala") and ran == ["volume_down", "spotify"]


def test_an_unknown_app_starts_nothing(assistant, ran):
    assert assistant.quick_intent("volume kam kar aur dheere dheere chala") is None and ran == []


def test_a_first_step_is_never_done_twice(assistant, ran, monkeypatch):
    def broken(name):
        raise tools.ToolError("no")
    monkeypatch.setitem(tools.TOOLS["open_app"], "fn", broken)
    assert assistant.quick_intent("volume kam kar aur spotify chala").endswith("The rest didn't work.") and ran == ["volume_down"]


def test_a_reminder_with_a_question_in_between(assistant, monkeypatch):
    class Afternoon(dt.datetime):  # after midnight he asks which day "kal" is
        @classmethod
        def now(cls, tz=None):
            return dt.datetime.combine(dt.date.today(), dt.time(15))
    monkeypatch.setattr(hinglish, "dt", type("dt", (), {"datetime": Afternoon, "timedelta": dt.timedelta, "time": dt.time}))
    assert assistant.handle("kal 8 baje meeting ke liye remind kar dena") == ("8 AM or 8 PM?", True) and not reminders.saved()
    reply, ok = assistant.handle("subah")
    (item,) = reminders.saved()
    due = dt.datetime.fromtimestamp(item["at"])
    assert ok and "tomorrow at 8:00 AM: meeting" in reply and (due.hour, due.minute, item["text"]) == (8, 0, "meeting")
    assert due.date() == dt.date.today() + dt.timedelta(days=1)


def _worked(folder, day):
    logs = folder / ".git" / "logs"
    logs.mkdir(parents=True)
    noon = int(dt.datetime.combine(day, dt.time(12)).timestamp())
    (logs / "HEAD").write_text(f"0 1 A B <a@example.com> {noon} +0530\tcommit: x\n", "utf-8")


def test_yesterdays_project(assistant, tmp_path, monkeypatch):
    opened, today = [], dt.date.today()
    monkeypatch.setattr(work, "_repos", lambda: [f for f in tmp_path.iterdir() if (f / ".git").is_dir()])
    monkeypatch.setitem(tools.TOOLS["vscode_open"], "fn", lambda target, project="": opened.append(target) or "asked VS Code to open it")
    assert "can't see any project" in assistant.quick_intent("kal wala project khol de")
    _worked(tmp_path / "shop", today - dt.timedelta(days=1))
    _worked(tmp_path / "blog", today)
    assert "shop" in assistant.quick_intent("kal wala project khol de") and opened == [str(tmp_path / "shop")]
    _worked(tmp_path / "game", today - dt.timedelta(days=1))
    reply = assistant.quick_intent("kal wala project khol de")
    assert "Which one" in reply and "shop" in reply and "game" in reply and len(opened) == 1


def test_in_private_mode_he_says_why_and_keeps_nothing(assistant, ran):
    private.go()
    assert assistant.handle("parso subah 8 baje meeting yaad dila dena")[0].startswith(private.SORRY + ": a reminder has to be saved")
    assert assistant.handle("volume kam kar") == ("Turning it down.", True) and not reminders.saved()
