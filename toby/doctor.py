"""`toby doctor`: check everything Toby depends on, and say how to fix what's wrong.

Each check is a small function returning a Result: a status (ok / warn / fail / off),
a one-line detail, and (when something's wrong) the fix in plain words. The checks
only *look*: nothing is changed, no sound is played, the microphone is not opened,
and the AI check uses the free "list models" call, not tokens.
"""

from __future__ import annotations

import ctypes
import datetime as dt
import json
import sys
import time
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path

from . import config, kokoro, orpheus, phonon, private

PACKAGES = ("rich", "groq", "psutil", "comtypes", "sounddevice", "keyring")


@dataclass
class Result:
    status: str  # ok / warn / fail / off
    detail: str
    fix: str = ""


# ---------------------------------------------------------------- checks ------------

def check_python(cfg) -> Result:
    v = sys.version_info
    if v < (3, 10):
        return Result("fail", f"Python {v.major}.{v.minor}", "Toby needs Python 3.10 or newer.")
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.exists():
        return Result("warn", f"Python {v.major}.{v.minor}.{v.micro}, no pythonw.exe",
                      "The bar runs with pythonw.exe (no console window). Reinstall Python from python.org.")
    return Result("ok", f"Python {v.major}.{v.minor}.{v.micro}")


def check_packages(cfg) -> Result:
    found, missing = [], []
    for name in PACKAGES:
        try:
            found.append(f"{name} {metadata.version(name)}")
        except metadata.PackageNotFoundError:
            missing.append(name)
    if missing:
        return Result("fail", "missing: " + ", ".join(missing),
                      "In the toby_ai folder run:  pip install -e .")
    return Result("ok", f"{len(found)} packages installed")


def check_home(cfg) -> Result:
    try:
        config.ensure_home()
        probe = config.HOME / ".doctor"
        probe.write_text("ok", "utf-8")
        probe.unlink()
    except OSError as exc:
        return Result("fail", f"can't write to {config.HOME}", f"Check the folder's permissions ({exc.strerror}).")
    if config.CONFIG_FILE.exists():
        try:
            json.loads(config.CONFIG_FILE.read_text("utf-8"))
        except ValueError:
            return Result("fail", "config.json is damaged",
                          f"Delete {config.CONFIG_FILE} and run  toby setup  to make a new one.")
    return Result("ok", str(config.HOME))


def check_ai(cfg) -> Result:
    import groq

    key = config.api_key(cfg)
    if not key:
        return Result("warn", "no Groq API key (only simple commands work)",
                      "Run  toby setup  and paste a free key from console.groq.com/keys")
    try:
        with private.out("a look at Groq's models"):
            ids = {m.id for m in groq.Groq(api_key=key, timeout=8, max_retries=0).models.list().data}
    except private.Private:
        return Result("ok", "private mode: not asked")
    except groq.AuthenticationError:
        return Result("fail", "Groq rejected the API key", "Run  toby setup  to paste a new key.")
    except groq.APIConnectionError:
        return Result("warn", "can't reach Groq (offline?)", "Check the internet connection.")
    except groq.APIStatusError as exc:
        return Result("warn", f"Groq answered with error {exc.status_code}", "Try again in a minute.")
    model, stt = cfg.get("model", ""), cfg.get("stt_model", "whisper-large-v3-turbo")
    if model not in ids:
        return Result("fail", f"model {model} isn't available to your key", "Pick another model in /settings.")
    if cfg.get("voice_input", True) and stt not in ids:
        return Result("warn", f"connected · {model}, but speech model {stt} is unavailable",
                      "Voice input won't work until Groq offers it again.")
    return Result("ok", f"connected · {model}")


