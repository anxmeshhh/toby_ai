"""Where Toby keeps its settings and state.

Everything lives in %USERPROFILE%\\.toby (outside the repo, so your API key is never committed):
  config.json  settings (Groq key, model, voice)
  toby.pid     id of the running Toby (the supervisor), so `toby stop` / `toby status` can find it
  stop.signal  created by `toby stop`; the running Toby sees it and goes to sleep
  show.signal  created by `toby start` when Toby is already running: pops the bar up
  bar.ready    written by the bar once its window is up (so `toby start` knows)
  window.json  where you last dragged the on-screen bar
  toby.log     what the on-screen bar did (it has no console to print errors to)
  usage.json   AI tokens used today (Toby stops calling the AI past the daily budget)
  notes.md     notes you ask Toby to take
  about-you.md, about-you.json  what Toby knows about you, for you to read and change; and when and how he learned it
  actions.json everything Toby did, when, and who allowed it
  agents.json  the coding agents Toby started (pro mode)
  project.txt  the project folder you used last, in VS Code or with Claude Code
  automations.json  your rules: "whenever X, do Y"
  focus.json   the apps and sites you blocked last time you focused
  recipes.json jobs that worked, so they need no AI next time
  corrections.json  what you meant when you said "no, I meant …"
  rewind/      which windows you were in, encrypted, 7 days; only if you turned Rewind on
  chat.json    when Toby last started a chat, about what, how many today; your plan for tomorrow; and in a few words what
               earlier chats were about
  work.json    work mode: per project the last sessions, with the goal, what was done, decided and next
  setups.json  the window setups you saved ("study mode")
  private      only there while Toby is private (private.py)
  buddy.json   suggestions made today, and the ones you answered Not now
  journal.db   what Toby is in the middle of, for after a crash; and for "undo that" the versions of files from before, encrypted
  handoff.json ids of the notes from your phone that are done
  phones.json, phone_log.json  the phones you let in, and when they did something (door.py)
  reminders.json, promises.json  reminders you said yes to, and promises Toby may still offer one for
"""

from __future__ import annotations

import copy
import datetime as dt
import functools
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

import psutil

log = logging.getLogger("toby.config")

HOME = Path(os.environ.get("TOBY_HOME", Path.home() / ".toby"))
CONFIG_FILE = HOME / "config.json"
PID_FILE = HOME / "toby.pid"
STOP_FILE = HOME / "stop.signal"
SHOW_FILE = HOME / "show.signal"
HUD_FILE = HOME / "hud.signal"  # `toby hud` asks the running bar to open the dashboard
READY_FILE = HOME / "bar.ready"
LOG_FILE = HOME / "toby.log"
USAGE_FILE = HOME / "usage.json"
HISTORY_FILE = HOME / "usage_history.json"  # one entry per day, for the HUD's Usage page
DECISIONS_FILE = HOME / "decisions.json"  # Allow/Deny answers, for the HUD's Approvals page
NOTES_FILE = HOME / "notes.md"
CLIENTS_FILE = HOME / "oauth_clients.json"  # IDs of your own sign-in apps (secrets go to Credential Manager)

