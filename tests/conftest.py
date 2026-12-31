"""Shared test setup.

Two safety rules for every test:
  1. Toby's settings folder points at a throwaway temp folder (TOBY_HOME), set
     *before* `toby` is imported, because config.py reads it at import time.
  2. Nothing real happens on the PC: launching apps, opening the browser, key
     presses, locking, PowerShell... are all swapped for fakes that just record
     what would have happened (the `pc` fixture).
"""

from __future__ import annotations

import os
import re
import shutil
import tempfile
from types import SimpleNamespace

import pytest

_HOME = tempfile.mkdtemp(prefix="toby-test-")
os.environ["TOBY_HOME"] = _HOME
os.environ.pop("GROQ_API_KEY", None)

import keyring  # noqa: E402
from keyring.backend import KeyringBackend  # noqa: E402
from keyring.errors import PasswordDeleteError  # noqa: E402


class FakeKeyring(KeyringBackend):
    """Credential Manager in a dict. Set before toby is imported: tests never open the real one."""

    priority = 1
    saved: dict[tuple[str, str], str] = {}

    def get_password(self, service, username):
        return self.saved.get((service, username))

    def set_password(self, service, username, password):
        self.saved[service, username] = password

    def delete_password(self, service, username):
        if self.saved.pop((service, username), None) is None:
            raise PasswordDeleteError("not found")


keyring.set_keyring(FakeKeyring())

from toby import (  # noqa: E402  (must come after TOBY_HOME and the keyring are set)
    automations,
    away,
    buddy,
    carry,
    chat,
    config,
    connectors,
    cursor,
    driving,
    focus,
    journal,
    kokoro,
    learn,
    leaving,
    phones,
    private,
    reminders,
    rewind,
    second,
    setups,
    shield,
    sounds,
    tasks,
    tools,
    tricks,
    turn,
    uia,
    watching,
    winapi,
    work,
)
from toby.apps import spotify  # noqa: E402
from toby.connectors import company, oauth  # noqa: E402

FAKE_APPS = [
    ("Spotify", "SpotifyAB.SpotifyMusic!Spotify"),
    ("WhatsApp", "WhatsAppDesktop!App"),
    ("Visual Studio Code", "Microsoft.VisualStudioCode"),
    ("Word", "Microsoft.Office.WINWORD.EXE.15"),
    ("Windows PowerShell", "{1AC14E77}\\powershell.exe"),
]


@pytest.fixture(autouse=True)
def clean_home():
    """Every test starts with an empty settings folder."""
    journal.close()  # Windows doesn't delete a file that's open
    shutil.rmtree(_HOME, ignore_errors=True)
    os.makedirs(_HOME, exist_ok=True)
    config.damaged.clear()
    yield


