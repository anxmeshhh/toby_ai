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
    (["make it louder", "turn the volume up", "raise the sound", "I can't hear it", "it's too quiet"],
     "media_keys", {"action": "volume_up"}, "Turning it up."),
    (["mute the sound", "silence the audio", "mute"], "media_keys", {"action": "mute"}, "Muted."),
    (["pause the music", "pause the song", "stop the music"], "media_keys", {"action": "pause"}, "Pressed play/pause."),
    (["resume the music", "play the music again"], "media_keys", {"action": "play"}, "Pressed play/pause."),
    (["skip this song", "next track", "play the next song"], "media_keys", {"action": "next"}, "Skipping."),
    (["previous song", "play the previous song", "go back a track", "play the last song again"],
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
    "photos": "gallery, my photos and pictures",
    "teams": "work meetings and chat",
    "discord": "chat with friends, voice channels",
    "whatsapp": "messages, text my friends",
    "terminal": "command line, terminal, shell",
}
APP_MIN = 0.80  # real model: app requests 0.84+, "open the pod bay doors" 0.75
NOT_APPS = re.compile(r"\b(folder|file|files|tab|site|website|page|url|link)\b|\bcode at\b|\bin (vs ?code|visual studio code)\b|\.\w{2,4}\b")

# Close to a key's examples, but not that key: a "don't", an amount, a question, another thing than the sound, or a song to find
NOT_A_KEY = re.compile(r"\d|%|^(?:is|are)\b|\b(?:don['’]?t|not|never|what|what's|which|who|when|why|how|chat|tab|call|group|text|add|un\w+|mic|microphone|notifications?|timer|playlist|liked?|loop|repeat|bigger|smaller|off)\b"
                       r"|^(?:play|start)\b(?!.*\b(?:next|previous|last|again)\b)")
WAY = {"next": re.compile(r"\b(?:previous|back|last)\b"), "previous": re.compile(r"\b(?:next|skip)\b"),
       "pause": re.compile(r"\b(?:play|resume|start|continue)\b"), "play": re.compile(r"\b(?:pause|stop)\b")}
# Words that say nothing about which app: "open it" shares only these with an example
_SMALL = set("the a an my me i it this that in on of to for and is are app apps window windows open launch start bring thing something".split())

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
                    targets.append(("action", tool, args, reply, set()))
            for app, desc in APPS.items():
                for part in desc.split(", "):
                    texts.append(f"open {part}")
                    targets.append(("app", "open_app", {"name": app}, f"Opening {app.title()}.", _words(part)))
            _table = (semantic.embed(texts), targets)
    return _table


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z]{2,}", text.lower())) - _SMALL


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
        kind, tool, args, reply, words = targets[i]
        other_way = WAY.get(args.get("action"))
        if kind == "action" and scores[i] >= ACTION_MIN and not NOT_A_KEY.search(t) and not (other_way and other_way.search(t)):
            return tool, args, reply, float(scores[i])
        if kind == "app" and opening and scores[i] >= APP_MIN and words & _words(t):
            return tool, args, reply, float(scores[i])
    return None