DEFAULTS = {
    "groq_api_key": "",
    "model": "openai/gpt-oss-120b",
    "brain": "auto",  # who thinks: "smart" (Groq), "unlimited" (a model on this PC, second.py) or "auto" (Groq, then this PC)
    "second_model": "",  # which model on this PC; "" = the first one of second.SUGGESTED that is here
    "voice": True,
    "voice_engine": "natural",  # "natural" (Kokoro, see kokoro.py), "phonon", "windows" or, only by hand in config.json, "groq" (orpheus.py)
    "natural_voice": "af_heart",  # which natural voice, or a mix: "af_heart+bf_emma@30" is 30% Emma
    "groq_voice": "hannah",  # which of Groq's expressive voices
    "phonon_voice": "zoey",  # which voice of Phonon, an extra one on this PC (phonon.py)
    "voice_name": "",  # part of an installed voice's name, e.g. "Zira"; empty = Windows default
    "voice_rate": 1,  # -10 (slow) .. 10 (fast)
    "quiet_hours": "22:00",  # from then until 7:00 Toby speaks quieter and slower; "" = off
    "user_name": "",
    "answers": "short",  # how he talks (manner.py): "short" or "long"; never what he may do
    "tone": "relaxed",  # "relaxed" or "formal"
    "humor": "on",  # "on" or "off"
    # Groq's free tier allows ~200K tokens/day on gpt-oss-120b; stay safely under it.
    "daily_token_budget": 150_000,
    "hotkey": "ctrl+space",  # shows/hides the bar; see overlay.HOTKEYS for the choices
    "main_screen": "hud",
    "explain_key": True,  # Ctrl+Alt+W in any app: Toby explains what's in that window (overlay.EXPLAIN_KEY)
    "hud_after_open": "corner",  # after Toby opens an app/site/file: "corner" (shrink), "full" (stay), "hide"  # what the hotkey opens: "hud" (full screen) or "bar" (small floating bar)
    "write_actions": "auto",  # steps that change something (close an app, edit a file): "auto", or "ask" first
    "ask_messages": False,  # True: nobody in "send_at_once" counts (from before that list was there)
    "send_at_once": [],  # who gets a message in your own typed words after a countdown, without "Allow?": [{"app": "WhatsApp", "to": "Mom"}]
    "told_messages_ask": False,  # you know that messages ask first since TR5
    "permissions": {},  # per skill, over the defaults: {"close_app": "auto"}; "ask", "auto" or "off"
    "allowed": [],  # what you said yes to once and for good (details.for_good)
    "pro_mode": False,  # skills for developers, like starting a team of coding agents
    "nudge_budget": 3,  # suggestions you didn't ask for, per day; 0 = none
    # new names, so an "off" and a 21:00 that were saved with all the other values long ago don't count any more
    "starts_talking": "often",  # how often Toby starts a chat: "off", "sometimes" or "often" (chat.LEVELS)
    "chat_quiet_from": "01:00",  # no chats from Toby between these two; the same time twice = no quiet hours
    "chat_quiet_to": "08:00",
    "learn": True,  # learn about you by himself, from your own words and what you often do (learn.py)
    "day_chat": False,  # after the day wrap, ask how it went and what's first tomorrow (chat.py)
    "sounds": True,  # small sounds: he heard you, needs your OK, a long job is ready (sounds.py)
    "quiet_in_calls": True,  # nothing aloud while another app has the microphone, or during a meeting in your calendar (moments.py)
    "quiet_by_hand": [],  # ["quiet" or "talk", until when]: what you said yourself
    "context": False,  # the AI may know the name of the file in front (things.py)
    "left_off": False,  # keep which windows are open, for "continue where I left off" (leftoff.py)
    "morning": "",  # when to give the morning briefing by itself, like "08:00"; "" = only when you ask (morning.py)
    "weather_place": [],  # [name, latitude, longitude] for its weather; [] = no weather
    "day_wrap": "",  # when to give the end-of-day wrap, like "18:00"; "" = off
    "rewind": False,  # remember which windows you were in, encrypted, for 7 days (rewind.py)
    "rewind_pages": False,  # also page names from browsers whose private windows can't be told apart
    "rewind_exclude": [],  # apps Rewind leaves out, besides password managers
    "undo_days": 30,  # how long "undo that" keeps the versions from before (ways.py); 0 = only until Toby stops
    "nudge_never": [],  # kinds of suggestion you answered Never
    "meeting_prep": 0,  # a card before each meeting: 0 = off, else when you turned it on
    "promises": 0,  # offer reminders for promises in mail you send: 0 = off, else when you turned it on
    "fixes": 0,  # offer to fix what's wrong with the PC (fixes.py): 0 = off, else when you turned it on
    "handoff": 0,  # do what you mail yourself from your phone: 0 = off, else when you turned it on
    "updates": 0,  # look for a new Toby once a day: 0 = off, else when you turned it on (updates.py)
    "update_told": "",  # the newest version he told you about
    "handoff_tag": "toby:",  # how the subject of such a mail starts
    "phone": False,  # the door for Toby's web app on your phone (door.py)
    "phone_page": "",  # where that web app is: the address you published it at
    "screen_shield": True,  # cover private things on the HUD, and stay silent, while you share your screen
    "presenting": False,  # your own switch: private things are covered and Toby is silent, until you end it (shield.py)
    "clipboard_history": False,  # remember copied text for a week, encrypted (clips.py)
    "show_first": False,  # Toby's own cursor, and an outline around what it's about to use, with a moment to say stop
    "watch_typing": True,  # type messages letter by letter, so you can follow and stop it
    "show_me": False,  # a "Show me" button: note the buttons you click, to repeat a job later (showme.py)
    "dictation": False,  # hold Ctrl+Alt+D in any app, talk, and the words are typed there
    "voice_input": True,  # hold the hotkey to talk (Groq Whisper)
    "end_of_turn": True,  # after a click on the mic, send by itself when you've finished (turn.py)
    # a new name: "answer_aloud" was on for everyone, and a microphone that opens by itself is something to say yes to
    "listen_after": False,  # after Toby asked something aloud, the mic opens for a few seconds, so you can just answer
    "wake_word": False,  # keep the mic open and wait for "Hey Jarvis" (wake.py)
    "stt_offline": False,  # understand speech on this PC (moonshine.py) instead of with Groq Whisper
    "stt_model": "whisper-large-v3-turbo",
    "daily_audio_minutes": 30,  # voice-input limit per day (Groq free tier allows far more)
}