def check_usage(cfg) -> Result:
    u = config.usage_today()
    budget = cfg.get("daily_token_budget", 150_000)
    used = u.get("tokens", 0)
    audio = u.get("audio_seconds", 0) / 60
    detail = f"{used:,} / {budget:,} tokens · {audio:.0f} / {cfg.get('daily_audio_minutes', 30)} voice min today"
    if used >= budget:
        return Result("warn", detail, "Today's budget is used up; it resets at midnight (or raise it in /settings).")
    if used >= budget * 0.8:
        return Result("warn", detail, "Over 80% of today's budget is used.")
    return Result("ok", detail)


def check_voice(cfg) -> Result:
    if not cfg.get("voice", True):
        return Result("off", "spoken replies are off")
    if cfg["voice_engine"] == "groq" and orpheus.too_old():
        return Result("warn", "the groq package is too old for the Orpheus voice, so another voice speaks",
                      "In the toby_ai folder run:  pip install -e .")
    extra = cfg["voice_engine"] == "phonon" and phonon.ready()
    if extra or cfg["voice_engine"] != "windows" and kokoro.available():
        name = "natural voice (Phonon)" if extra else "natural voice (Kokoro)" + (
            ", the backup for Orpheus" if cfg["voice_engine"] == "groq" else "")
        if not extra and not kokoro.downloaded():
            return Result("ok", f"{name}, downloads at the next start")
        try:  # really make a sentence, without playing it: with fakes only, a silent voice went unseen
            engine = phonon.Phonon(cfg["phonon_voice"]) if extra else kokoro.Natural(cfg["natural_voice"])
            start = time.perf_counter()
            faster = len(engine.make("Hello, this is Toby.", 1)) / kokoro.RATE / (time.perf_counter() - start)
        except Exception as exc:
            return Result("fail", f"{name} can't speak: {exc}",
                          f"Delete the folder {kokoro.folder()} and start Toby: it downloads the voice again.")
        return Result("ok", f"{name}, {faster:.1f}x as fast as it needs to be") if faster > 1 else Result(
            "warn", f"{name} is too slow on this PC right now, so you hear gaps", "Close programs that keep the PC busy.")
    if cfg["voice_engine"] != "windows":
        return Result("warn", "the natural voice isn't installed, so Toby uses a Windows voice",
                      "In the toby_ai folder run:  pip install -e .")
    try:
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        try:
            voices = comtypes.client.CreateObject("SAPI.SpVoice").GetVoices()
            names = [voices.Item(i).GetDescription() for i in range(voices.Count)]
        finally:
            comtypes.CoUninitialize()
    except Exception as exc:
        return Result("fail", "Windows speech isn't working", f"Windows SAPI error: {exc}")
    if not names:
        return Result("fail", "no Windows voices installed", "Settings → Time & language → Speech → Add voices.")
    chosen = cfg.get("voice_name", "")
    if chosen and not any(chosen.lower() in n.lower() for n in names):
        return Result("warn", f"voice '{chosen}' not found, using the default",
                      "Pick an installed voice in /settings.")
    current = chosen or names[0]
    return Result("ok", f"{len(names)} voices · {current.split(' - ')[0].replace(' Desktop', '')}")


def mic_privacy_denied() -> bool:
    """Has Windows' privacy setting blocked microphone access for desktop apps?"""
    import winreg

    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    for sub in (base, base + r"\NonPackaged"):
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, sub) as k:
                    if str(winreg.QueryValueEx(k, "Value")[0]).lower() == "deny":
                        return True
            except OSError:
                pass
    return False


def check_microphone(cfg) -> Result:
    if not cfg.get("voice_input", True):
        return Result("off", "voice input is off")
    try:
        import sounddevice as sd

        device = sd.query_devices(kind="input")  # only asks which mic is the default; doesn't open it
    except ImportError:
        return Result("fail", "sounddevice isn't installed", "Run  pip install -e .  in the toby_ai folder.")
    except Exception:
        return Result("fail", "no microphone found", "Plug one in, or check Settings → System → Sound → Input.")
    if mic_privacy_denied():
        return Result("fail", f"{device['name']} · blocked by Windows privacy settings",
                      "Settings → Privacy & security → Microphone → turn on 'Let desktop apps access your microphone'.")
    return Result("ok", str(device["name"]))