@pytest.fixture(autouse=True)
def pc(monkeypatch):
    """Record PC side effects instead of doing them."""
    log = SimpleNamespace(launched=[], opened=[], browser=[], keys=[], locked=0, popen=[], run=[])

    monkeypatch.setattr(tools, "app_index", lambda refresh=False: FAKE_APPS)
    monkeypatch.setattr(tools, "launch", lambda kind, target: log.launched.append((kind, target)))
    monkeypatch.setattr(private.webbrowser, "open", lambda url: log.browser.append(url))
    monkeypatch.setattr(tools.os, "startfile", lambda p: log.opened.append(str(p)))
    monkeypatch.setattr(tools, "_press", lambda vk, times=1: log.keys.append((vk, times)))

    def fake_popen(cmd, *a, **k):
        log.popen.append(cmd)
        return SimpleNamespace(pid=0, returncode=0, communicate=lambda timeout=None: (b"fake output", b""))

    monkeypatch.setattr(tools.subprocess, "Popen", fake_popen)

    def fake_run(cmd, **kwargs):
        log.run.append(cmd)
        return SimpleNamespace(returncode=0, stdout=b"fake output", stderr=b"")

    monkeypatch.setattr(tools.subprocess, "run", fake_run)

    def lock():
        log.locked += 1

    monkeypatch.setattr(tools, "ctypes", SimpleNamespace(windll=SimpleNamespace(
        user32=SimpleNamespace(LockWorkStation=lock))))
    monkeypatch.setattr(winapi, "user32", None)  # no test can reach the real windows or clipboard
    monkeypatch.setattr(winapi, "text_box", lambda hwnd: 0)
    monkeypatch.setattr(winapi, "kernel32", None)
    monkeypatch.setattr(winapi, "dwmapi", None)
    monkeypatch.setattr(winapi, "shell32", None)  # nor the real recycle bin
    monkeypatch.setattr(winapi, "gdi32", None)  # nor take a picture
    monkeypatch.setattr(winapi, "app_windows", lambda: [])
    monkeypatch.setattr(winapi, "family", lambda hwnd: [hwnd])
    monkeypatch.setattr(winapi, "explorer_folders", lambda: {})
    monkeypatch.setattr(spotify, "window", lambda: None)  # not the real Spotify either
    monkeypatch.setattr(rewind, "_day", "")
    monkeypatch.setattr(rewind, "_entries", [])
    monkeypatch.setattr(rewind, "_open", False)
    monkeypatch.setattr(rewind, "_changed", False)
    monkeypatch.setattr(rewind, "_looked", 0.0)
    monkeypatch.setattr(rewind, "_saved", 0.0)
    monkeypatch.setattr(rewind, "_browsers", lambda: setups.BROWSERS)
    monkeypatch.setattr(leaving, "_folder", lambda: config.HOME)  # not the real Downloads folder
    monkeypatch.setattr(uia, "_automation", None)  # and no test can read a real window
    monkeypatch.setattr(uia, "cursor", lambda: None)
    monkeypatch.setattr(uia, "needs_you", lambda hwnd: "")
    monkeypatch.setattr(uia, "private", lambda hwnd, exe: False)  # when it can't look, it says yes
    monkeypatch.setattr(winapi, "note_front", lambda: None)
    monkeypatch.setattr(winapi, "leave_keyboard", lambda hwnd, on=True: None)
    monkeypatch.setattr(winapi, "last_window", 0)
    monkeypatch.setattr(winapi, "front", lambda: 0)
    monkeypatch.setattr(winapi, "front_window", lambda: None)  # nobody at the keyboard, nothing open
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 999.0)
    monkeypatch.setattr(away, "_since", 0.0)
    monkeypatch.setattr(away, "report", None)
    monkeypatch.setattr(winapi, "escape_pressed", lambda: False)
    monkeypatch.setattr(winapi, "locked", lambda: False)
    monkeypatch.setattr(winapi, "window_names", lambda: [])
    monkeypatch.setattr(winapi, "place", lambda hwnd: None)
    monkeypatch.setattr(cursor.Cursors, "show", lambda self, private: None)  # the bar's clock never puts one on the screen
    monkeypatch.setattr(winapi, "mic_in_use", lambda: False)
    monkeypatch.setattr(winapi, "less_motion", lambda: False)  # not what this PC is set to
    log.sounds = []
    monkeypatch.setattr(sounds, "play", lambda name, cfg: log.sounds.append(name))  # never a real one
    monkeypatch.setattr("toby.buddy._late", lambda: False)  # the tests also run at night
    monkeypatch.setattr(driving, "show_first", False)  # the bar turns it on; no test waits for an outline
    monkeypatch.setattr(driving, "watch_typing", False)  # same
    monkeypatch.setattr(tools, "_launched", float("-inf"))  # no app was opened just now
    driving.new_step()  # forget which window an earlier test came from
    private.reset()
    buddy.start(None)
    reminders.reset()
    phones.reset()
    chat.reset()
    monkeypatch.setattr(chat, "_wants_lines", lambda cfg: False)  # no test asks the real AI for something to say
    learn.reset()
    tricks._found.clear()
    for name, fresh in (("_rules", None), ("_run", None), ("_open", None), ("_last", 0.0), ("_due", []), ("_ran", {}),
                        ("_low", set())):
        monkeypatch.setattr(automations, name, fresh)
    monkeypatch.setattr(focus, "_session", None)
    monkeypatch.setattr(work, "_session", None)
    monkeypatch.setattr(work, "_waiting", None)
    monkeypatch.setattr(work, "_loop", lambda session: None)
    monkeypatch.setattr(buddy, "at_break", None)
    monkeypatch.setattr(buddy, "asked_at", None)
    monkeypatch.setattr(focus, "_loop", lambda session: None)
    monkeypatch.setattr(buddy, "focus_until", 0.0)
    shield.reset()
    carry.reset()
    return log