def ensure_home() -> None:
    HOME.mkdir(parents=True, exist_ok=True)


def load() -> dict:
    ensure_home()
    saved = _read_json(CONFIG_FILE, {})
    # texts and numbers: not True and False, which are ints too. Nor write_actions: its default doesn't ask, so a typo stays an "ask"
    kinds = {k: (str,) if type(v) is str else (int, float) for k, v in DEFAULTS.items()
             if type(v) in (str, int, float) and k != "write_actions"}
    wrong = {k for k in kinds.keys() & saved.keys() if type(saved[k]) not in kinds[k]}  # changed by hand: "lots", null
    if wrong:
        log.warning("a wrong value in config.json, so the default counts: %s", ", ".join(sorted(wrong)))
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k not in wrong}}


def save(cfg: dict) -> None:
    write_file(CONFIG_FILE, json.dumps(cfg, indent=2))


# ---- files ---------------------------------------------------------------------------

damaged: list[str] = []  # files set aside since the start; overlay.py tells you
_lock = threading.RLock()


def write_file(path: Path, data: str | bytes) -> None:
    """All of it or nothing: when the disk is full or the PC goes off halfway, the old file is still there."""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(f"{path.name}.{threading.get_ident()}.new")
    try:
        new.write_bytes(data.encode() if isinstance(data, str) else data)
        with new.open("r+b") as f:
            os.fsync(f.fileno())  # really on the disk, before it takes the old one's place
        _patiently(lambda: os.replace(new, path))
    except OSError:
        new.unlink(missing_ok=True)
        raise


def _patiently(do):
    """Windows says no for a moment while another thread or program has the file open."""
    for wait in (0.01, 0.02, 0.05, 0.1, 0.2, 0.4):
        try:
            return do()
        except PermissionError:
            time.sleep(wait)
    return do()


def _saved(path: Path, kind: type):
    """What's in this file. OSError when there is none, or it can't be read now. A damaged one is set aside, so that
    the next save doesn't wipe what's in it."""
    try:
        found = json.loads(_patiently(lambda: path.read_text("utf-8-sig")))
        if isinstance(found, kind):
            return found
    except ValueError:
        pass
    aside = path.with_name(f"{path.stem}.damaged-{dt.datetime.now():%Y%m%d-%H%M%S}{path.suffix}")
    _patiently(lambda: os.replace(path, aside))
    log.error("%s was damaged; it's kept as %s", path.name, aside.name)
    damaged.append(aside.name)
    raise FileNotFoundError(path)


def _read_json(path: Path, default):
    try:
        return _saved(path, type(default))
    except OSError:
        return default


def _one_at_a_time(do):
    """Read, change and save as one step: several tasks count at the same time."""
    @functools.wraps(do)
    def locked(*args, **options):
        with _lock:
            return do(*args, **options)
    return locked


def api_key(cfg: dict) -> str:
    """The key from config, or from the GROQ_API_KEY environment variable."""
    return cfg.get("groq_api_key") or os.environ.get("GROQ_API_KEY", "")


def user_name(cfg: dict) -> str:
    if cfg.get("user_name"):
        return cfg["user_name"]
    try:
        return os.getlogin()
    except OSError:
        return ""


