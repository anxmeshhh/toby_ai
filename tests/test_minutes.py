"""Meeting notes with a pretend microphone and pretend ears: nothing is ever recorded here."""

import json
import time
from types import SimpleNamespace as NS

import pytest
from test_driving import labels, quiet_bar  # noqa: F401
from test_overlay import hud_ov, ov, stub_window_manager  # noqa: F401  (fixtures)

from toby import buddy, chat, core, ears, minutes, private, tasks, tools

LOUD, SILENT = b"\x00\x40" * ears.RATE, b"\x00\x00" * ears.RATE


@pytest.fixture
def room(monkeypatch, tmp_path):
    """room.say("…") is heard in the next part. room.ai is what the AI answers."""
    r = NS(said=[], on=False, ai={"summary": ["The budget is fine."], "decisions": ["Launch in May"],
                                  "todo": [{"who": "Sam", "what": "send the slides", "by": "Friday"}, {"who": "", "what": "book a room", "by": ""}]}, asked=[])
    heard = []

    def sound():
        heard[:] = [r.said.pop(0)] if r.said else []
        return ears.to_wav(LOUD if heard else SILENT)

    class Mic:
        def start(self):
            r.on = True

        def take(self):
            return sound()

        def stop(self):
            r.on = False
            return sound()

    monkeypatch.setattr(ears, "Recorder", Mic)
    monkeypatch.setattr(ears, "_offline", lambda wav: heard[0])
    monkeypatch.setattr(ears, "transcribe", lambda *a, **k: pytest.fail("the sound went to Groq"))
    monkeypatch.setattr(minutes, "PART", 0.01)
    monkeypatch.setattr(minutes, "_now", None)
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path)
    monkeypatch.setattr(minutes, "ask_ai", lambda system, data, n: r.asked.append(data) or NS(message=NS(content="Here: " + json.dumps(r.ai))))
    yield r
    minutes.stop()


def until(check, seconds=5):
    end = time.time() + seconds
    while not check() and time.time() < end:
        time.sleep(0.01)
    assert check()


def test_from_the_first_word_to_the_file(assistant, room, tmp_path):
    said = assistant.handle("Take notes in this meeting")[0]
    assert "stays on this PC" in said and "Tell the others" in said and room.on
    room.said += ["we launch in May", "Sam sends the slides by Friday"]
    until(lambda: minutes.current() and len(minutes.current().lines) == 2)
    file, = tmp_path.glob("Meeting *.md")
    assert "we launch in May" in file.read_text("utf-8")  # there already, if the PC stops now
    said = assistant.handle("stop the notes")[0]
    assert not room.on and said.startswith("The budget is fine. To do: send the slides; book a room.") and str(file) in said
    text = file.read_text("utf-8")
    assert "- [ ] send the slides (Sam, by Friday)\n- [ ] book a room\n" in text and "## Decided\n\n- Launch in May" in text
    assert text.count("we launch in May") == 1 and "said" in room.asked[0]


def test_without_a_summary_the_words_are_safe(assistant, room, tmp_path, monkeypatch):
    monkeypatch.setattr(minutes, "ask_ai", lambda *a: (_ for _ in ()).throw(ConnectionError()))
    assistant.handle("start meeting notes")
    room.said.append("hello all")
    until(lambda: minutes.current().lines)
    said = assistant.handle("the meeting is over")[0]
    assert "couldn't make the summary" in said and "hello all" in next(tmp_path.glob("*.md")).read_text("utf-8")


def test_what_you_wrote_in_the_file_stays(room, tmp_path):
    minutes.start()
    room.said.append("first point")
    until(lambda: minutes.current().lines)
    file = minutes.current().path
    file.write_text(file.read_text("utf-8") + "my own remark\n", "utf-8")
    minutes.finish()
    assert "my own remark" in file.read_text("utf-8") and "## To do" in file.read_text("utf-8")


def test_going_private_ends_it_at_once_and_keeps_no_more(room, tmp_path):
    minutes.start()
    room.said.append("open words")
    until(lambda: minutes.current().lines)
    private.go()
    until(lambda: not room.on)
    room.said.append("secret words")
    said = minutes.finish()
    assert "secret" not in next(tmp_path.glob("*.md")).read_text("utf-8") and "don't make a summary" in said and room.asked == []
    assert minutes.start() == private.NO_MIC and not room.on


def test_nothing_heard_leaves_no_file(room, tmp_path):
    minutes.start()
    assert "heard nothing" in minutes.finish() and not list(tmp_path.glob("*.md")) and minutes.finish() == ""


def test_the_stop_button_and_his_answer(room, monkeypatch):
    told = []
    monkeypatch.setattr(buddy, "notify", lambda text, *a, **k: told.append(text))
    minutes.start()
    room.said.append("one thing")
    until(lambda: minutes.current().lines)
    minutes.stop()  # what the button does
    for _ in range(3):
        minutes.tick()
    until(lambda: told)
    time.sleep(0.05)
    assert len(told) == 1 and "The budget is fine." in told[0]


def test_a_long_meeting_goes_to_the_ai_in_parts_and_no_job_is_lost(room):
    found = minutes.summary([f"09:{i % 60:02} " + "words " * 60 for i in range(60)])
    assert len(room.asked) == 4 and "parts" in room.asked[-1] and len(found["todo"]) == 6
    assert minutes._read(NS(message=NS(content='{"summary": ["see [this](http://x.y) <img src=a>"]}')))["summary"] == ["see this"]


def test_never_from_far_away(room, assistant, monkeypatch):
    monkeypatch.setattr(tasks._local, "task", tasks.Task(1, "x", afar=True), raising=False)
    assert "at the PC" in core.Assistant._minutes(assistant, "on") and not room.on


@pytest.mark.parametrize("text, meeting, wanted", [("take notes", False, None), ("take notes", True, "on"), ("take meeting notes", False, "on"),
                                                   ("take notes during the lecture", False, "on"), ("write down everything they say in this meeting", False, "on"),
                                                   ("stop the notes", False, None), ("make notes about space", True, None)])
def test_what_you_say(monkeypatch, text, meeting, wanted):
    monkeypatch.setattr(chat, "in_meeting", lambda: meeting)
    monkeypatch.setattr(minutes, "_now", None)
    assert minutes.understand(text) == wanted


def test_the_bar_shows_it_with_a_stop_button(ov, quiet_bar, room):  # noqa: F811
    ov.visible = False
    minutes.start()
    ov._show_driving()
    assert labels(ov.drive_row) == ["●  Taking notes, microphone on", "0 min, 0 words"] and quiet_bar == ["up"]
    minutes.stop()
    ov._show_driving()
    assert not ov.drive_row.winfo_children()