def to_fix(cfg, brain: str) -> list[tuple[str, str]]:
    """At the start: what keeps you from using Toby, and where to fix it: "setup", or a page of Windows' settings.
    brain: what check_connection() said."""
    out = []
    if "no API key" in brain or "rejected" in brain:
        out.append(("My AI has no key yet, so I can only do simple things." if "no API" in brain else
                    "Groq doesn't take my key any more, so I can only do simple things.", "setup"))
    mic = check_microphone(cfg)
    if mic.status == "fail" and "sounddevice" not in mic.detail:
        blocked = "blocked" in mic.detail
        out.append(("Windows doesn't let me use the microphone, so I can't hear you." if blocked else
                    "I can't find a microphone, so I can't hear you.",
                    "ms-settings:privacy-microphone" if blocked else "ms-settings:sound"))
    return out


def check_hotkey(cfg) -> Result:
    from .overlay import HOTKEYS, MOD_NOREPEAT

    label = cfg.get("hotkey", "ctrl+space")
    if config.running_pid():
        return Result("ok", f"{label} (Toby is using it now)")
    mods, vk = HOTKEYS.get(label, HOTKEYS["ctrl+space"])
    user32 = ctypes.windll.user32
    if user32.RegisterHotKey(None, 0xB0B, mods | MOD_NOREPEAT, vk):
        user32.UnregisterHotKey(None, 0xB0B)
        return Result("ok", f"{label} is free")
    return Result("warn", f"{label} is taken by another app",
                  "Toby will use the next free one. Pick another in /settings.")


def check_running(cfg) -> Result:
    pid = config.running_pid()
    if not pid:
        return Result("off", "asleep ·  toby start  wakes it")
    if not config.READY_FILE.exists():
        return Result("warn", f"running (pid {pid}) but the bar isn't up", "Run  toby logs  to see why.")
    return Result("ok", f"awake on screen (pid {pid})")


def check_autostart(cfg) -> Result:
    from .cli import _startup_file

    if _startup_file().exists():
        return Result("ok", "wakes up at Windows login")
    return Result("off", "off ·  toby autostart on  to turn it on")