# ---- single running instance -------------------------------------------------------

def running_pid() -> int | None:
    """The pid of a live Toby, or None. Ignores a stale pid file left by a crash."""
    try:
        pid = int(PID_FILE.read_text().strip())
    except (OSError, ValueError):
        return None
    try:
        program, *words = psutil.Process(pid).cmdline() or [""]
        # Windows gives an old number to another program, and an editor can have a folder with "toby" in its name open
        if re.match(r"(python|toby)", Path(program).stem, re.I) and any(Path(w).stem.lower() == "toby" for w in (program, *words)):
            return pid
    except psutil.Error:
        pass
    return None


def write_pid() -> None:
    ensure_home()
    PID_FILE.write_text(str(os.getpid()))


def clear_pid() -> None:
    try:
        if PID_FILE.exists() and PID_FILE.read_text().strip() == str(os.getpid()):
            PID_FILE.unlink()
    except OSError:
        pass


# ---- daily token ledger ------------------------------------------------------------

def usage_today() -> dict:
    today = dt.date.today().isoformat()
    u = _read_json(USAGE_FILE, {})
    if u.get("date") != today:
        u = {"date": today, "tokens": 0, "calls": 0, "audio_seconds": 0.0}
    return u


_cache: dict[Path, tuple] = {}


def cached_json(path: Path) -> dict:
    """A JSON object from disk, read again only when the file changed: the HUD asks for every frame.
    {} when there is none, or it's damaged."""
    # Windows' file clock is coarse: two quick changes of the same length look like one. So a file
    # that changed less than a second ago is read again each time.
    try:
        stat = path.stat()
        version = stat.st_mtime_ns, stat.st_size
        if _cache.get(path, (None,))[0] != version:
            settled = time.time_ns() - stat.st_mtime_ns > 1_000_000_000
            _cache[path] = version if settled else None, _saved(path, dict)
    except OSError:
        return {}
    return copy.deepcopy(_cache[path][1])


def usage_history() -> dict:
    """{date: today's usage dict as it was at the end of that day}."""
    return _read_json(HISTORY_FILE, {})


def _save_usage(u: dict) -> dict:
    write_file(USAGE_FILE, json.dumps(u))
    hist = usage_history()
    hist[u["date"]] = u
    keep = sorted(hist)[-400:]
    write_file(HISTORY_FILE, json.dumps({d: hist[d] for d in keep}))
    return u


@_one_at_a_time
def add_usage(tokens: int, model: str = "", prompt: int = 0, completion: int = 0) -> dict:
    u = usage_today()
    u["tokens"] += int(tokens or 0)
    u["calls"] += 1
    if model:
        m = _of_model(u, model)
        m["in"] += int(prompt or 0)
        m["out"] += int(completion or 0)
        m["calls"] += 1
    return _save_usage(u)


def _of_model(u: dict, model: str) -> dict:
    return u.setdefault("models", {}).setdefault(model, {"in": 0, "out": 0, "calls": 0})


@_one_at_a_time
def note_left(model: str, left: int, limit: int) -> dict:
    """What Groq said: how many of today's free requests this model has left."""
    u = usage_today()
    _of_model(u, model).update(left=left, limit=limit)
    return _save_usage(u)


@_one_at_a_time
def add_speech(requests: int) -> dict:
    """Count what the online voice was asked for today."""
    u = usage_today()
    u["speech_requests"] = u.get("speech_requests", 0) + requests
    return _save_usage(u)


@_one_at_a_time
def once_today(what: str) -> bool:
    """True the first time today, also after a restart."""
    u = usage_today()
    if what in u.get("told", []):
        return False
    u["told"] = [*u.get("told", []), what]
    _save_usage(u)
    return True


def decisions() -> list[dict]:
    """Recent Allow/Deny answers: {asked, answered, ok, question, tool, task}."""
    return _read_json(DECISIONS_FILE, [])


@_one_at_a_time
def add_decision(d: dict) -> None:
    write_file(DECISIONS_FILE, json.dumps((decisions() + [d])[-500:]))


@_one_at_a_time
def add_audio(seconds: float) -> dict:
    """Count seconds of speech sent for transcription today."""
    u = usage_today()
    u["audio_seconds"] = round(u.get("audio_seconds", 0.0) + seconds, 1)
    return _save_usage(u)
