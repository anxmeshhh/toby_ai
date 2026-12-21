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
"""

from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

import psutil

HOME = Path(os.environ.get("TOBY_HOME", Path.home() / ".toby"))
CONFIG_FILE = HOME / "config.json"
PID_FILE = HOME / "toby.pid"
STOP_FILE = HOME / "stop.signal"
SHOW_FILE = HOME / "show.signal"
HUD_FILE = HOME / "hud.signal"  # `toby hud` asks the running bar to open the dashboard
READY_FILE = HOME / "bar.ready"
LOG_FILE = HOME / "toby.log"
USAGE_FILE = HOME / "usage.json"
NOTES_FILE = HOME / "notes.md"

DEFAULTS = {
    "groq_api_key": "",
    "model": "openai/gpt-oss-120b",
    "voice": True,
    "voice_name": "",  # part of an installed voice's name, e.g. "Zira"; empty = Windows default
    "voice_rate": 1,  # -10 (slow) .. 10 (fast)
    "user_name": "",
    # Groq's free tier allows ~200K tokens/day on gpt-oss-120b; stay safely under it.
    "daily_token_budget": 150_000,
    "hotkey": "ctrl+space",  # shows/hides the bar; see overlay.HOTKEYS for the choices
    "main_screen": "hud",  # what the hotkey opens: "hud" (full screen) or "bar" (small floating bar)
    "voice_input": True,  # hold the hotkey to talk (Groq Whisper)
    "stt_model": "whisper-large-v3-turbo",
    "daily_audio_minutes": 30,  # voice-input limit per day (Groq free tier allows far more)
}


def ensure_home() -> None:
    HOME.mkdir(parents=True, exist_ok=True)


def load() -> dict:
    ensure_home()
    cfg = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        try:
            cfg.update(json.loads(CONFIG_FILE.read_text("utf-8")))
        except (OSError, ValueError):
            pass
    return cfg


def save(cfg: dict) -> None:
    ensure_home()
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2), "utf-8")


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
        proc = psutil.Process(pid)
        if "toby" in " ".join(proc.cmdline()).lower():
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
    try:
        u = json.loads(USAGE_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        u = {}
    if u.get("date") != today:
        u = {"date": today, "tokens": 0, "calls": 0, "audio_seconds": 0.0}
    return u


def add_usage(tokens: int) -> dict:
    u = usage_today()
    u["tokens"] += int(tokens or 0)
    u["calls"] += 1
    ensure_home()
    USAGE_FILE.write_text(json.dumps(u), "utf-8")
    return u


def add_audio(seconds: float) -> dict:
    """Count seconds of speech sent for transcription today."""
    u = usage_today()
    u["audio_seconds"] = round(u.get("audio_seconds", 0.0) + seconds, 1)
    ensure_home()
    USAGE_FILE.write_text(json.dumps(u), "utf-8")
    return u