@pytest.fixture(autouse=True)
def vault(monkeypatch):
    """Nothing connected, and no network for connectors. Returns what's in the fake Credential Manager."""
    def no_network(request, timeout=None):
        raise AssertionError(f"tests must not use the network: {request}")

    def no_ollama(*a, **k):
        raise second.Refused("The brain on this PC isn't running.")

    monkeypatch.setattr(oauth, "urlopen", no_network)
    monkeypatch.setattr(watching, "urlopen", no_network)
    monkeypatch.setattr(kokoro, "available", lambda: False)  # never load or download the voice model
    monkeypatch.setattr(kokoro, "install", lambda: pytest.fail("tests must not install packages"))
    monkeypatch.setattr(kokoro, "urlopen", no_network)
    monkeypatch.setattr(turn, "fetch", lambda: None)
    monkeypatch.setattr(second, "_ollama", no_ollama)
    monkeypatch.setattr(second, "_seen", (0.0, []))
    monkeypatch.setattr(second, "getting", {})
    monkeypatch.setattr(second, "_used", ("", 0.0))
    FakeKeyring.saved.clear()
    company._access.clear()
    yield FakeKeyring.saved
    FakeKeyring.saved.clear()
    connectors.refresh()
    for w in tasks.watches.active():
        tasks.watches.cancel(w.id)


@pytest.fixture
def cfg():
    c = config.load()
    c["groq_api_key"] = "test-key"
    c["user_name"] = "Tester"
    c["write_actions"] = "ask"  # the stricter choice, so tests see every question; the default is "auto"
    return c


class FakeEvents:
    """Stands in for the on-screen bar: records what Toby would show."""

    def __init__(self, allow: bool = True):
        self.allow = allow
        self.log: list[tuple] = []
        self._ids = 0

    def thinking(self, on):
        self.log.append(("thinking", on))

    def waiting(self, seconds, why):
        self.log.append(("waiting", seconds, why))

    def action_start(self, desc):
        self._ids += 1
        self.log.append(("start", desc))
        return self._ids

    def action_end(self, aid, ok, note):
        self.log.append(("end", ok, note))

    def confirm(self, question):
        self.log.append(("confirm", question))
        return self.allow

    def kinds(self):
        return [e[0] for e in self.log]


@pytest.fixture
def events():
    return FakeEvents()


@pytest.fixture
def unrecognised(monkeypatch):
    """A trick that tricks.py doesn't know, as in another language: only the rules behind it are left."""
    monkeypatch.setattr(tricks, "TRICK", re.compile("(?!)"))


@pytest.fixture
def hidden_hud(monkeypatch):
    """Make the HUD's window stay hidden: no full screen, no focus stealing during tests."""
    import tkinter as tk

    from toby import hud

    class HiddenTop(tk.Toplevel):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.withdraw()

        def attributes(self, *a):
            if a[:1] != ("-fullscreen",):
                return super().attributes(*a)

        def focus_force(self):
            pass

        # a fixed 1080p screen, so layouts match on any PC or CI runner (GitHub's is 1024x768)
        def winfo_screenwidth(self):
            return 1920

        def winfo_screenheight(self):
            return 1080

    monkeypatch.setattr(hud.tk, "Toplevel", HiddenTop)


@pytest.fixture
def assistant(cfg, events):
    from toby import core

    a = core.Assistant(cfg, events)

    def no_ai(text):
        raise AssertionError(f"AI should not be called for: {text}")

    a.brain.ask = no_ai
    return a


@pytest.fixture(autouse=True)
def fake_embeddings(monkeypatch):
    """Tests never download the embedding model: words are hashed into a vector, so
    texts sharing words are 'similar'. Enough to test the plumbing, not the model."""
    import re
    import zlib

    import numpy as np

    from toby import semantic

    def embed(texts, background=False):
        out = np.zeros((len(texts), semantic.DIMS), np.float32)
        for row, text in enumerate(texts):
            for word in re.findall(r"[a-z0-9]+", text.lower()):
                out[row, zlib.crc32(word.encode()) % semantic.DIMS] += 1
        return out / np.clip(np.linalg.norm(out, axis=1, keepdims=True), 1e-9, None)

    monkeypatch.setattr(semantic, "embed", embed)
    monkeypatch.setattr(semantic, "available", lambda: True)
    monkeypatch.setattr(semantic, "DIR", semantic.config.HOME / "vectors")
    semantic._indexes.clear()
    yield
    semantic._indexes.clear()


@pytest.fixture(autouse=True)
def collect_on_main_thread():
    """Free each test's Tk windows here, on the main thread. Otherwise Python's cycle
    collector may free them later on a worker thread, and Tk aborts (0x80000003)."""
    import gc

    gc.disable()  # as in the app: no collection on worker threads mid-test
    yield
    gc.collect()
    gc.enable()
