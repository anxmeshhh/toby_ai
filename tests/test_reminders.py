"""Saved reminders and timers: none is lost, none is said twice. The clock, the bar and the person are fakes."""

import json

import pytest

from toby import buddy, config, reminders, tools


def twins(*items):
    """A file as Toby saved it before reminders had numbers."""
    config.ensure_home()
    reminders.FILE.write_text(json.dumps(list(items)), "utf-8")
    return reminders.FILE.read_bytes()


# ---- each has its own number -------------------------------------------------------------

def test_deleting_one_of_two_identical_reminders_leaves_its_twin():
    same = {"at": 9e9, "text": "pay the rent"}
    reminders.put(dict(same))
    back = reminders.put(dict(same))
    first, second = reminders.saved()
    assert first["id"] != second["id"]
    back()
    assert reminders.saved() == [first]


def test_cancel_by_words_takes_one_twin_and_undo_brings_that_one_back():
    for _ in range(2):
        reminders.put({"at": 9e9, "text": "pay the rent"})
    before = reminders.saved()
    tools.set_timer(action="cancel", label="rent reminder")
    [left] = reminders.saved()
    buddy.take_undo()()
    assert left in before and sorted(i["id"] for i in reminders.saved()) == sorted(i["id"] for i in before)


def test_an_old_file_is_converted_once_and_kept():
    old = twins({"at": 9e9, "text": "a"}, {"at": 9e9, "text": "a"}, {"at": 8e9, "text": "naïve"})
    found = reminders.saved()
    assert [(i["at"], i["text"]) for i in found] == [(9e9, "a"), (9e9, "a"), (8e9, "naïve")]
    assert len({i["id"] for i in found}) == 3
    copy = config.HOME / "reminders.before-ids.json"
    assert copy.read_bytes() == old
    converted = reminders.FILE.read_bytes()
    assert reminders.saved() == found and reminders.FILE.read_bytes() == converted and copy.read_bytes() == old


def test_a_file_that_cannot_be_read_now_is_not_emptied(monkeypatch):
    reminders.put({"at": 9e9, "text": "one"})

    def locked(path, kind):
        raise PermissionError(path)

    with monkeypatch.context() as m:
        m.setattr(config, "_saved", locked)
        with pytest.raises(OSError):
            reminders.put({"at": 9e9, "text": "two"})
    assert [i["text"] for i in reminders.saved()] == ["one"]


def test_an_old_file_on_a_full_disk_keeps_the_same_numbers(monkeypatch):
    twins({"at": 9e9, "text": "a"}, {"at": 9e9, "text": "a"})
    with monkeypatch.context() as m:
        m.setattr(config, "write_file", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
        assert reminders.saved() == reminders.saved() and len({i["id"] for i in reminders.saved()}) == 2
