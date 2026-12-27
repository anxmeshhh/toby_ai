"""Nothing that's saved gets lost: a full disk, a damaged file, a stop halfway, several tasks saving at once."""

import datetime as dt
import json
import threading
from pathlib import Path

import numpy as np
import pytest
from test_brain import FakeGroq, answer

from toby import automations, config, core, living, memory, recipes, reminders, semantic, setups, tools


@pytest.fixture
def full_disk(monkeypatch):
    """Once on: half of what's written lands, then the disk is full."""
    def on():
        def write(self, data, *how, **options):
            with open(self, "wb") as f:
                f.write((data.encode() if isinstance(data, str) else data)[: len(data) // 2])
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(Path, "write_text", write)
        monkeypatch.setattr(Path, "write_bytes", write)
    return on


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path)
    return tmp_path


# ---- damaged files ---------------------------------------------------------------------------------

@pytest.mark.parametrize("which", ["reminders", "automations", "recipes", "living", "setups"])
def test_a_damaged_file_is_kept_when_something_new_is_saved(which):
    file, first, save = {
        "reminders": (reminders.FILE, [{"at": 9e9, "text": "ONE"}], lambda: reminders.add(dt.datetime(2030, 1, 1), "two")),
        "automations": (automations.RULES_FILE, [{"id": "ONE", "trigger": "time", "value": "18:00", "does": "x", "paused": False}],
                        lambda: automations._add({"id": "two"})),
        "recipes": (recipes.RECIPES_FILE, {"ONE": {"text": "ONE", "steps": [["open_app", {}]], "last": 1, "failed": 0}},
                    lambda: recipes._save({**recipes.saved(), "two": {"last": 2, "steps": [1]}})),
        "living": (living.LIVING_FILE, {"items": [{"id": "ONE"}]}, lambda: living.put_back({"id": "two"})),
        "setups": (setups.SETUPS_FILE, {"ONE": {"windows": [1]}}, lambda: setups._change({"two": {"name": "two", "windows": [1]}})),
    }[which]
    config.ensure_home()
    file.write_text(json.dumps(first)[:-1], "utf-8")  # cut off: the PC went off while it was written
    automations._rules, config.damaged[:] = None, []
    save()
    kept, = config.HOME.glob(f"{file.stem}.damaged-*")
    assert "ONE" in kept.read_text("utf-8") and "two" in file.read_text("utf-8") and config.damaged == [kept.name]


@pytest.mark.parametrize("inside", ["[1]", "{", "", "\ufeff{"])
def test_a_damaged_config_is_no_crash(inside):
    config.ensure_home()
    config.CONFIG_FILE.write_text(inside, "utf-8")
    assert config.load() == config.DEFAULTS and list(config.HOME.glob("config.damaged-*"))


def test_notepads_invisible_first_sign_is_no_damage():
    config.save({**config.DEFAULTS, "voice": False})
    config.CONFIG_FILE.write_bytes(b"\xef\xbb\xbf" + config.CONFIG_FILE.read_bytes())
    assert config.load()["voice"] is False


# ---- a full disk -----------------------------------------------------------------------------------

def test_a_full_disk_keeps_your_settings(cfg, full_disk):
    config.save({**cfg, "write_actions": "ask", "permissions": {"run_command": "off"}})
    full_disk()
    with pytest.raises(OSError):
        config.save({**cfg, "voice": False})
    now = config.load()
    assert now["write_actions"] == "ask" and now["permissions"] == {"run_command": "off"}
    assert not list(config.HOME.glob("*.new"))


@pytest.mark.parametrize("name", ["plan.txt", "plan.docx"])
def test_a_full_disk_keeps_the_old_document(assistant, desktop, full_disk, name):
    assistant.run_tool("desktop_doc", {"action": "create", "name": name, "text": "my old words " * 50})
    before = (desktop / name).read_bytes()
    full_disk()
    assert assistant.run_tool("desktop_doc", {"action": "replace", "name": name, "text": "new " * 50}).startswith("error")
    assert [p.name for p in desktop.iterdir()] == [name] and (desktop / name).read_bytes() == before


def test_a_full_disk_keeps_a_living_document(desktop, full_disk):
    doc = desktop / "diary.md"
    doc.write_text("my own words\n" * 100, "utf-8")
    made = living.add_part(doc, "abc", "summary")
    before = doc.read_bytes()
    full_disk()
    with pytest.raises(OSError):
        living.write_part(doc, "abc", "new summary", made)
    assert doc.read_bytes() == before


# ---- several at once -------------------------------------------------------------------------------

def test_reading_the_settings_while_they_are_saved_never_gives_the_defaults(cfg):
    cfg.update(write_actions="ask", rewind_exclude=["x" * 50] * 200)
    config.save(cfg)
    stop, seen = threading.Event(), set()

    def read():
        while not stop.is_set():
            seen.add(config.load()["write_actions"])

    reader = threading.Thread(target=read)
    reader.start()
    for _ in range(60):
        config.save(cfg)
    stop.set()
    reader.join()
    assert seen == {"ask"}


def test_tasks_at_the_same_time_count_all_their_tokens():
    def add():
        for _ in range(20):
            config.add_usage(1000, "m")

    threads = [threading.Thread(target=add) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert config.usage_today()["tokens"] == 60_000 and config.usage_today()["models"]["m"]["calls"] == 60


# ---- the search index ------------------------------------------------------------------------------

@pytest.mark.parametrize("size", [100, 0])
def test_a_cut_off_index_does_not_stop_toby(cfg, events, size):
    memory.remember("my exam is on Friday")
    file = semantic.DIR / "memory.npz"
    file.write_bytes(file.read_bytes()[:size])
    semantic._indexes.clear()
    toby = core.Assistant(cfg, events)
    toby.brain.client = FakeGroq(answer("On Friday."), answer("On Friday."))
    assert toby.handle("when is that exam of mine again") == ("On Friday.", True)
    assert toby.handle("so which day was it now") == ("On Friday.", True)
    assert (semantic.DIR / "memory.npz.damaged").exists()


def test_the_index_from_before_had_two_files():
    memory.remember_chat("my exam", "good luck")
    ix = semantic.index("memory")
    np.savez(ix.path, v=ix.vectors)
    ix.old.write_text(json.dumps(ix.items), "utf-8")
    semantic._indexes.clear()
    memory.remember_chat("new", "yes")
    semantic._indexes.clear()
    assert len(memory.chats()) == 2 and not ix.old.exists()