def recent_errors(log_file: Path, hours: int = 24) -> list[str]:
    """ERROR lines from the log in the last `hours`."""
    if not log_file.exists():
        return []
    since = dt.datetime.now() - dt.timedelta(hours=hours)
    out = []
    for line in log_file.read_text("utf-8", errors="replace").splitlines():
        parts = line.split(" ", 3)
        if len(parts) < 4 or parts[2] not in ("ERROR", "CRITICAL"):
            continue
        try:
            when = dt.datetime.strptime(f"{parts[0]} {parts[1][:8]}", "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if when >= since:
            out.append(line)
    return out


def check_log(cfg) -> Result:
    errors = recent_errors(config.LOG_FILE)
    if not errors:
        return Result("ok", "no errors in the last 24 hours")
    last = errors[-1].split(" ", 4)[-1][:70]
    return Result("warn", f"{len(errors)} error(s) in the last 24 hours, latest: {last}",
                  "Run  toby logs  for details.")


def check_apps(cfg) -> Result:
    from . import tools

    n = len(tools.app_index())
    if not n:
        return Result("warn", "couldn't list installed apps", "Opening apps by name may not work. Run  toby logs.")
    return Result("ok", f"{n} apps I can open by name")


SLOW = 2  # seconds for one look; Toby looks several times per message


def check_messengers(cfg) -> Result:
    """Can Toby read the messengers that are open now, and how fast? It looks the way it does before it messages
    someone, but never opens, types or presses anything, and shows no names."""
    from . import apps, tools, uia, winapi

    def look(find, *args):
        start = time.monotonic()
        found = find(tools.read_through(win), *args)
        return found, time.monotonic() - start

    said, fixes, status = [], [], "off"  # off: nothing was checked
    uia._automation()  # so the first look isn't blamed for the time this takes
    for app in apps.APPS.values():
        win = apps.open_window(app)
        if not win:
            continue
        if winapi.minimized(win.hwnd):  # there is nothing on screen to find; Toby would restore it first
            said.append(f"{app.name}: minimized, not checked")
            continue
        status = "ok"
        box, box_took = look(apps.search_box, app.search)
        chats, chats_took = look(apps.rows, box) if box else ([], 0)
        writing, writing_took = look(uia.message_boxes)
        said.append(f"{app.name}: {'' if box else 'no '}search box {box_took:.2f}s, "
                    + (f"{plural(len(chats), 'chat')} {chats_took:.2f}s, " if box else "")
                    + ("message box" if len(writing) == 1 else f"{len(writing) or 'no'} message boxes")
                    + f" {writing_took:.2f}s")
        if not app.keys and not chats:  # with keys, the search box only shows after Toby presses them
            fixes.append(f"Toby can't message by name in {app.name}. If it asks you to log in, do that first.")
        if max(box_took, chats_took, writing_took) > SLOW:
            fixes.append(f"Toby reads {app.name} slowly, so a message there takes long.")
    return Result("warn" if fixes else status, " · ".join(said) or "no messenger is open", " ".join(fixes))


CHECKS = [
    ("Python", check_python),
    ("Packages", check_packages),
    ("Settings folder", check_home),
    ("AI brain", check_ai),
    ("Usage today", check_usage),
    ("Voice", check_voice),
    ("Microphone", check_microphone),
    ("Hotkey", check_hotkey),
    ("Apps", check_apps),
    ("Messengers", check_messengers),
    ("Toby", check_running),
    ("Autostart", check_autostart),
    ("Recent errors", check_log),
]


def run_checks(cfg) -> list[tuple[str, Result]]:
    """All checks without printing (used by tests)."""
    out = []
    for label, fn in CHECKS:
        try:
            out.append((label, fn(cfg)))
        except Exception as exc:  # a broken check must not stop the others
            out.append((label, Result("fail", f"check crashed: {exc}")))
    return out


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def run(cfg) -> int:
    """Print every check with a spinner, then the fixes. Exit code 1 if anything failed."""
    from rich.text import Text

    from . import ui

    ui.console.print(ui.Scene("thinking", "checking everything…"))
    results = []
    for label, fn in CHECKS:
        holder = {}

        def go(fn=fn):
            r = fn(cfg)
            holder["r"] = r  # noqa: B023 (called right away, inside the loop)
            return r.status, r.detail

        status, detail = ui.check(label, go)
        results.append((label, holder.get("r") or Result(status, detail)))

    fixes = [(label, r) for label, r in results if r.status in ("warn", "fail") and r.fix]
    ui.console.print()
    if fixes:
        ui.console.print(Text("  How to fix", style="bold white"))
        for label, r in fixes:
            color = ui.ERR if r.status == "fail" else ui.WARN
            ui.console.print(Text.assemble(("  • ", color), (f"{label}: ", "white"), (r.fix, "grey70")))
        ui.console.print()
    failed = sum(r.status == "fail" for _, r in results)
    warned = sum(r.status == "warn" for _, r in results)
    if failed:
        ui.console.print(Text(f"  {plural(failed, 'problem')} to fix" +
                              (f", {plural(warned, 'warning')}." if warned else "."), style=f"bold {ui.ERR}"))
    elif warned:
        ui.console.print(Text(f"  Working, with {plural(warned, 'thing')} worth a look.", style=f"bold {ui.WARN}"))
    else:
        ui.console.print(Text("  Everything looks healthy.", style=f"bold {ui.OK}"))
    return 1 if failed else 0
