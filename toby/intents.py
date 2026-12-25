"""Understand common commands by meaning, without the AI (no tokens, ~5 ms).

    "make it quieter"                 → volume down
    "skip this track"                 → next song
    "open the thing I write code in"  → VS Code

Each action has a few example phrasings; each app has a short description. They are
embedded once per run, and a request is matched to the closest one. Only a confident
match is acted on (thresholds checked against the real model); anything else goes on
to the AI as before. Apps are only opened when the request starts with open/launch.
"""

from __future__ import annotations

import re
import threading

import numpy as np

from . import semantic

# (phrasings, tool, arguments, what Toby says)
ACTIONS = [
    (["make it quieter", "turn the volume down", "lower the sound", "it's too loud"],
     "media_keys", {"action": "volume_down"}, "Turning it down."),
    (["make it louder", "turn the volume up", "raise the sound", "I can't hear it"],
     "media_keys", {"action": "volume_up"}, "Turning it up."),
    (["mute the sound", "silence the audio", "mute"], "media_keys", {"action": "mute"}, "Muted."),
    (["pause the music", "pause the song", "resume the music", "play the music again"],
     "media_keys", {"action": "play_pause"}, "Pressed play/pause."),
    (["skip this song", "next track", "play the next song"], "media_keys", {"action": "next"}, "Skipping."),
    (["previous song", "go back a track", "play the last song again"],
     "media_keys", {"action": "previous"}, "Going back."),
]
ACTION_MIN = 0.82  # real model: commands 0.87+, look-alikes ("how loud is a jet engine") <= 0.72

# app name (as open_app knows it) → what people call it
APPS = {
    "vs code": "code editor, the app I write code in, programming",
    "spotify": "music player, listen to songs",
    "chrome": "web browser, the internet",
    "word": "word processor, write a document or a letter",
    "excel": "spreadsheet, tables and numbers",
    "powerpoint": "slides, make a presentation",
    "notepad": "plain text editor, quick notes",
    "calculator": "calculator, do some maths",
    "file explorer": "my files and folders",
    "settings": "windows settings, system preferences",
    "outlook": "email, my mail",
    "calendar": "my calendar, schedule and meetings",
    "task manager": "see what's running, kill a frozen app",
    "camera": "webcam, take a photo",
    "teams": "work meetings and chat",
    "discord": "chat with friends, voice channels",
    "whatsapp": "messages, text my friends",
    "terminal": "command line, terminal, shell",
}
APP_MIN = 0.80  # real model: app requests 0.84+, "open the pod bay doors" 0.75
NOT_APPS = re.compile(r"\b(folder|file|files|tab|site|website|page|url|link)\b|\bcode at\b|\bin (vs ?code|visual studio code)\b|\.\w{2,4}\b")

_lock = threading.Lock()
_table: tuple[np.ndarray, list[tuple]] | None = None


def _build() -> tuple[np.ndarray, list[tuple]]:
    global _table
    with _lock:
        if _table is None:
            texts, targets = [], []
            for phrasings, tool, args, reply in ACTIONS:
                for p in phrasings:
                    texts.append(p)
                    targets.append(("action", tool, args, reply))
            for app, desc in APPS.items():
                for part in desc.split(", "):
                    texts.append(f"open {part}")
                    targets.append(("app", "open_app", {"name": app}, f"Opening {app.title()}."))
            _table = (semantic.embed(texts), targets)
    return _table


def match(text: str) -> tuple[str, dict, str, float] | None:
    """(tool, args, reply, score) for a confident match, else None."""
    if not semantic.available():
        return None
    t = text.lower().strip().rstrip(".!?")
    try:
        vectors, targets = _build()
        q = semantic.embed([t])[0]
    except semantic.SemanticUnavailable:
        return None
    scores = vectors @ q
    opening = bool(re.match(r"(open|launch|start|fire up|bring up)\b", t)) and not NOT_APPS.search(t)
    for i in np.argsort(-scores)[:3]:
        kind, tool, args, reply = targets[i]
        if kind == "action" and scores[i] >= ACTION_MIN:
            return tool, args, reply, float(scores[i])
        if kind == "app" and opening and scores[i] >= APP_MIN:
            return tool, args, reply, float(scores[i])
    return None
