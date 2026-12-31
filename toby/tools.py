"""The things Toby can actually do on your PC.

Each tool is a normal Python function plus a short JSON description (its "schema").
The schemas are sent to the AI; when the AI decides it needs one, it answers with a
"tool call" (name + arguments) instead of text, Toby runs the function, and sends the
result back so the AI can say what happened.

Descriptions are short on purpose: Groq's free tier only allows ~8K tokens a minute. Each
request carries only the skills that fit it (see `relevant`).
"""

from __future__ import annotations

import contextlib
import ctypes
import datetime as dt
import difflib
import inspect
import json
import logging
import os
import random
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
import winreg
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import psutil

from . import buddy, buttons, config, driving, office, private, reminders, tasks, timing, uia, verify, ways, winapi

log = logging.getLogger("toby.tools")
NO_WINDOW = subprocess.CREATE_NO_WINDOW


class ToolError(Exception):
    """Raised by a tool when it could not do the job; the message goes back to the AI."""


TOOLS: dict[str, dict] = {}

# Set by the Assistant: rewrite_text(text, how) asks the AI, without tools.
rewrite_text = None
# Also set by the Assistant: look_up(question) has Groq search the web; returns its message.
look_up = None
# And see(jpeg, question): Groq's picture model answers about one picture.
see = None
# And ask_you(question, tool name, args): a yes or no in the middle of a step.
ask_you = None


def tool(description: str, params: dict | None = None, required: list[str] | None = None,
         confirm=False, describe=None, *, risk: str, prepare=None, pro: bool = False, state=None):
    """Register a function as a tool.
    risk: "read" (harmless, runs on its own), "write" (follows the write_actions setting: by default it just runs)
      or "sensitive" (always asks). The least this tool can ever be.
    confirm: raises the risk for some calls: True (always ask), or a function(args)
      returning True/False or a risk level.
    describe: function(args) -> str, the line shown in the terminal while it runs.
    prepare: function(args) -> args, run before asking: works out exactly what will be
      acted on (which window), so what you approve is what happens.
    pro: only there in pro mode.
    state: function(args) -> what it acts on, as it is now. If that changed while Toby asked you, he doesn't go on."""

    def register(fn):
        TOOLS[fn.__name__] = {
            "fn": fn,
            "risk": risk,
            "confirm": confirm,
            "prepare": prepare,
            "pro": pro,
            "state": state,
            "describe": describe or (lambda a, n=fn.__name__: n.replace("_", " ")),
            "schema": {
                "type": "function",
                "function": {
                    "name": fn.__name__,
                    "description": description,
                    "parameters": {"type": "object", "properties": params or {}, "required": required or []},
                },
            },
        }
        return fn

    return register


RISKS = ("read", "write", "sensitive")  # lowest to highest


def risk_of(name: str, args: dict) -> str:
    """How risky this call is: the tool's own level, or higher if its `confirm` says so."""
    spec = TOOLS[name]
    raised = spec["confirm"](args) if callable(spec["confirm"]) else spec["confirm"]
    if raised not in RISKS:
        raised = "sensitive" if raised else "read"
    return max(spec["risk"], raised, key=RISKS.index)


def asks(risk: str, cfg: dict) -> bool:
    """Whether a step this risky needs the user's OK first."""
    return risk == "sensitive" or (risk == "write" and cfg.get("write_actions") != "auto")


def skill_risk(name: str) -> str:
    """The risk a skill is listed under. Power and commands count as sensitive: only locking and looking are harmless."""
    if name in ("power", "run_command"):
        return "sensitive"
    return TOOLS.get(name, {}).get("risk", "sensitive")  # gone: its account was just disconnected


def _chosen(name: str, cfg: dict) -> str | None:
    """What the user picked for this skill in Permissions, if it's a valid choice."""
    picked = cfg.get("permissions")
    mode = picked.get(name) if isinstance(picked, dict) else None
    if mode in ("ask", "off") or (mode == "auto" and skill_risk(name) != "sensitive"):
        return mode
    return None


def names(cfg: dict) -> list[str]:
    """Every skill there is, without the pro ones unless pro mode is on."""
    return [n for n, t in list(TOOLS.items()) if cfg.get("pro_mode") or not t.get("pro")]


def permission(name: str, cfg: dict) -> str:
    """"ask", "auto" or "off": the user's choice, else the default for the skill's risk."""
    if TOOLS.get(name, {}).get("pro") and not cfg.get("pro_mode"):
        return "off"
    return _chosen(name, cfg) or ("ask" if asks(skill_risk(name), cfg) else "auto")


def may_alone(name: str, cfg: dict) -> bool:
    """Whether Toby may use this skill without being asked to: it's connected and on Auto."""
    return name in TOOLS and permission(name, cfg) == "auto"


def set_permission(name: str, mode: str, cfg: dict) -> None:
    if mode not in ("ask", "auto", "off"):
        raise ValueError(f"unknown permission {mode!r}")
    if mode == "auto" and skill_risk(name) == "sensitive":
        raise ValueError(f"{name} is sensitive, so it can't run without asking")
    cfg["permissions"] = {**(cfg.get("permissions") or {}), name: mode}


def at_once(cfg: dict) -> list[dict]:
    """Who you switched "send at once" on for: [{"app", "to"}]. Only you add someone (core.py), never an update or the AI."""
    saved = cfg.get("send_at_once")
    return [p for p in saved if isinstance(p, dict) and all(isinstance(p.get(k), str) and p[k] for k in ("app", "to"))] \
        if isinstance(saved, list) else []


def may_send_yours(cfg: dict) -> bool:
    """Whether a message in your own words can go out after a countdown instead of a question, for the people in at_once()."""
    return (cfg.get("write_actions") == "auto" and not cfg.get("ask_messages") and _chosen("message_contact", cfg) is None
            and bool(at_once(cfg)))


def needs_ok(name: str, args: dict, cfg: dict) -> bool:
    """Whether this call must be approved. Auto covers a skill's normal use; a call riskier
    than that (opening an .exe, closing a window) still follows the rule for its own risk."""
    risk, mode = risk_of(name, args), _chosen(name, cfg)
    if mode == "ask" and skill_risk(name) != "sensitive":
        return True
    if mode == "auto" and risk == TOOLS[name]["risk"]:
        return False
    return asks(risk, cfg)


def schemas(cfg: dict) -> list[dict]:
    """What the AI is offered: every skill that isn't turned off."""
    return [t["schema"] for name, t in list(TOOLS.items()) if permission(name, cfg) != "off"]


CORE = ("open_app", "run_command", "plan")  # sent with every request
MORE = "more_skills"  # how the AI asks for a skill that wasn't sent; the brain answers it
REQUEST_TOKENS = 1350  # about what the skills in one request may cost
_skill_vectors: tuple = ((), None)  # (skill texts, their embeddings)
# How people ask for a skill whose description sounds different. Only to pick the skills: Groq never gets these.
SAYS = {
    "compose": ("send an email to my teacher", "mail the invoice to sam", "write a mail to my boss that I'm on leave",
                "add a meeting to my calendar", "schedule a call for monday", "how do I get to the station", "directions to the mall"),
    "message_contact": ("msg alex hello", "tell mom I'm on my way", "let dad know that I reached", "wish my friend good luck",
                        "send the address from this page to mom", "get the price from chrome and send it on whatsapp"),
    "read_window": ("the table from this page", "the date on this page", "the text of the mail I have open", "send the address from this page to mom", "get the price from chrome and send it on whatsapp"),
    "put_file": ("paste the photo into telegram", "put that picture into paint"),
    "send_file": ("send my resume to alex on whatsapp", "send it to me on whatsapp", "share the photo with mom"),
    "convert_file": ("make it a pdf", "turn my resume into a pdf"),
    "desktop_doc": ("write a letter to the principal", "write an application for leave", "write a report about space", "make an excel sheet of my costs"),
    "open_path": ("find my marksheet and open it",),
    "find_files": ("where is my marksheet", "where did I save that file", "find my latest resume", "open report.docx"),
    "open_web": ("open instagram", "open amazon", "open netflix"),
    "web_answer": ("cricket match score", "who won the game", "gold price today", "what is the newest version of node"),
    "media_keys": ("volume 20", "unmute the sound"),
    "notes": ("write down that the fees are due", "jot down what I say", "note the address", "copy the phone number into my notes"),
    "github_find": ("what are my open pull requests", "any issues waiting for me", "is there a review for me"),
    "notion_add": ("put milk on my shopping list in notion",),
    "slack_find": ("did anyone mention me on slack",),
    "zoom_meetings": ("what's my next zoom meeting",),
    "outlook_search": ("any new mail in outlook",),
    "outlook_agenda": ("what's in my outlook calendar today",),
    "onedrive_find": ("find the trip plan in my onedrive",),
    "teams_find": ("what's new in my teams chats",),
    "drive_find": ("find the budget sheet in my drive",),
    "drive_make": ("make a google doc about our trip",),
    "tidy_folder": ("clean up my downloads", "clear the mess on the desktop"),
    "set_timer": ("remind me in an hour", "wake me at 7"),
    "automation": ("remind me every monday to water the plants",),
    "close_app": ("quit chrome",),
}
SAYS_LESS = 0.1  # a short sentence is always closer to yours than a description is: without this, skills with none here lose their place


_WRITES = re.compile(r"\b(?:write|type|draft|put)\b", re.I)
_NOTE = re.compile(r"\s*(?:please\s+)?note\b", re.I)  # "note: call mom at 8" sounds like a reminder
_TEXT_APP = re.compile(r"\b(?:in|into|to|open)\s+(?:(?:my|the|a|an|new|microsoft|ms)\s+)*(?:notepad|wordpad|vs ?code)\b", re.I)


_JOBS_IN = re.compile(r"\s*(?:[,;?!]|\.(?=\s)|\b(?:and|then|aur|phir)\b)\s*", re.I)


def relevant(cfg: dict, request: str, named: str = "", earlier: str = "") -> list[dict]:
    """The skills to send with this request: the core, those quoted in `named` (what the AI
    called or asked for), then the closest in meaning while they fit. MORE lists the rest.
    earlier: the request it goes on with and this one, if it's a short answer to Toby's question."""
    offered = {s["function"]["name"]: s for s in schemas(cfg)}
    in_app = "type_into" in offered and _WRITES.search(request) and _TEXT_APP.search(request)  # small models made a file on the Desktop instead
    always = {*CORE, *(["type_into"] if in_app else []), *(["notes"] if _NOTE.match(request) else [])}
    send = [n for n in offered if n in always or re.search(rf"""["']{n}["'\\]""", named)]
    size = sum(_tokens(offered[n]) for n in send) + _tokens(_more(list(offered)))
    parts = [p for p in _JOBS_IN.split(request) if len(p.split()) > 1]  # as one text, two jobs are close to neither of their skills
    best = _closest([request, earlier] if earlier else [request], offered)
    for name in [*best[:3], *(n for p in parts[:5] for n in _closest([p], offered)[:2] if len(parts) > 1), *best]:
        if in_app and name == "desktop_doc":
            continue
        if name not in send and size + _tokens(offered[name]) <= REQUEST_TOKENS:
            send.append(name)
            size += _tokens(offered[name])
    rest = [n for n in offered if n not in send]
    return [offered[n] for n in send] + ([_more(rest)] if rest else [])


def _tokens(schema: dict) -> float:
    return len(json.dumps(schema)) / 4


def _more(names: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": MORE, "description": "Load skills you need but don't have here, then call them. "
                                     "Do this before saying you can't do something.",
        "parameters": {"type": "object", "required": ["names"], "properties": {
            "names": {"type": "array", "items": {"type": "string", "enum": names}}}}}}


def _closest(requests: list[str], offered: dict[str, dict]) -> list[str]:
    """Skill names, best match for any of the requests first: by meaning, or by shared words without the model."""
    global _skill_vectors
    from . import semantic

    pairs = [(n, f"{n.replace('_', ' ')}: {s['function']['description']}") for n, s in offered.items()]
    pairs += [(n, said) for n in offered for said in SAYS.get(n, ())]
    texts = tuple(text for _, text in pairs)
    try:
        if not texts or not semantic.available():
            raise semantic.SemanticUnavailable
        known, vectors = _skill_vectors
        if known != texts:
            vectors = semantic.embed(list(texts))
            _skill_vectors = (texts, vectors)
        scores = (vectors @ semantic.embed(requests).T).max(axis=1)
    except semantic.SemanticUnavailable:
        words = set(re.findall(r"\w{3,}", " ".join(requests).lower()))
        scores = [len(words & set(re.findall(r"\w{3,}", t.lower()))) for t in texts]
    best = {}
    for (n, _), score in zip(pairs, scores):  # the description comes first
        best[n] = max(best[n], score - SAYS_LESS) if n in best else score
    return sorted(offered, key=lambda n: -best[n])


def check_args(name: str, args: dict) -> tuple[dict, list[str]]:
    """Check arguments against the tool's schema before running it.
    Fixes what's obviously meant ("5" for a number, "Volume Up" for "volume_up") and
    returns (fixed_args, problems). Problems go back to the AI so it can correct itself."""
    params = TOOLS[name]["schema"]["function"]["parameters"]
    props, fixed, problems = params["properties"], {}, []
    for key, value in args.items():
        spec = props.get(key, {})
        kind = spec.get("type")
        if kind in ("number", "integer"):
            if isinstance(value, str):
                try:
                    value = float(value.strip())
                except ValueError:
                    problems.append(f"{key} must be a number, not {value!r}")
                    continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                problems.append(f"{key} must be a number")
                continue
            if kind == "integer" and float(value).is_integer():
                value = int(value)
        elif kind == "boolean" and not isinstance(value, bool):
            word = str(value).strip().lower()
            if word not in ("true", "false", "yes", "no"):
                problems.append(f"{key} must be true or false")
                continue
            value = word in ("true", "yes")
        elif kind == "string" and not isinstance(value, str):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                value = str(value)
            else:
                problems.append(f"{key} must be text")
                continue
        elif kind == "array":
            of = {"string": str, "object": dict}[spec["items"]["type"]]
            if not isinstance(value, list) or not all(isinstance(v, of) and v for v in value):
                problems.append(f"{key} must be a list of {'texts' if of is str else 'objects'}")
                continue
        if "enum" in spec and value not in spec["enum"]:
            wanted = str(value).strip().lower().replace(" ", "_").replace("-", "_")
            match = next((e for e in spec["enum"] if e == wanted), None)
            if match is None:
                problems.append(f"{key} must be one of: {', '.join(spec['enum'])} (got {value!r})")
                continue
            value = match
        fixed[key] = value
    for key in params.get("required", []):
        if fixed.get(key) in (None, "", []) and not any(p.startswith(key + " ") for p in problems):
            problems.append(f"{key} is required")
    return fixed, problems


def clean_args(name: str, args: dict) -> dict:
    """Drop arguments the function doesn't take (models sometimes invent extras)."""
    accepted = inspect.signature(TOOLS[name]["fn"]).parameters
    return {k: v for k, v in args.items() if k in accepted and v is not None}


def _str(desc: str, **extra) -> dict:
    return {"type": "string", "description": desc, **extra}


# ==== apps ==========================================================================

# Common names → how to launch. "xyz:" entries are Windows URIs.
ALIASES = {
    "chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "microsoft edge": "msedge",
    "firefox": "firefox", "brave": "brave",
    "notepad": "notepad", "calculator": "calc", "calc": "calc", "paint": "mspaint",
    "file explorer": "explorer", "explorer": "explorer", "files": "explorer", "this pc": "explorer",
    "cmd": "cmd", "command prompt": "cmd", "powershell": "powershell", "terminal": "wt",
    "windows terminal": "wt", "task manager": "taskmgr", "control panel": "control",
    "vs code": "code", "vscode": "code", "visual studio code": "code", "code": "code",
    "settings": "ms-settings:", "windows settings": "ms-settings:", "bluetooth": "ms-settings:bluetooth",
    "wifi": "ms-settings:network-wifi", "wi-fi": "ms-settings:network-wifi", "display settings": "ms-settings:display",
    "sound settings": "ms-settings:sound", "store": "ms-windows-store:", "microsoft store": "ms-windows-store:",
    "camera": "microsoft.windows.camera:", "snipping tool": "ms-screenclip:", "clock": "ms-clock:",
}

# Executable names for closing apps.
PROCESS_NAMES = {
    "chrome": "chrome.exe", "google chrome": "chrome.exe", "edge": "msedge.exe", "microsoft edge": "msedge.exe",
    "vs code": "Code.exe", "vscode": "Code.exe", "visual studio code": "Code.exe", "code": "Code.exe",
    "notepad": "notepad.exe", "calculator": "CalculatorApp.exe", "spotify": "Spotify.exe",
    "discord": "Discord.exe", "whatsapp": "WhatsApp.exe", "teams": "ms-teams.exe", "word": "WINWORD.EXE",
    "excel": "EXCEL.EXE", "powerpoint": "POWERPNT.EXE", "task manager": "Taskmgr.exe", "terminal": "WindowsTerminal.exe",
}
NEVER_CLOSE = {"explorer.exe", "csrss.exe", "winlogon.exe", "lsass.exe", "svchost.exe", "dwm.exe", "python.exe",
               "pythonw.exe", "toby.exe", "system", "services.exe", "wininit.exe", "smss.exe"}

MAY_STAY = "it may still be open, for example to ask about saving"

_apps: list[tuple[str, str]] | None = None
_apps_lock = threading.Lock()


def app_index(refresh: bool = False) -> list[tuple[str, str]]:
    """Every app in the Start menu as (name, AppID), from PowerShell's Get-StartApps.
    Covers normal programs and Store apps. Loaded once (~1s) and cached."""
    global _apps
    with _apps_lock:
        if _apps is None or refresh:
            ps = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                  "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress")
            try:
                out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                                     capture_output=True, timeout=25, creationflags=NO_WINDOW)
                raw = out.stdout.decode("utf-8", "replace").lstrip("\ufeff").strip()
                data = json.loads(raw) if raw else []
                data = [data] if isinstance(data, dict) else data
                _apps = [(d["Name"], d["AppID"]) for d in data if d.get("Name") and d.get("AppID")]
            except (OSError, subprocess.SubprocessError, ValueError):
                _apps = []
        return _apps


def _normal(name: str) -> str:
    name = name.lower().strip().strip(".!?")
    name = re.sub(r"^(the|my)\s+", "", name)
    return re.sub(r"\s+(app|application|program)$", "", name).strip()


def _score(query: str, name: str) -> int:
    q, n = query.lower(), name.lower()
    if q == n:
        return 100
    if n.startswith(q + " ") or n.startswith(q):
        return 92
    words = re.findall(r"[a-z0-9+#]+", n)
    if all(w in words for w in q.split()):
        return 85
    if q in n:
        return 72
    return int(difflib.SequenceMatcher(None, q, n).ratio() * 70)


def _registered_exe(exe: str) -> bool:
    """True if Windows knows this program via App Paths (how `start chrome` works)."""
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            winreg.CloseKey(winreg.OpenKey(root, rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}.exe"))
            return True
        except OSError:
            continue
    return False


def find_app(name: str, min_score: int = 70) -> tuple[str, str, str] | None:
    """Work out how to launch `name`. Returns (label, kind, target) or None."""
    q = _normal(name)
    alias = ALIASES.get(q) or ALIASES.get(q.removesuffix(" settings"))
    if alias:
        if ":" in alias:
            return q, "uri", alias
        if shutil.which(alias) or _registered_exe(alias):
            return q, "cmd", alias
    ranked = sorted(((_score(q, n), -len(n), n, appid) for n, appid in app_index()), reverse=True)
    if ranked and ranked[0][0] >= min_score:
        _, _, label, appid = ranked[0]
        return label, "appsfolder", appid
    return None


# What Windows' list adds to a name: "Microsoft Teams (work or school)", "Outlook (new)", "Telegram Desktop"
_ADDED = re.compile(r"\b(microsoft|new|classic|workplace|work or school|beta|canary|ptb|\d{4})\b|(?<=telegram )desktop|\W+")


def way_to(name: str, min_score: int = 70) -> tuple[str, str, str] | None:
    """How to open `name`: (label, kind, target). The app if it's installed, else its website (kind "web").
    A name with a website needs the very same app name: "google" isn't Google Chrome, and "x" isn't Xbox."""
    def plain(label: str) -> str:
        return " ".join(_ADDED.sub(" ", label.lower()).split())

    link, q = _site(name), plain(_normal(name))
    if not link:
        return find_app(name, min_score)
    same = [app for app in app_index() if plain(app[0]) == q]
    if same:
        label, appid = min(same, key=lambda app: len(app[0]))
        return label, "appsfolder", appid
    return next((n for n in APP_SITES if n.lower() == q), _normal(name)), "web", link


def opening(way: tuple[str, str, str]) -> str:
    """What Toby says about it: which way it took."""
    label, kind, _ = way
    if kind != "web":
        return f"Opening {label}."
    if label in APP_SITES and app_index():  # an empty list means it couldn't be read, not that there are no apps
        return f"{label} isn't on this PC, so I opened its website."
    return f"Opening {label} in the browser."


def start(way: tuple[str, str, str]) -> str:
    """Open what way_to() found. For a website: what happened."""
    _, kind, target = way
    if kind == "web":
        return _browse(target)
    launch(kind, target)
    return ""


_launched = float("-inf")  # when Toby last opened an app
APPEARS = 20  # seconds an app gets to show its window: Word needs 12 on a busy PC


def find_window_soon(name: str) -> winapi.Window:
    """find_window(), but an app Toby only just opened gets a moment to show up."""
    while True:
        try:
            return find_window(name)
        except ToolError:
            if time.monotonic() > _launched + APPEARS:
                raise
        driving.check("did nothing")
        time.sleep(0.1)


def launch(kind: str, target: str) -> None:
    global _launched
    _launched = time.monotonic()
    if kind == "uri":
        if target.startswith("ms-settings:"):
            os.startfile(target)
        else:
            with private.out("something for another app"):
                os.startfile(target)
    elif kind == "cmd":
        subprocess.Popen(f'start "" {target}', shell=True, creationflags=NO_WINDOW)
    else:  # Start-menu app: shell:AppsFolder\<AppID> opens desktop and Store apps alike
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{target}"])


@tool("Open an app or Windows settings page by name. If the app isn't installed, its website opens.",
      {"name": _str("App name, e.g. 'chrome', 'spotify', 'vs code', 'bluetooth settings'")}, ["name"],
      describe=lambda a: f"opening {a.get('name', 'app')}", risk="read")
def open_app(name: str) -> str:
    way = way_to(name)
    if not way:
        q = _normal(name)
        close = [n for n, _ in sorted(app_index(), key=lambda app: _score(q, app[0]), reverse=True)[:3]]
        raise ToolError(f"no app called '{name}' found. Closest: {', '.join(close) or 'none'}")
    label, kind, target = way
    if kind == "web" and permission("open_web", config.load()) != "auto":
        raise ToolError(f"{label} isn't an app on this PC. Use open_web for its website")
    said = start(way)
    if kind == "web":
        return f"{opening(way)} {said}"
    return f"asked Windows to open {label}; I haven't looked whether it's there yet"


@tool("Close a running app gracefully (it may ask to save).",
      {"name": _str("App name, e.g. 'chrome', 'notepad'")}, ["name"],
      describe=lambda a: f"closing {a.get('name', 'app')}", risk="write")
def close_app(name: str) -> str:
    q = _normal(name)
    wanted = PROCESS_NAMES.get(q, "").lower()
    running = {p.info["name"] for p in psutil.process_iter(["name"]) if p.info["name"]}
    matches = [n for n in running if n.lower() == wanted or n.lower().removesuffix(".exe") == q.replace(" ", "")]
    if not matches:
        matches = [n for n in running if q.replace(" ", "") in n.lower()]
    matches = [n for n in matches if n.lower() not in NEVER_CLOSE]
    if not matches:
        raise ToolError(f"'{name}' doesn't seem to be running")
    for exe in matches:
        subprocess.run(["taskkill", "/IM", exe], capture_output=True, creationflags=NO_WINDOW)  # no /F: graceful
    return f"asked {', '.join(matches)} to close; {MAY_STAY}"


# ==== windows =======================================================================

NO_WINDOW_YET = "there is no open window matching"  # brain.py lets the AI try that once more


def find_window(name: str) -> winapi.Window:
    """The most recently used window of the app `name`, else one with `name` in its title or app."""
    q = re.sub(r"\s+window$", "", _normal(name))
    exe = PROCESS_NAMES.get(q, q.replace(" ", "") + ".exe").lower()
    found = winapi.windows()
    hits = [w for w in found if w.exe.lower() == exe] or [w for w in found if q in f"{w.title}\n{w.exe}".lower()]
    if not q or not hits:
        raise ToolError(f"{NO_WINDOW_YET} '{name}'")
    return min(hits, key=lambda w: w.exe.lower() == PAGE)  # the app's own window rather than the page in it


@tool("Switch to, minimize, maximize, restore, snap or close one open window. To quit a whole app use close_app.",
      {"action": _str("What to do", enum=["focus", "minimize", "maximize", "restore", "snap_left", "snap_right",
                                          "close"]),
       "name": _str("App or part of the window title")}, ["action", "name"],
      confirm=lambda a: "write" if a.get("action") == "close" else "read",  # like close_app
      describe=lambda a: {"focus": "switching to", "minimize": "minimizing", "maximize": "maximizing",
                          "restore": "restoring", "close": "closing"}.get(a.get("action"), "snapping")
      + f" the {a.get('name', '')} window", risk="read")
def window_control(action: str, name: str) -> str:
    win = find_window(name)
    app = _app_name(win)  # not its title: that can be the words of a web page, and the AI reads this (trust.py)
    if action == "focus":
        if not winapi.focus(win.hwnd):
            raise ToolError(f"Windows wouldn't let me bring {app} to the front")
        return f"switched to {app}"
    if action == "close":
        if win.exe.lower() in NEVER_CLOSE:
            raise ToolError(f"I don't close {win.exe} windows")
        winapi.close(win.hwnd)
        return f"asked {app} to close; {MAY_STAY}"
    before = winapi.placement(win.hwnd)
    buddy.can_undo(lambda: winapi.put_back(win.hwnd, before))
    if action.startswith("snap_"):
        side = action.removeprefix("snap_")
        winapi.snap(win.hwnd, side)
        return f"snapped {app} to the {side}"
    winapi.show(win.hwnd, action)
    return f"{action.removesuffix('e')}ed {app}"


# ==== typing into apps ==============================================================

TERMINALS = {"windowsterminal.exe", "openconsole.exe", "conhost.exe", "cmd.exe", "powershell.exe", "pwsh.exe",
             "wsl.exe", "bash.exe", "mintty.exe", "alacritty.exe", "wezterm-gui.exe"}
CODE_APPS = {"code.exe", "cursor.exe", "windsurf.exe", "devenv.exe", "pycharm64.exe", "idea64.exe", "webstorm64.exe",
             "studio64.exe"}  # with a terminal inside, where a new line runs something
CONSOLE_CLASSES = {"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS"}
_hands = driving.lock  # tasks run side by side, but there is one keyboard and one clipboard
SHOWN_IN_FULL = 600  # longest text an approval can show you completely


def is_terminal(win: winapi.Window) -> bool:
    """Anything typed here may become a command."""
    return (win.exe.lower() in TERMINALS or winapi.window_class(win.hwnd) in CONSOLE_CLASSES
            or bool(re.search(r"claude|powershell|command prompt|\bcmd\b|\bterminal\b", win.title, re.I)))


SHOWS_THE_SONG = {"spotify.exe": "Spotify"}  # its title is only what's playing: "AP Dhillon - TERE TE"


def shown_as(win: winapi.Window) -> str:
    """The window as the user knows it: its title, which names the document or chat, or else the app."""
    return SHOWS_THE_SONG.get(win.exe.lower(), win.title)


def _app_name(win: winapi.Window) -> str:
    return re.split(r" [-–—|] ", shown_as(win))[-1][:40]


def _typable(text: str) -> str:
    """Only what can be typed and what you can see when approving: no control characters
    (Tab moves to another field) and no marks that make text display in another order."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u2028", "\n").replace("\u2029", "\n")
    return re.sub(r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]+", " ", text).strip()


def _letters(title: str) -> str:
    return re.sub(r"[\W\d_]+", "", title)  # "(3) Chat" and "● notes" are still the same window


def bring_to_front(win: winapi.Window, done: str = "typed nothing") -> None:
    """Make `win` the window that gets the typing, or stop. done: what Toby did until now, for the error."""
    driving.check(done)
    if win.exe.lower() in SHOWS_THE_SONG:  # the next song has another title: look whether it's still that app
        now = winapi.window(win.hwnd)
        same = bool(now) and now.exe.lower() == win.exe.lower()
    else:
        same = is_terminal(win) or _letters(winapi.title(win.hwnd)) == _letters(win.title)
    if not same:
        raise ToolError(f"'{shown_as(win)}' isn't open there any more, so I {done}")  # e.g. another tab
    winapi.check_can_type(win.hwnd)
    if winapi.front() != win.hwnd and winapi.window(winapi.front()):  # you're working in another app
        driving.wait_for_pause(done)
    winapi.focus(win.hwnd)
    for _ in range(20):  # switching takes a moment, and so does letting go of the hotkey
        if winapi.front() == win.hwnd and not winapi.modifier_held():
            driving.arrive(win.hwnd)
            return
        time.sleep(0.05)
    _still_in_front(win, done)
    raise ToolError(f"a Ctrl, Shift, Alt or Windows key is being held down, so I {done}")


def your_window_first(win: winapi.Window, done: str) -> None:
    """Bring `win` to the front. If it shows a login, a CAPTCHA or a code, hand over, then look again."""
    bring_to_front(win)
    asked: set[str] = set()
    while not is_terminal(win) and (why := uia.needs_you(read_through(win))) and why not in asked:
        asked.add(why)  # you said "go on" and it's still there: then it's no reason to ask again
        driving.your_turn(f"{_app_name(win)}: {why}", done)
        bring_to_front(win)


def _still_in_front(win: winapi.Window, done: str) -> None:
    driving.check(done)
    if winapi.front() != win.hwnd:
        raise ToolError(f"'{shown_as(win)}' isn't the window in front, so I {done}")


def _in_front_again(win: winapi.Window, done: str) -> bool:
    """You may have gone to another window while Toby waited for you: then this one comes back. Returns whether it had to."""
    held = getattr(driving.now(), "holds", 0)
    driving.check(done)
    away = winapi.front() != win.hwnd and getattr(driving.now(), "holds", 0) != held
    if away:
        bring_to_front(win, done)
    _still_in_front(win, done)
    return away


def _check_box(win: winapi.Window) -> uia.Field | None:
    """The box the cursor is in, right before typing. Stops if it's no place to type."""
    box = None if is_terminal(win) else uia.cursor()
    if box and box.password:
        raise ToolError("the cursor is in a password box, and I never type in those")
    if box and box.locked:
        raise ToolError(f"the cursor isn't in a box to type in, in {_app_name(win)}. Click in it first, then ask again")
    return box


def _words_only(text: str) -> str:
    return re.sub(r"[\W_]+", "", text).casefold()  # apps change quotes, dashes and spaces on their own


class LooksDifferent(ToolError):
    """The text is in the box, but not as it was typed."""


@timing.part("checking")
def _arrived(before: uia.Field | None, text: str) -> bool | None:
    """Whether `text` is in the box now. None: can't tell, because the app doesn't share what's in it."""
    wanted, now = _words_only(text), before
    if not before or before.text is None or not wanted:
        return None
    for _ in timing.looks(1.5, 0.1):  # apps take a moment to show it
        now = uia.cursor()
        if not now or now.text is None or len(now.text) >= uia.MAX_CHARS:  # longer than what I get to see
            return None
        if _words_only(now.text).count(wanted) > _words_only(before.text).count(wanted):
            return True
    if now.text != before.text:
        raise LooksDifferent("I typed it, but it doesn't look right in the box, so I stopped there. Ask the user to look at it")
    return False


@timing.part("checking")
def _sent(box: str, text: str) -> bool | None:
    """Whether the message left the box named `box`. None: can't tell. Anywhere else, Enter isn't "send"."""
    wanted = _words_only(text)
    if not uia.MESSAGE_BOX.match(box) or not wanted:
        return None
    for _ in timing.looks(2, 0.1):
        now = uia.cursor()
        if not now or now.text is None:
            return None
        if wanted not in _words_only(now.text):
            return True
    raise ToolError("I pressed send, but the message is still in the box, so it probably wasn't sent. "
                    "Ask the user to look; don't send it again")


NOT_SEEN = "I typed it, but can't see it in the box, so I didn't send it"


TYPED = "typed it ✔"
NOT_SENT = "typed it but didn't send it"
LOOKALIKES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u2026": "..."})


def _plain(text: str) -> str:
    """To compare a box with what you approved: only spaces and the shape of quotes and dashes may differ."""
    return re.sub(r"[\s\u200b\ufeff]+", "", text.translate(LOOKALIKES))


def _reads(box: uia.Box | None) -> list[str]:
    """What the message box holds, from each of the two ways to look. []: the app doesn't share it."""
    now = uia.cursor()
    return [t for t in (now and now.text, box and box.text) if t and t.strip()]


def _type_and_send(win: winapi.Window, text: str, where: str, keys: tuple[str, ...], same_box, draft: str = "") -> list[str] | None:
    """Type a message and send it, if the box then holds exactly what you approved. Otherwise nothing is sent, and
    you get what the box holds, for _send_anyway(). Only inside driving.hands().
    same_box(problem): the message box, or an error if it's not the one you approved any more."""
    with driving.hands(f"typing into {where}") as drive:
        try:
            if type_text(win, text, message=True, where=where) is False:
                raise ToolError(NOT_SEEN)
        except LooksDifferent:
            pass  # you decide
        driving.pause(0.15)  # let the app take in the text first
        held = _reads(same_box(NOT_SENT))
        approved = {_plain(draft + text), _plain(text + draft)}
        if not held or any(_plain(h) not in approved for h in held):
            return held
        drive.step = TYPED
        driving.note(TYPED)
        driving.last_moment()
        _press_send(win, text, keys, same_box, held)
    return None


def _press_send(win: winapi.Window, text: str, keys: tuple[str, ...], same_box, held: list[str]) -> None:
    back = _in_front_again(win, NOT_SENT)
    box = same_box(NOT_SENT)
    if back and box and not _cursor_in_message_box(win, box):
        raise ToolError(f"I couldn't put the cursor back in the message box, so I {NOT_SENT}")
    if _reads(box) != held:
        raise ToolError(f"the text in the message box changed, so I {NOT_SENT}")
    _still_in_front(win, NOT_SENT)
    winapi.press(*keys)
    buddy.take_undo()  # sent: taking it out of the box is no undo any more
    now = uia.cursor()
    gone = _sent(box.name if box else now.name if now else "", text)
    verify.later(lambda: gone)


def _send_anyway(win: winapi.Window, text: str, where: str, keys: tuple[str, ...], same_box, held: list[str]) -> None:
    """Show what the box holds and ask. Not inside driving.hands(): you need the keyboard to answer."""
    says = next((h for h in held if _plain(h) != _plain(text)), "").strip()
    if len(says) > SHOWN_IN_FULL:
        raise ToolError(f"the box in {where} holds more than I can show you, so I {NOT_SENT}. Ask the user to look at it")
    if not ask_you(f"I typed it in {where}, but " + (f"the box says “{says}”" if says else
                   f"I can't read the box back. Check that it says “{text}”") + ". Send anyway?",
                   "type_into", {"window": where, "text": says or text, "press_enter": True}):
        raise ToolError("the user didn't say yes to sending it, so it's still in the box, not sent. Don't send it another way")
    with driving.hands(f"sending in {where}"):
        bring_to_front(win)
        box = same_box(NOT_SENT)
        if box and not _cursor_in_message_box(win, box):  # the question took the cursor
            raise ToolError(f"I couldn't put the cursor back in the message box, so I {NOT_SENT}")
        _press_send(win, text, keys, same_box, held)


def _offer_untype(win: winapi.Window, before: uia.Field) -> None:
    """Undo for what was just typed, if the app lets a box's text be put back."""
    now = uia.cursor()
    if not (before.id and before.text is not None and now and now.id == before.id and now.text != before.text):
        return

    def back() -> None:
        with driving.hands(f"undoing in {_app_name(win)}"):
            driving.check("changed nothing")
            problem = uia.put_text(win.hwnd, before.id, now.text, before.text)
            if problem:
                raise ToolError(problem)

    buddy.can_undo(back)


LETTER = (0.02, 0.05)  # seconds between two letters of a message
WORD = 0.25  # seconds after a word; longer than driving.OWN, or Toby would never notice you using the PC meanwhile


PASTE_FROM = 20  # letters: from here the whole text goes in at once. Fast typing loses letters: some apps read them too late
BAR = 58  # characters that fit in the bar's row


def _typing_now(where: str, typed: str) -> str:
    """For the bar: "WhatsApp, Mom: “I'll be la”". The newest words stay when it gets too long."""
    typed, room = " ".join(typed.split()), max(20, BAR - len(where))
    return f"{where}: “{typed if len(typed) <= room else '…' + typed[-room:]}”"


@timing.part("typing")
def type_text(win: winapi.Window, text: str, send: tuple[str, ...] = (), message: bool = False,
              where: str = "") -> bool | None:
    """Type into `win` and nowhere else, then press the `send` keys: letter by letter, or a longer text at once with
    Ctrl+V. Checks the window again before every part and before sending. Returns whether it's really there, or sent; None: can't tell.
    message: to a person, so letter by letter, if you want to watch that. where: for the bar, "WhatsApp, Mom"."""
    with driving.hands(f"typing into {_app_name(win)}") as drive:
        bring_to_front(win)
        # longer would take minutes, and nobody watches while they work in another app
        slowly = message and driving.watch_typing and len(text) <= SHOWN_IN_FULL and not drive.holds
        terminal = is_terminal(win)
        at_once = not slowly and not terminal and (len(text) > PASTE_FROM or "\n" in text)
        size, so_far = 20 if terminal else 1, "typed nothing" if at_once else "stopped typing part-way"
        before = _check_box(win) if text else None  # a shortcut alone, like Ctrl+K, needs no box
        if before and driving.point(before.rect, f"typing into “{before.name[:40]}”" if before.name else ""):
            _still_in_front(win, "typed nothing")
            name, before = before.name, _check_box(win)
            if not before or before.name != name:
                raise ToolError("the cursor moved to another place, so I typed nothing")
        holds = drive.holds

        def same_box() -> None:
            nonlocal holds
            _in_front_again(win, so_far)
            if drive.holds != holds:  # you did something meanwhile, maybe in another box
                holds, box = drive.holds, uia.cursor()
                if before and (not box or box.name != before.name):
                    raise ToolError(f"you moved the cursor to another box, so I {so_far}")

        where, typed = where or _app_name(win), ""
        if at_once:
            drive.step = _typing_now(where, text)
            with _borrowed_clipboard():
                winapi.set_clipboard(text)
                same_box()
                if winapi.modifier_held():
                    raise ToolError("a Ctrl, Shift, Alt or Windows key is being held down, so I typed nothing")
                winapi.press("ctrl", "v")
                if (seen := _arrived(before, text)) is None:
                    time.sleep(0.5)  # apps read the clipboard a moment after the key press
        for i, line in enumerate(text.split("\n") if not at_once else ()):
            if i:
                same_box()
                typed += "\n"
                winapi.press("shift", "enter")  # a new line; Enter alone would send it in a chat
            for start in range(0, len(line), size):
                same_box()
                part = line[start:start + size]
                winapi.type_chars(part)
                typed += part
                drive.step = _typing_now(where, typed)
                driving.pause(0.01 if not slowly else WORD if part == " " else random.uniform(*LETTER))
        if not at_once:
            seen = _arrived(before, text)
        if send:
            if seen is False:
                raise ToolError(NOT_SEEN)
            if text:  # a shortcut alone, like Ctrl+K, sends nothing
                driving.last_moment()
            _still_in_front(win, "typed it but didn't send it")
            winapi.press(*send)
            seen = _sent(before.name, text) if before else None
        elif seen:
            _offer_untype(win, before)
        return seen


def _check_typed(seen: bool | None, sent: bool = False) -> None:
    """type_text() looked already. None: the app doesn't share its text, so there was nothing to look at.
    False is sure only after sending (the text is still in the box): some editors have a box that always reads as empty."""
    if seen is not None:
        verify.later(lambda: seen if sent else seen or None)


# shortcut: English names only; in another language Enter still asks
SEARCH_BOX = re.compile(r"\b(search|find)\b", re.I)
FILE_NAME = re.compile(r"file name:?", re.I)  # in Windows' own Save as and Open; before it writes over a file, Windows asks
STARTS_THINGS = {"searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe", "explorer.exe"}  # Enter there opens a program


def _search_box(win: winapi.Window) -> str:
    """The name of the search or file name box the cursor is in, once `win` is in front: Enter sends nothing there.
    "" if it's any other box, or I can't tell."""
    box = uia.cursor()
    if not box or box.password or box.locked or win.exe.lower() in STARTS_THINGS or uia.MESSAGE_BOX.match(box.name):
        return ""
    file_name = FILE_NAME.fullmatch(box.name) and winapi.window_class(win.hwnd) == "#32770"  # Windows' own dialogs
    return box.name if file_name or SEARCH_BOX.search(box.name) else ""


def _write_in(win: winapi.Window, box: int, text: str) -> None:
    """Put text at the end of the app's own text box. No keyboard, no window in front: you go on working meanwhile."""
    driving.check("wrote nothing")
    before = winapi.box_text(box)
    winapi.write_box(box, ("\n" if before and not before.endswith("\n") else "") + text)
    after = winapi.box_text(box)
    if _words_only(after) != _words_only(before + text):
        raise LooksDifferent(f"I wrote it in {_app_name(win)}, but it doesn't look right there. Ask the user to look at it")

    def back() -> None:
        if winapi.box_text(box) != after:
            raise ToolError("the text there has changed since, so I left it alone")
        winapi.write_box(box, "", keep=before)

    buddy.can_undo(back)
    driving.note("while you work")
    verify.later(lambda: True)


def _prepare_typing(a: dict) -> dict:
    a = {**a, "text": _typable(a["text"]), "win": find_window_soon(a["window"]), "search": "", "to": ""}
    a["box"] = 0 if _messenger(a["win"]) else winapi.text_box(a["win"].hwnd)
    if not a["text"]:
        raise ToolError("there is nothing to type")
    if a["box"]:
        return a
    if a.get("press_enter") and "\n" not in a["text"] and not is_terminal(a["win"]):
        with driving.hands(f"looking at {_app_name(a['win'])}"):  # only the window in front says where its cursor is
            before = winapi.front()
            bring_to_front(a["win"])
            a["search"] = _search_box(a["win"])
            if not a["search"] and before != a["win"].hwnd:
                winapi.focus(before)  # you'll be asked first, so stay where you were
    if a.get("press_enter") and not a["search"] and _messenger(a["win"]):
        a["to"] = _chat_in(a["win"])
    if _typing_is_risky(a) and len(a["text"]) > SHOWN_IN_FULL:
        raise ToolError(f"that's too long to show in full for approval; keep it under {SHOWN_IN_FULL} characters")
    return a


def _chat_in(win: winapi.Window) -> str:
    """Who gets it if Enter is pressed there. "" when that isn't clear."""
    boxes = uia.message_boxes(read_through(win))
    return _open_chat(_messenger(win), win._replace(title=winapi.title(win.hwnd)), boxes[0]) if len(boxes) == 1 else ""


def _typing_is_risky(a: dict) -> bool:
    if a.get("box"):  # it lands on a page, like Notepad's: nothing is sent, and undo takes it out again
        return False
    win, enter = a.get("win"), a.get("press_enter") and not a.get("search")
    return bool(not win or enter or is_terminal(win) or "\n" in a.get("text", "") and win.exe.lower() in CODE_APPS)


def _typing_line(a: dict) -> str:
    text, win = a.get("text", ""), a.get("win")
    shown = text if len(text) <= SHOWN_IN_FULL else f"{text[:SHOWN_IN_FULL]}… ({len(text)} characters)"
    sends = a.get("press_enter") and win and not a.get("search") and _messenger(win)
    return (f"typing “{shown}” into “{shown_as(win) if win else a.get('window', '')}”"
            + (f", to “{a['to']}”" if a.get("to") else " (I can't see which chat is open, so check it first)" if sends else "")
            + (" to search" if SEARCH_BOX.search(a.get("search", "")) else " and pressing Enter" if a.get("press_enter") and not a.get("box") else ""))


@tool("Type or write text into an open app's window, where its cursor is, of any length. press_enter also sends/submits it.",
      {"window": _str("App or part of the window title"), "text": _str("Exactly what to type. To write about a topic: the whole article, 250+ words with line breaks"),
       "press_enter": {"type": "boolean"}}, ["window", "text"],
      confirm=_typing_is_risky, describe=_typing_line, risk="write", prepare=_prepare_typing)
def type_into(window: str, text: str, press_enter: bool = False, win: winapi.Window | None = None, search: str = "",
              box: int = 0, to: str = "") -> str:
    """search: the search box it was in when this was allowed. Enter anywhere else could send something.
    to: the chat that was open then.
    box: the app's own text box, which needs no keyboard."""
    win = win or find_window(window)
    if box:
        _write_in(win, box, text)
        return f"Typed into {_app_name(win)}."
    app, held = _messenger(win), None

    def same_box(problem: str) -> uia.Box | None:
        boxes = uia.message_boxes(read_through(win))
        box = boxes[0] if len(boxes) == 1 else None
        if (box and box.name) != name:
            raise ToolError(f"another chat is open now, so I {problem}")
        return box

    with driving.hands(f"typing into {_app_name(win)}"):
        your_window_first(win, "typed nothing")
        if search and _search_box(win) != search:
            raise ToolError("the cursor isn't in the search box any more, so I typed nothing")
        if app and press_enter and not search:
            if _chat_in(win) != to:
                raise ToolError("another chat is open now, so I typed nothing")
            boxes = uia.message_boxes(read_through(win))
            name = boxes[0].name if len(boxes) == 1 else None
            held = _type_and_send(win, text, app, ("enter",), same_box)
        else:
            _check_typed(type_text(win, text, ("enter",) if press_enter else (), message=bool(app)), press_enter)
    if held is not None:
        _send_anyway(win, text, app, ("enter",), same_box, held)
    driving.go_back(win)
    return f"{'Searched in' if SEARCH_BOX.search(search) else 'Entered in' if search else 'Sent in' if press_enter else 'Typed into'} {_app_name(win)}."


# ==== buttons and menus =============================================================

def _button_path(button: str) -> list[str]:
    return [p for p in (" ".join(part.split()) for part in re.split(r"\s*[>›→]\s*", _typable(button))) if p]


def _button_risk(a: dict) -> str:
    """about: what _prepare_click() saw of the first one. For what's in a menu, only its name is known yet."""
    names, about = a.get("path") or _button_path(a.get("button", "")), a.get("about")
    about = about if isinstance(about, tuple) else ()  # from the AI it would be a list
    return max((buttons.risk(n, *(about if i == 0 else ())) for i, n in enumerate(names)), key=RISKS.index, default="write")


def _click_line(a: dict) -> str:
    path = a.get("path") or _button_path(a.get("button", ""))
    unsure = _button_risk(a) == "sensitive" and not any(buttons.FINAL.search(n) for n in path)
    return (f"clicking “{' › '.join(path)}” in “{shown_as(a['win']) if a.get('win') else a.get('window') or 'this app'}”"
            + (" (I can't tell for sure what that button does)" if unsure else ""))


ON_A_PAGE = "On the web page: "  # opens an error that lists names from a page: others wrote those (trust.py)


def _on_a_page(win: winapi.Window) -> str:
    from . import setups

    return ON_A_PAGE if win.exe.lower() in setups.BROWSERS else ""


def find_button(win: winapi.Window, name: str, wait: float = 0) -> uia.Control:
    """The one button, menu, tab or link called `name` in this window, its open menus and its dialogs.
    wait: seconds a menu may take to open."""
    end = time.monotonic() + wait
    while True:
        windows = winapi.family(win.hwnd)
        found = uia.matching(name, uia.controls(windows, uia.same_name(name)))
        if found or time.monotonic() >= end:
            break
        driving.check("pressed nothing more")
        time.sleep(0.1)
    if not found:
        seen = list(dict.fromkeys(c.name[:40] for c in uia.controls(windows)))
        raise ToolError(f"{_on_a_page(win) if seen else ''}I see no button called “{name}” in {_app_name(win)}. " + (
            f"Some that are there: {', '.join(seen[:25])}" if seen else "The app doesn't share its buttons with me"))
    if len(found) > 1:
        raise ToolError(f"{_on_a_page(win)}there are {len(found)} buttons like “{name}” in {_app_name(win)}: "
                        f"{', '.join(dict.fromkeys(c.name[:40] for c in found[:10]))}. Ask the user which one")
    return found[0]


def _prepare_click(a: dict) -> dict:
    win = find_window_soon(a["window"]) if a.get("window") else current_window()
    path = _button_path(a["button"])
    if not path:
        raise ToolError("which button?")
    button = find_button(win, path[0], 5 if a.get("shown") else 0)
    first = button.name
    if a.get("shown") and uia.same_name(first) != uia.same_name(path[0]):
        raise ToolError(f"{_on_a_page(win)}there is “{first}”, not the “{path[0]}” the user showed me, so I pressed nothing")
    return {**a, "win": win, "path": [first, *path[1:]], "about": (button.inner, button.kind)}


@tool("Press a button, menu, tab, link or tick box in an open app, by its name: 'click Export', 'File > Save as'.",
      {"button": _str("Name as shown, or a menu path like 'File > Save as'"),
       "window": _str("App or title; empty: the window they're in")}, ["button"],
      confirm=_button_risk, risk="write", prepare=_prepare_click,
      describe=_click_line)
def click_button(button: str, window: str = "", win: winapi.Window | None = None, path: list | None = None,
                 shown: bool = False, about: tuple = ()) -> str:  # shown: a step of showme.py, so exactly that button; it may take a moment
    if not win:
        ready = _prepare_click({"button": button, "window": window})
        win, path, about = ready["win"], ready["path"], ready["about"]
    asked = _button_risk({"path": path, "about": about}) == "sensitive"
    done: list[str] = []
    with driving.hands(f"clicking in {_app_name(win)}"):
        your_window_first(win, "pressed nothing")
        for name in path:
            so_far = f"pressed only “{' › '.join(done)}”" if done else "pressed nothing"
            control = find_button(win, name, wait=2 if done else 0)
            if uia.same_name(control.name) != uia.same_name(name):  # you said yes to that name, not to one like it
                raise ToolError(f"{_on_a_page(win)}there is “{control.name}”, not “{name}”, so I {so_far}")
            if not asked and buttons.risk(control.name, control.inner, control.kind) == "sensitive":  # the question never came
                raise ToolError(f"“{control.name}” may do something that can't be taken back, so I {so_far}. Ask the user to press it")
            driving.check(so_far)
            if winapi.front() not in winapi.family(win.hwnd):
                raise ToolError(f"'{shown_as(win)}' isn't the window in front, so I {so_far}")
            did = press_button(win, control, undo=len(path) == 1)  # an item in a menu is gone when the menu closes
            done.append(control.name)
        if did != "opened":  # an open menu would close
            driving.go_back(win)
    return f"Clicked “{' › '.join(done)}” in {_app_name(win)}. I can't see what that did."


def _offer_unpress(win: winapi.Window, did: str, before: tuple | None, control: uia.Control) -> None:
    """Undo for a tick box, tab or opened menu. What any other button did, only the app knows."""
    if not before:
        return
    time.sleep(0.2)  # let the app show it
    after = uia.state(control, did, winapi.family(win.hwnd))
    if not after or (after[0].id, after[1]) == (before[0].id, before[1]):  # nothing changed that I can see
        return

    def back() -> None:
        with driving.hands(f"undoing in {_app_name(win)}"):
            driving.check("changed nothing")
            problem = uia.press_back(winapi.family(win.hwnd), did, before, after)
            if problem:
                raise ToolError(problem)

    buddy.can_undo(back)


def press_button(win: winapi.Window, control: uia.Control, undo: bool = False) -> str:
    """Press what find_button() found. Only inside driving.hands(), right after driving.check().
    undo: offer to undo it, if it's a tick box, a tab or a menu."""
    waited = driving.point(control.rect, f"pressing “{control.name[:40]}”")
    if not waited and buttons.risk(control.name, control.inner, control.kind) == "sensitive":  # "Send", "Delete"
        driving.last_moment()
        waited = True
    if waited:
        driving.check(f"didn't press “{control.name}”")
        if winapi.front() not in winapi.family(win.hwnd):
            raise ToolError(f"'{shown_as(win)}' isn't the window in front any more, so I didn't press “{control.name}”")
    try:
        before = uia.state(control, uia.kind_of_press(control), winapi.family(win.hwnd)) if undo else None
        driving.check(f"didn't press “{control.name}”", hold=False)
        did = uia.press(control)
    except ToolError:
        raise
    except Exception as exc:  # the app was asked already, so trying again could press it twice
        raise ToolError(f"{_app_name(win)} didn't answer when I pressed “{control.name}”, so it may or may not have "
                        "worked. Ask the user to look; don't press it again") from exc
    driving.note("with the app's own button")
    if did:
        _offer_unpress(win, did, before, control)
        return did
    # the app has no way for it, so do what you'd do without a mouse: go to it and press a key
    if not uia.focus(control):
        raise ToolError(f"{_app_name(win)} doesn't let me press “{control.name}”")
    driving.check(f"didn't press “{control.name}”")
    if winapi.front() not in winapi.family(win.hwnd) or winapi.modifier_held():
        raise ToolError(f"I didn't press “{control.name}”: another window came to the front, or a key is held down")
    winapi.press("space" if control.kind in ("Button", "SplitButton", "CheckBox", "RadioButton") else "enter")
    driving.note("with the keyboard")
    return "pressed"


# ==== where you are =================================================================

SELECTION_CHARS = 3000  # what the AI can rewrite in one go


def current_window() -> winapi.Window:
    """The window the user was in when they asked."""
    task = tasks.current()
    win = winapi.window(task.window if task else winapi.last_window)
    if not win:
        raise ToolError("I can't tell which window you mean. Click in it, then ask me again")
    return win


@contextlib.contextmanager
def _borrowed_clipboard(why: str = "using the text you selected"):
    """Use the clipboard, then put back what the user had copied."""
    with driving.hands(why):
        saved = winapi.save_clipboard()
        try:
            yield
        finally:
            winapi.put_clipboard(saved)
            clips.skip()


def copy_selection(win: winapi.Window) -> str:
    """The text selected in `win`, by pressing Ctrl+C there. "" if nothing is selected.
    shortcut: VS Code copies the whole line when nothing is selected, and that looks the same here."""
    if is_terminal(win):
        raise ToolError("I can't use a selection in a terminal: Ctrl+C there can stop what's running")
    with _borrowed_clipboard():
        bring_to_front(win)
        before = winapi.clipboard_count()
        winapi.press("ctrl", "c")
        for _ in range(20):
            time.sleep(0.05)
            if winapi.clipboard_count() != before and (text := winapi.get_clipboard()):
                return text
    return ""


def _undo_rewrite(win: winapi.Window, original: str, new: str) -> None:
    """Ctrl+Z in that window, but only while the rewrite is the thing it would undo."""
    def flat(text: str) -> str:
        return " ".join(text.split())

    def still_there() -> bool:
        return flat(new) in flat(uia.read(win.hwnd))

    with driving.hands(f"undoing in {_app_name(win)}"):
        if still_there():
            bring_to_front(win)
            winapi.press("ctrl", "z")
            time.sleep(0.3)
            if flat(new) in flat(original) or not still_there():
                return
        winapi.set_clipboard(original)
    raise ToolError("I can't be sure Ctrl+Z would undo the right thing there, so I put your original text on the "
                    "clipboard; paste it where you want it")


def _prepare_rewrite(a: dict) -> dict:
    win = current_window()
    if is_terminal(win):
        raise ToolError("text in a terminal can't be rewritten in place")
    return {**a, "win": win}


@tool("Rewrite the text the user has selected in the app they're in, in place: 'make this polite', 'translate it "
      "to Hindi', 'shorter', 'fix the grammar'.", {"how": _str("The change they asked for")}, ["how"],
      describe=lambda a: f"rewriting the text you selected in “{shown_as(a['win']) if a.get('win') else 'this app'}” "
      f"({a.get('how', '')})", risk="write", prepare=_prepare_rewrite)
def rewrite_selection(how: str, win: winapi.Window | None = None) -> str:
    win = win or current_window()
    text = copy_selection(win)
    if not text.strip():
        raise ToolError(f"no text is selected in {_app_name(win)}")
    if len(text) > SELECTION_CHARS:
        raise ToolError(f"that's {len(text)} characters; select at most {SELECTION_CHARS} at a time")
    new = rewrite_text(text, how).strip()
    new = text[:len(text) - len(text.lstrip())] + new + text[len(text.rstrip()):]  # keep the spacing around it
    with _borrowed_clipboard():
        winapi.set_clipboard(new)
        if winapi.modifier_held():
            raise ToolError("a Ctrl, Shift, Alt or Windows key is being held down, so I changed nothing")
        _still_in_front(win, "changed nothing")  # you moved on while the AI was thinking
        winapi.press("ctrl", "v")
        buddy.can_undo(lambda: _undo_rewrite(win, text, new))
        time.sleep(0.5)  # apps read the clipboard a moment after the key press
    driving.go_back(win)
    verify.later(lambda: " ".join(new.split()) in " ".join(uia.read(win.hwnd).split()) or None)  # it may be out of view
    return f"Rewrote it in {_app_name(win)}. Say \"undo that\" to get the old text back."


WINDOW_CHARS = 4000


@tool("Read the text in the window the user is in, for 'what's this error?', 'fix this', 'what does this say?'. "
      "Explain it simply and name the fix; change something only if they asked for that.",
      describe=lambda a: f"reading the text in “{shown_as(a['win']) if a.get('win') else 'the window you are in'}”",
      risk="read", prepare=lambda a: {**a, "win": current_window()})
def read_window(win: winapi.Window | None = None) -> str:
    from . import clips, setups

    win = win or current_window()
    if clips._private(win.exe, win.title, config.load()):
        raise ToolError("that window is private, so I don't read it")
    hidden = win.exe.lower() in setups.BROWSERS and not uia.shares_page(win.hwnd)
    text = "" if hidden else uia.read(win.hwnd)  # hidden: it would be the browser's own buttons
    if not text and not is_terminal(win):  # the app doesn't share its text
        text = copy_selection(win)
    whole = text
    if hidden:
        if not text.strip():
            raise ToolError(f"I can't see the page in {_app_name(win)}. A page that's covered or minimized is asleep: "
                            "bring it to the front, or select the part you mean, and ask me again")
        text = f"(only what they selected: the browser doesn't share the page itself)\n{text}"
    if not text.strip():
        raise ToolError(f"I can't read the text in {_app_name(win)}. Select the part you mean and ask me again"
                        if not is_terminal(win) else "I can't read the text in that terminal")
    carry.offer("text", whole, "what they selected" if hidden else "the text in the window" if len(whole) < uia.MAX_CHARS
                else "the first part of the text in the window", carry.window(win))
    if len(text) > WINDOW_CHARS:  # the news is at the end of a terminal, and at the start of anything else
        text = "…" + text[-WINDOW_CHARS:] if is_terminal(win) else text[:WINDOW_CHARS] + "…"
    return f"Window: {win.title}\n{text}"


PAGE = "msedgewebview2.exe"  # shows the web page inside an app

# What sends a message in each app, and what its window title calls it. Fix it here when an app changes.
MESSENGERS = {
    "WhatsApp": (("whatsapp", "whatsapp web", "whatsapp business"), ("enter",)),
    "Teams": (("microsoft teams",), ("enter",)),
    "Gmail": (("gmail",), ("ctrl", "enter")),
    "Outlook": (("outlook",), ("ctrl", "enter")),
    "Telegram": (("telegram", "telegram web"), ("enter",)),
    "Discord": (("discord",), ("enter",)),
    "Signal": (("signal",), ("enter",)),
}
# These put the chat's name or a counter in the title, sometimes without their own name.
MESSENGER_EXES = {"telegram.exe": "Telegram", "discord.exe": "Discord", "signal.exe": "Signal"}
# Folders and pages, not a person or a mail: "Inbox (4)", "Chat", or nothing at all.
NOT_A_CHAT = re.compile(r"(inbox|sent|drafts?|starred|snoozed|important|spam|bin|trash|all mail|search results.*|"
                        r"compose.*|new message|chats?|activity|calendar|calls|teams|files)?[\W\d]*", re.I)


def _messenger(win: winapi.Window) -> str | None:
    if win.exe.lower() in MESSENGER_EXES:
        return MESSENGER_EXES[win.exe.lower()]
    parts = [re.sub(r"^\(\d+\)\s*", "", p).strip().lower() for p in re.split(r"\s+[-–—|]\s+", win.title)]
    return next((app for app, (names, _) in MESSENGERS.items() if any(n in parts for n in names)), None)


def read_through(win: winapi.Window) -> int:
    """The window to read a messenger's screen in. WhatsApp's app is a web page in a frame, both windows of their own:
    reading it through the frame takes seconds, through the page a moment. The frame, unless the page is surely its own."""
    app = _messenger(win)
    if not app or win.exe.lower() == PAGE:
        return win.hwnd
    pages = [w.hwnd for w in winapi.windows()
             if w.exe.lower() == PAGE and _messenger(w) == app and winapi.started_by(w.hwnd, win.hwnd)]
    return pages[0] if len(pages) == 1 else win.hwnd


def put_cursor(win: winapi.Window, box: uia.Box, in_frame) -> bool:
    """Put the cursor in `box`, with `win` in front. A box from the page's window may bring that one to the front
    instead, or not get the cursor: then once more, slowly, with the same box as the app's own window shows it.
    in_frame(hwnd): that box, or None. Only inside driving.hands()."""
    there = uia.focus(box)
    if read_through(win) == win.hwnd or there and winapi.front() == win.hwnd:
        return there
    log.info("the cursor didn't go through the page's window; trying the app's own")
    bring_to_front(win)
    box = in_frame(win.hwnd)
    return bool(box) and uia.focus(box)


def _cursor_in_message_box(win: winapi.Window, box: uia.Box) -> bool:
    def in_frame(hwnd: int) -> uia.Box | None:
        same = [b for b in uia.message_boxes(hwnd) if b.name == box.name]  # the name says whose chat it is
        return same[0] if len(same) == 1 else None

    return put_cursor(win, box, in_frame)


def _message_box(win: winapi.Window) -> uia.Box:
    boxes = uia.message_boxes(read_through(win))
    if len(boxes) != 1:
        raise ToolError("more than one message box is open there; close the others first" if boxes else
                        f"I can't find a message box in {_app_name(win)}. Open the chat, or click Reply, then ask again")
    return boxes[0]


def _open_chat(app: str, win: winapi.Window, box: uia.Box) -> str:
    """Who or which mail a message typed now would go to. "" when that isn't clear."""
    in_box = re.match(r"(?:type|write)(?: a)?(?: message| reply)? to (.+)|message (?!body)(?:to )?(.+)", box.name, re.I)
    if app in ("WhatsApp", "Teams", "Discord") and in_box:  # "Message @Mom" in Discord
        name = (in_box[1] or in_box[2]).removeprefix("@")
    elif app == "Teams":  # "Chat | Mom | Microsoft Teams"
        name = re.split(r"\s+\|\s+microsoft teams", win.title, flags=re.I)[0].split(" | ")[-1]
    elif app == "Gmail":  # "Lunch on Friday - me@example.com - Gmail"
        subject = re.match(r"(.+) - \S+@\S+ - gmail", win.title, re.I)
        name = subject[1] if subject else ""
    elif app in ("Telegram", "Signal"):  # the box is just "Message" there
        name = uia.heading(win.hwnd, box)
        name = "" if name.lower() == app.lower() else name  # the app's own title bar
    else:
        name = ""
    name = re.sub(r"^\(\d+\)\s*", "", _typable(name)).strip(" .…")
    return "" if NOT_A_CHAT.fullmatch(name) and not in_box else name[:80]


def sendable(text: str) -> str:
    """The text as it will be typed, or why it can't be."""
    carried, text = isinstance(text, carry.Taken), _typable(text)
    if carried and len(text) > SHOWN_IN_FULL:  # never cut: they'd think that was all of it
        raise ToolError(f"that's {len(text)} characters, and a message can have {SHOWN_IN_FULL}. Ask the user which part to send (hold_part), "
                        "or whether to put all of it in a file (desktop_doc) and send that")
    if not text or len(text) > SHOWN_IN_FULL:
        raise ToolError(f"the reply must be 1 to {SHOWN_IN_FULL} characters, so the approval can show all of it")
    return text


def prepare_reply(a: dict, win: winapi.Window | None = None) -> dict:
    win = win or current_window()
    app = _messenger(win)
    if not app:
        raise ToolError(f"'{shown_as(win)}' isn't WhatsApp, Gmail, Outlook, Teams, Telegram, Discord or Signal")
    text, said = sendable(a["text"]), a.get("chat", "").strip()
    box = _message_box(win)
    to = _open_chat(app, win, box)
    if not to and not said:
        raise ToolError(f"I can't see who the open chat in {app} is with. Ask the user, then call this again with chat")
    if to and said and said.lower() not in to.lower() and to.lower() not in said.lower():
        raise ToolError(f"the open chat is “{to}”, not “{said}”. Open the right one first")
    return {**a, "text": text, "chat": said, "win": win, "app": app, "to": to, "draft": box.text}


def reply_line(a: dict) -> str:
    who = a.get("to") or a.get("chat", "")
    line = (f"{'drafting' if a.get('send') is False else 'sending'} “{a.get('text', '')}” to “{who}” "
            f"in {a.get('app', 'this app')}")
    if a.get("draft"):
        draft = a["draft"] if len(a["draft"]) <= 200 else a["draft"][:200] + "…"
        line += f", together with what's already in the box: “{draft}”"
    if not a.get("to"):
        line += f" (I can't see which chat is open; you said “{who}”, so check it first)"
    return line


@tool("Reply in the chat or mail the user has open ('reply saying I'll come at 6'): WhatsApp, "
      "Gmail, Outlook, Teams, Telegram, Discord or Signal.",
      {"text": _str("Exact reply"), "chat": _str("Who it's for, only if the user said"),
       "send": {"type": "boolean", "description": "false: only draft it"}}, ["text"],
      confirm=lambda a: a.get("send") is not False or "\n" in a.get("text", ""),
      describe=reply_line, risk="write", prepare=prepare_reply)
def reply_here(text: str, chat: str = "", send: bool = True, win: winapi.Window | None = None, app: str = "",
               to: str = "", draft: str = "") -> str:
    def same_chat(problem: str) -> uia.Box:
        box = _message_box(win)
        if _open_chat(app, win._replace(title=winapi.title(win.hwnd)), box) != to:
            raise ToolError(f"another chat is open now, so I {problem}")
        return box

    where, held = f"{app}, {(to or chat)[:30]}", None
    with driving.hands(f"replying in {app}"):
        bring_to_front(win)
        box = same_chat("typed nothing")
        if box.text != draft:
            raise ToolError("the text in the message box changed, so I typed nothing")
        if not _cursor_in_message_box(win, box):  # outside the box, letters are shortcuts: in Gmail they archive and delete
            raise ToolError("I couldn't put the cursor in the message box, so I typed nothing")
        if send:
            held = _type_and_send(win, text, where, MESSENGERS[app][1], same_chat, draft)
        else:
            _check_typed(type_text(win, text, message=True, where=where))
    if held is not None:
        _send_anyway(win, text, where, MESSENGERS[app][1], same_chat, held)
    if send:  # a draft stays in front: you want to read it
        driving.go_back(win)
    return f"{'Sent to' if send else 'Drafted for'} {to or chat} in {app}{'' if send else ', not sent'}."


# ==== web ===========================================================================

SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com", "gmail": "https://mail.google.com",
    "github": "https://github.com", "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai",
    "linkedin": "https://www.linkedin.com", "instagram": "https://www.instagram.com", "twitter": "https://x.com",
    "x": "https://x.com", "netflix": "https://www.netflix.com", "leetcode": "https://leetcode.com",
    "reddit": "https://www.reddit.com", "amazon": "https://www.amazon.in", "maps": "https://maps.google.com",
    "drive": "https://drive.google.com", "whatsapp web": "https://web.whatsapp.com", "wikipedia": "https://wikipedia.org",
    "docs": "https://docs.google.com/document/", "sheets": "https://docs.google.com/spreadsheets/",
    "calendar": "https://calendar.google.com",
    "yt": "https://www.youtube.com", "you tube": "https://www.youtube.com", "insta": "https://www.instagram.com",
    "fb": "https://www.facebook.com", "facebook": "https://www.facebook.com", "flipkart": "https://www.flipkart.com",
}
APP_SITES = {  # what many people have as an app
    "Slack": "https://app.slack.com", "Notion": "https://www.notion.so", "Zoom": "https://app.zoom.us/wc",
    "Outlook": "https://outlook.live.com/mail/", "Teams": "https://teams.microsoft.com",
    "Discord": "https://discord.com/channels/@me", "Spotify": "https://open.spotify.com",
    "WhatsApp": "https://web.whatsapp.com", "Telegram": "https://web.telegram.org",
}
SITES.update({name.lower(): link for name, link in APP_SITES.items()})
SEARCH = {
    "google": "https://www.google.com/search?q={}", "youtube": "https://www.youtube.com/results?search_query={}",
    "github": "https://github.com/search?q={}", "wikipedia": "https://en.wikipedia.org/w/index.php?search={}",
    "amazon": "https://www.amazon.in/s?k={}", "maps": "https://www.google.com/maps/search/{}",
}


def _site(name: str) -> str | None:
    """The website by that name: "docs" and "google docs" are the same one."""
    q = _normal(name)
    return SITES.get(q) or SITES.get(re.sub(r"^(google|microsoft|ms) ", "", q))


OPENED = "opened {} in the browser. I can't see the page, and nothing on it was clicked or played"


def _browse(link: str) -> str:
    """Open a page, or go to its tab if that site is open already. Returns what happened."""
    from . import browser

    with private.out("a page for your browser"):
        there = browser.go_to_tab(link)
    if there:  # not its title: the page wrote that
        return "It was open already, so I went to its tab. I can't see the page, and nothing on it was clicked or played"
    if private.browse(link) is False:
        raise ToolError("the browser didn't open the page")
    return OPENED.format(link)


def _web_desc(a: dict) -> str:
    if a.get("query"):
        return f"searching {a.get('site') or 'google'} for '{a['query']}'"
    return f"opening {a.get('url', 'website')}"


@tool("Open a website, or search a site in the browser (site='youtube' finds videos, doesn't play them).",
      {"url": _str("Site name or URL to open, e.g. 'youtube', 'github.com'"),
       "query": _str("Search text, if searching"),
       "site": _str("Where to search", enum=list(SEARCH))},
      describe=_web_desc, risk="read")
def open_web(url: str = "", query: str = "", site: str = "google") -> str:
    if query:
        link = SEARCH.get(site, SEARCH["google"]).format(urllib.parse.quote_plus(query))
    elif url:
        link = _site(url) or (url if re.match(r"https?://", url) else "https://" + url.strip())
    else:
        raise ToolError("need a url or a query")
    return _browse(link)


# ==== files =========================================================================

_SHELL_FOLDERS = {"desktop": "Desktop", "documents": "Personal", "pictures": "My Pictures", "music": "My Music",
                  "videos": "My Video", "downloads": "{374DE290-123F-4565-9164-39C4925E467B}"}
# Their app only shows or plays these. Anything else may run something, so Toby asks first.
JUST_SHOWN = set(".txt .md .log .csv .tsv .rtf .pdf .doc .docx .odt .xls .xlsx .ods .ppt .pptx .odp .epub .srt .json .yaml .yml "
                 ".toml .png .jpg .jpeg .gif .bmp .webp .heic .tif .tiff .ico .mp3 .wav .m4a .flac .ogg .opus .aac .wma "
                 ".mp4 .mkv .mov .avi .webm .wmv .m4v .zip .7z .rar".split())


def known_folder(name: str) -> Path | None:
    key = _normal(name).removesuffix(" folder")
    if key in ("home", "user", "profile"):
        return Path.home()
    reg = _SHELL_FOLDERS.get(key)
    if not reg:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as k:
            return Path(winreg.QueryValueEx(k, reg)[0])
    except OSError:
        return Path.home() / key.capitalize()


SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".venv", "venv", "appdata", "$recycle.bin"}


def _keep_dirs(dirs: list[str]) -> list[str]:
    return [d for d in dirs if d.lower() not in SKIP_DIRS and not d.startswith(".")]


def _resolve(path: str) -> Path:
    return known_folder(path) or Path(os.path.expandvars(os.path.expanduser(path.strip().strip('"'))))


def _may_run(path: Path) -> bool:
    """Whether opening this could start a program. Not when there is nothing to open."""
    return path.suffix.lower() not in JUST_SHOWN and not path.is_dir() and (bool(path.suffix) or path.exists())


@tool("Open a file or folder. Accepts 'downloads', 'desktop', 'documents' etc., or a full path.",
      {"path": _str("Folder name or full path")}, ["path"],
      confirm=lambda a: _may_run(_resolve(a.get("path", ""))),
      describe=lambda a: f"opening {a.get('path', '')}", risk="read")
def open_path(path: str) -> str:
    target = _resolve(path)
    if ":" in str(target)[2:]:  # "report.exe:x.pdf": a second file hidden behind the first
        raise ToolError(f"{target} isn't a normal path")
    if not target.exists():
        raise ToolError(f"{target} doesn't exist")
    os.startfile(target)
    return f"asked Windows to open {target}"


@tool("Find files by name in the user's folders (Desktop, Documents, Downloads, ...).",
      {"name": _str("Part of the file name, e.g. 'resume'"),
       "folder": _str("Where to look; default: all user folders")}, ["name"],
      describe=lambda a: f"searching for '{a.get('name', '')}'", risk="read")
def find_files(name: str, folder: str = "") -> str:
    hits = files_named(name, folder)
    if not hits:
        return f"no files matching '{name}'"
    if len(hits) == 1 and os.path.isfile(hits[0]):  # with more of them, which one is not for Toby to guess
        carry.offer("picture" if Path(hits[0]).suffix.lower() in filework.PICTURES else "file", hits[0], "", Path(hits[0]).parent.name)
    dated = sorted(((os.path.getmtime(h) if os.path.exists(h) else 0.0, h) for h in dict.fromkeys(hits)), reverse=True)[:15]
    return "\n".join(h for _, h in dated) + (  # "my latest resume", "the previous version"
        f"\n(newest first, changed: {', '.join(f'{dt.datetime.fromtimestamp(at):%Y-%m-%d}' for at, _ in dated)})" if len(dated) > 1 else "")


def files_named(name: str, folder: str = "") -> list[str]:
    roots = [_resolve(folder)] if folder else [p for p in (known_folder(f) for f in
             ("desktop", "documents", "downloads", "pictures", "videos", "music")) if p]
    needle, hits, deadline = name.lower(), [], time.time() + 6
    for root in dict.fromkeys(roots):
        for dirpath, dirs, files in os.walk(root):
            dirs[:] = _keep_dirs(dirs)
            hits += [os.path.join(dirpath, f) for f in files + dirs if needle in f.lower()]
            if len(hits) >= 200 or time.time() > deadline:
                break
    return hits


def _undo_file(path: Path, before: bytes | None) -> None:
    """Undo puts the file back to `before` (None: it didn't exist), unless it changed again since."""
    buddy.can_undo(ways.file(path, before))


def _bytes(path: Path) -> bytes | None:
    return path.read_bytes() if path.exists() else None


def _write_over(path: Path, before: bytes | None, new: bytes) -> None:
    """Write `new` where `before` was read (None: there was no file), with an undo and a check. Not if it changed meanwhile."""
    if _bytes(path) != before:
        raise ToolError(f"{path.name} was changed by someone else just now, so I left it alone. Try again")
    config.write_file(path, new)
    _undo_file(path, before)
    verify.later(lambda: verify.file_is(path, new, before))


def _joined(path: Path, before: bytes, text: str) -> bytes:
    """`before` with `text` under it, on its own line and with the file's own line ends."""
    try:
        old = before.decode("utf-8")
    except UnicodeDecodeError:  # adding UTF-8 to another encoding would garble the file
        raise ToolError(f"{path.name} isn't UTF-8 text, so I can't safely add to it") from None
    end = "\r\n" if "\r\n" in old else "\n" if "\n" in old else os.linesep
    return before + ((end if old and not old.endswith("\n") else "") + text.replace("\n", end)).encode()


def _doc_path(name: str, real: bool = False) -> Path:
    """Where a Desktop document called `name` lives, always directly on the Desktop: a .md or .txt file.
    real: it can be a Word, PowerPoint or Excel file too, and it's a Word file when the name doesn't say."""
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", name).strip(" .")
    if not clean:
        raise ToolError("the document needs a name")
    ending = Path(clean).suffix.lower()
    if real and ending in office.OLD:
        clean, ending = clean[:-len(ending)] + office.OLD[ending], office.OLD[ending]
    if ending not in (".md", ".txt", *(office.KINDS if real else ())):
        if real and re.fullmatch(r"\.[a-z]{2,5}\d?", ending):  # never a file that only looks like what they asked for
            raise ToolError(f"I can't make a {ending} file. I can make Word (.docx), PowerPoint (.pptx), Excel (.xlsx), PDF (.pdf), "
                            ".md and .txt")
        there = [e for e in (".docx", ".md", ".txt") if real and (known_folder("desktop") / (clean + e)).exists()]
        clean += there[0] if there else ".docx" if real else ".md"
    if re.match(r"(con|prn|aux|nul|com\d|lpt\d)\s*\.", clean, re.I):
        raise ToolError(f"Windows doesn't allow a file called '{clean}'")
    desktop = known_folder("desktop").resolve()
    path = desktop / clean
    if path.resolve().parent != desktop:  # a link that points somewhere else
        raise ToolError(f"'{clean}' isn't a normal file on the Desktop")
    return path


_added: tuple = (None, "", 0, 0.0)  # the last thing added: the file, the text, how the file was left, and when


def _write_office(path: Path, action: str, text: str, picture: Path | None = None) -> str:
    global _added
    same = "".join(text.split()) + str(picture or "")
    if (action == "append" and path == _added[0] and same in _added[1] and path.stat().st_mtime_ns == _added[2]
            and time.monotonic() - _added[3] < 20):  # the AI saying it again, not you
        return f"that is in {path} already, once. It's done: don't add it again"
    try:
        before = path.read_bytes() if path.exists() else None
        new = office.make(path, text, before if action == "append" else None, picture)
        _write_over(path, before, new)
    except PermissionError:  # Word and PowerPoint lock what they show
        raise ToolError(f"{path.name} is open in {office.KINDS[path.suffix.lower()]}, so I changed nothing. Close it there first") from None
    verify.later(lambda: verify.file_is(path, new, before) and office.holds(path, text, before if action == "append" else None))
    if action == "append":
        _added = path, same, path.stat().st_mtime_ns, time.monotonic()
        return f"done, all of it is added to {path}"
    return f"{'created' if action == 'create' else 'replaced everything in'} {path}"


@tool("Make a file on the user's Desktop, or add a row, slide or text to one that's there: a Word document (doc), a "
      "PowerPoint presentation (ppt, slides), an Excel sheet, a PDF or plain text.",
      {"action": _str("create a new one, append to the end, or replace all its text",
                      enum=["create", "append", "replace"]),
       "name": _str("File name with its ending: .docx for a document or report, .pptx for slides, .xlsx for a table, .pdf, .txt for plain text"),
       "text": _str("All of its text; an article: 250+ words. docx, pdf and pptx: '# title', '## heading' (pptx: a new slide, 5 or more, "
                    "each with 3 to 5 '- ' lines that say something, 8 to 15 words). xlsx: a line for each row, '| a | b |', names of the columns first, a total as =SUM(B2:B9); append: then only the new rows"),
       "picture": _str("docx, pptx: a picture to put under the text")},
      ["action", "name", "text"],
      confirm=lambda a: a.get("action") == "replace",  # overwriting loses the old text
      describe=lambda a: {"append": "adding to", "replace": "replacing everything in"}.get(
          a.get("action"), "creating") + f" '{a.get('name', '')}' on your Desktop"
      + (f", with the picture {Path(a['picture']).name}" if a.get("picture") else ""), risk="write",
      state=lambda a: _bytes(_doc_path(a["name"], real=True)) if a.get("action") == "replace" else None)
def desktop_doc(action: str, name: str, text: str, picture: str = "") -> str:
    path = _doc_path(name, real=True)
    if picture and path.suffix.lower() not in (".docx", ".pptx"):
        raise ToolError("a picture can only go into a Word document (.docx) or a presentation (.pptx)")
    if path.suffix.lower() in office.KINDS:
        text = office.as_it_is(text)
        if action == "create" and path.exists():
            raise ToolError(f"{path.name} already exists; use append, or replace to overwrite it")
        if action != "create" and not path.exists():
            same = sorted(p.name for p in path.parent.glob(f"*{path.suffix}") if not p.name.startswith("~$"))[:8]
            raise ToolError(f"there is no {path.name} on the Desktop; " + (f"there is: {', '.join(same)}" if same else "use create"))
        return _write_office(path, action, text, filework.find(picture) if picture else None)
    text = re.sub(r"\r\n?", "\n", text).rstrip("\n") + "\n"
    whole = text.replace("\n", os.linesep).encode()
    if action == "create":
        try:
            with path.open("xb") as f:
                f.write(whole)
        except FileExistsError:
            raise ToolError(f"{path.name} already exists; use append, or replace to overwrite it") from None
        _undo_file(path, None)
        verify.later(lambda: verify.file_is(path, whole, None))
        return f"created {path}"
    if not path.exists():
        raise ToolError(f"there is no {path.name} on the Desktop; use create")
    before = path.read_bytes()
    try:
        _write_over(path, before, whole if action == "replace" else _joined(path, before, text))
    except PermissionError:
        raise ToolError(f"another app is using {path.name}, so I changed nothing. Close it there first") from None
    return f"replaced the text in {path}" if action == "replace" else f"added to {path}"


# ==== clipboard =====================================================================

CLIPBOARD_CHARS = 8000


@tool("Read the text the user copied (to summarize, translate or fix it), or put text on the clipboard.",
      {"action": _str("read or write", enum=["read", "write"]), "text": _str("Text to put there, for write")},
      ["action"],
      confirm=lambda a: "write" if a.get("action") == "write" else "read",
      describe=lambda a: "reading what you copied" if a.get("action") != "write"
      else f"replacing what you copied with '{a.get('text', '')[:60]}{'…' * (len(a.get('text', '')) > 60)}'",
      risk="read")
def clipboard(action: str, text: str = "") -> str:
    if action == "write":
        if not text:
            raise ToolError("nothing to put on the clipboard")
        with _hands:  # another task may be pasting right now
            before = winapi.get_clipboard()
            winapi.set_clipboard(text)

        def back():
            if winapi.get_clipboard().replace("\r\n", "\n") != text.replace("\r\n", "\n"):
                raise ToolError("you copied something else since, so I left it alone")
            winapi.set_clipboard(before)
            clips.skip()

        if before:  # an image or files can't be put back
            buddy.can_undo(back)
        return f"replaced the clipboard with {len(text)} characters"
    copied = winapi.get_clipboard()
    if not copied.strip():
        raise ToolError("there is no text on the clipboard")
    carry.offer("text", copied, "what the user copied", "the clipboard")
    if len(copied) > CLIPBOARD_CHARS:
        return copied[:CLIPBOARD_CHARS] + f"\n(only the first {CLIPBOARD_CHARS} of {len(copied)} characters)"
    return copied


# ==== VS Code =======================================================================

CODE_FILES = {".py", ".pyw", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".vue", ".svelte", ".go", ".rs", ".java",
              ".kt", ".cs", ".c", ".h", ".cpp", ".hpp", ".php", ".rb", ".swift", ".dart", ".lua", ".ps1"}
# shortcut: finds definitions that start with a keyword; Java/C# methods ("void run(") need a real parser
DEFINITION = (r"^[ \t]*(?:(?:export|default|async|public|private|protected|static|final|abstract|pub)\s+)*"
              r"(?:def|class|function\*?|func(?:\s+\([^)\n]*\))?|fn|interface|type|enum|struct|trait|const|let|var)"
              r"\s+(%s)\b")
_project: Path | None = None  # the last project opened, so "now go to parse_args" works
PROJECT_FILE = config.HOME / "project.txt"  # the same, for after a restart


def use_project(folder: Path) -> None:
    global _project
    _project = folder
    config.write_file(PROJECT_FILE, str(folder))


def last_project() -> Path | None:
    """The project you used last, in VS Code or with Claude, if its folder is still there."""
    try:
        folder = _project or Path(PROJECT_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return folder if folder.is_absolute() and folder.is_dir() else None


def _vscode() -> Path | None:
    """Code.exe itself, not code.cmd: a batch file would let an & in a path run a command."""
    on_path = shutil.which("code")
    folders = [Path(on_path).resolve().parent.parent] if on_path else []
    folders += [Path(os.environ[var]) / sub for var, sub in (
        ("LOCALAPPDATA", "Programs/Microsoft VS Code"), ("PROGRAMFILES", "Microsoft VS Code"),
        ("PROGRAMFILES(X86)", "Microsoft VS Code")) if var in os.environ]
    return next((f / "Code.exe" for f in folders if (f / "Code.exe").is_file()), None)


def _find_project(name: str) -> Path | None:
    """A folder given by full path, or by name up to 3 levels into Desktop, Documents or home."""
    path = _resolve(name)
    if path.is_absolute() and path.is_dir():
        return path

    def squash(text: str) -> str:
        return re.sub(r"[\s_-]+", "", text.lower())

    wanted, deadline = squash(re.sub(r" (project|folder|repo)$", "", _normal(name))), time.time() + 4
    for root in (known_folder("desktop"), known_folder("documents"), Path.home()):
        for dirpath, dirs, _ in os.walk(root):
            dirs[:] = _keep_dirs(dirs)
            hit = next((d for d in dirs if squash(d) == wanted), None)
            if hit:
                return Path(dirpath, hit)
            if len(Path(dirpath).relative_to(root).parts) >= 2:
                dirs[:] = []
            if time.time() > deadline:
                return None
    return None


def _find_in_project(root: Path, target: str) -> tuple[Path, int] | None:
    """(file, line) of a file called `target`, or of where a function/class `target` is defined."""
    symbol = re.sub(r"^(the )?(function|class|method|def) |( function| class| method)$|\(.*\)$", "", target.strip())
    symbol = symbol.split(".")[-1]
    # spoken names: "run tool" also finds run_tool and runTool
    find = re.compile(DEFINITION % "_?".join(map(re.escape, symbol.split())), re.M | re.I) if symbol else None
    loose, deadline = None, time.time() + 6
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = _keep_dirs(dirs)
        for name in files:
            path = Path(dirpath, name)
            if name.lower() == target.lower():
                return path, 0
            if not find or path.suffix.lower() not in CODE_FILES:
                continue
            try:
                text = path.read_text("utf-8", "ignore") if path.stat().st_size < 1_000_000 else ""
            except OSError:
                continue
            for m in find.finditer(text):
                hit = path, text.count("\n", 0, m.start(1)) + 1
                if m.group(1) == symbol:
                    return hit
                loose = loose or hit
        if time.time() > deadline:
            break
    return loose


@tool("Open VS Code at a project folder, file, file:line, or a function/class by name.",
      {"target": _str("e.g. 'toby ai', 'core.py:40', 'run_tool'"),
       "project": _str("Project folder to look in; default: the last one opened")}, ["target"],
      describe=lambda a: f"opening {a.get('target', '')} in VS Code", risk="read")
def vscode_open(target: str, project: str = "") -> str:
    code = _vscode()
    if not code:
        raise ToolError("VS Code doesn't seem to be installed")
    root = _find_project(project) if project else _project
    if project and not root:
        raise ToolError(f"couldn't find a project folder called '{project}'")
    m = re.fullmatch(r"(.+?):(\d+)(?::\d+)?", target.strip().strip('"'))
    name, line = (m.group(1), int(m.group(2))) if m else (target.strip().strip('"'), 0)
    path = _resolve(name)
    if not (path.is_absolute() and path.exists()):
        path = root / name if root and (root / name).exists() else None
    if not path and root:
        found = _find_in_project(root, name)
        if found:
            path, line = found[0], line or found[1]
    if not path and not project:
        path = _find_project(name)
    if not path:
        raise ToolError(f"couldn't find '{name}' in {root}" if root else
                        f"couldn't find '{name}'; which project folder is it in?")
    if path.is_dir():
        use_project(path)
        subprocess.Popen([str(code), str(path)])
        return f"asked VS Code to open {path}"
    if root and path.is_relative_to(root):
        use_project(root)
        where = [str(root)]  # its project's window, not whichever was used last
    else:
        where = []
    subprocess.Popen([str(code), *where, "-g", f"{path}:{line}" if line else str(path)])
    return f"asked VS Code to open {path}" + (f" at line {line}" if line else "")


# ==== system ========================================================================

def _dur(seconds: float) -> str:
    h, m = divmod(int(seconds) // 60, 60)
    return f"{h}h {m}m" if h else f"{m}m"


def system_summary() -> str:
    parts = []
    battery = psutil.sensors_battery()
    if battery:
        state = "charging" if battery.power_plugged else "on battery"
        left = battery.secsleft
        if not battery.power_plugged and isinstance(left, int) and left > 0:
            state += f", ~{_dur(left)} left"
        parts.append(f"battery {battery.percent:.0f}% ({state})")
    parts.append(f"CPU {psutil.cpu_percent(interval=0.1):.0f}%")
    mem = psutil.virtual_memory()
    parts.append(f"memory {mem.percent:.0f}% of {mem.total / 2**30:.0f} GB")
    drive = os.environ.get("SystemDrive", "C:") + "\\"
    disk = psutil.disk_usage(drive)
    parts.append(f"disk {drive} {disk.free / 2**30:.0f} GB free")
    parts.append(f"up {_dur(time.time() - psutil.boot_time())}")
    return " · ".join(parts)


@tool("Battery, CPU, memory, disk, uptime, and the apps using the most memory.",
      describe=lambda a: "reading system status", risk="read")
def system_status() -> str:
    procs = sorted((p for p in psutil.process_iter(["name", "memory_info"]) if p.info["memory_info"]),
                   key=lambda p: p.info["memory_info"].rss, reverse=True)
    totals: dict[str, int] = {}
    for p in procs:
        totals[p.info["name"]] = totals.get(p.info["name"], 0) + p.info["memory_info"].rss
    top = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:4]
    return system_summary() + "\ntop memory: " + ", ".join(f"{n} {b / 2**20:.0f} MB" for n, b in top)


_VK = {"volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD, "play_pause": 0xB3,
       "next": 0xB0, "previous": 0xB1, "stop": 0xB2}


def _press(vk: int, times: int = 1) -> None:
    for _ in range(times):
        ctypes.windll.user32.keybd_event(vk, 0, 0, 0)
        ctypes.windll.user32.keybd_event(vk, 0, 2, 0)  # 2 = key up
        time.sleep(0.008)


@tool("Press a volume or media key (can't pick what plays), or say what's playing in Spotify.",
      {"action": _str("What to do", enum=["play", "pause", "set_volume", "whats_playing", *_VK]),
       "level": {"type": "integer", "description": "0-100, for set_volume"}}, ["action"],
      describe=lambda a: (f"setting volume to {a.get('level')}%" if a.get("action") == "set_volume"
                          else "looking what's playing" if a.get("action") == "whats_playing"
                          else str(a.get("action", "media")).replace("_", " ")), risk="read")
def media_keys(action: str, level: int = 50) -> str:
    if action == "set_volume":
        level = max(0, min(100, int(level)))
        _press(_VK["volume_down"], 50)  # each key press moves the volume 2%
        _press(_VK["volume_up"], round(level / 2))
        return f"pressed the volume keys, to about {level}%; I can't read the volume back"
    if action == "whats_playing":
        return apps.spotify.whats_playing()
    if action == "play":  # the key would pause a song that's playing
        playing = apps.spotify.now()
        if playing:
            return f"{playing.name} by {playing.artist} is playing already in Spotify."
        action = "play_pause"
    if action == "pause":  # the same key starts a song when none plays
        silent = apps.spotify.window() and not apps.spotify.now()
        said = media_keys("play_pause")
        if silent and apps.spotify.now():
            _press(_VK["play_pause"])
            return "No music was playing in Spotify, so there was nothing to stop."
        return said
    if action not in _VK:
        raise ToolError(f"unknown action {action}")
    if action in ("next", "previous", "play_pause"):
        seen = apps.spotify.after_key(action, lambda: _press(_VK[action]))
        if seen:
            return seen
    else:
        _press(_VK[action], 5 if action.startswith("volume") else 1)
    pressed = f"pressed {'play/pause' if action == 'play_pause' else action.replace('_', ' ')}"
    return pressed + ("" if action.startswith("volume") or action == "mute" else
                      "; I can't see what's playing, or whether anything is. This key can't pick a song")


@tool("Lock, sleep, restart, shut down or sign out of the PC.",
      {"action": _str("Power action", enum=["lock", "sleep", "restart", "shutdown", "sign_out"])}, ["action"],
      confirm=lambda a: a.get("action") != "lock",  # locking is harmless, the rest always asks
      describe=lambda a: {"lock": "locking the PC", "sign_out": "signing out"}.get(a.get("action"), f"{a.get('action')}"), risk="read")
def power(action: str) -> str:
    if action == "lock":
        ctypes.windll.user32.LockWorkStation()
        return "locked"
    commands = {
        "shutdown": ["shutdown", "/s", "/t", "15"],
        "restart": ["shutdown", "/r", "/t", "15"],
        "sign_out": ["shutdown", "/l"],
        "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
    }
    if action not in commands:
        raise ToolError(f"unknown action {action}")
    subprocess.Popen(commands[action], creationflags=NO_WINDOW)
    return f"asked Windows to {action.replace('_', ' ')}" + (" in 15 seconds; `shutdown /a` cancels it" if action in ("shutdown", "restart") else "")


# Commands that only look, and can't show anything private: programs by name, services, the date, drives. The whole
# command has to fit this; one word more, like a window title, a path, { code } or a second command, and Toby asks.
_NAMED = r"(?:Name|ProcessName|Id|CPU|WS|WorkingSet(?:64)?|PM|Handles|StartTime|Responding|Status|DisplayName|StartType|DriveLetter|Size|SizeRemaining)"
_VALUE = r"""(?:\d+|"[\w .:/-]*"|'[\w .:/-]*'|[a-z][\w.]*)"""
_COMPARE = rf"-(?:eq|ne|gt|ge|lt|le|like|match) +{_VALUE}"
_PART = (rf"(?:(?:sort-object|sort|select-object|select|format-table|ft|format-list|fl|measure-object)"
         rf"(?: +(?:-(?:Property|First|Last|Descending|Unique|AutoSize|ExpandProperty|Sum)|\d+|{_NAMED}(?: *, *{_NAMED})*))*"
         rf"|(?:where-object|where) +(?:\{{ *\$_\.{_NAMED} +{_COMPARE} *\}}|{_NAMED} +{_COMPARE}))")
ONLY_LOOKS = re.compile(rf"(?:tasklist|(?:get-process|get-service)(?: +(?:-Name +)?{_VALUE})?|get-volume|get-date(?: +-Format +{_VALUE})?)"
                        rf"(?: *\| *{_PART})*", re.I | re.A)


COMMAND_SECONDS = 60


def only_looks(command: str) -> bool:
    return bool(ONLY_LOOKS.fullmatch(command.strip(" ")))


@tool("Run a PowerShell command and return its output. Only when nothing else fits; the user must approve.",
      {"command": _str("PowerShell command")}, ["command"], confirm=lambda a: not only_looks(a.get("command", "")),
      describe=lambda a: f"running: {a.get('command', '')}", risk="read")
def run_command(command: str) -> str:
    shell = subprocess.Popen(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command",
         "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + command],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
    try:
        out, errors = shell.communicate(timeout=COMMAND_SECONDS)
    except subprocess.TimeoutExpired:  # with what it started: killing only PowerShell leaves that running
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(shell.pid)], capture_output=True, creationflags=NO_WINDOW)
        raise ToolError(f"timed out after {COMMAND_SECONDS}s, so I stopped it") from None
    text = (out + errors).decode("utf-8", "replace").strip()
    return f"exit code {shell.returncode}\n{text[-2500:] or '(no output)'}"


# ==== timers & notes ================================================================

def active_timers() -> list[reminders.Timer]:
    """Timers still counting down (each has .label, .ends and .total)."""
    return reminders.timers()


def which_timers(which: str = "", later: bool = False, rang: bool = False) -> list:
    """Those you mean, next one first: by what they're for ("tea") or how long ("10 minute"); without a word, all.
    later: also the reminders for another day. rang: only what just went off."""
    kept = reminders.rang() if rang else [(0, i) for i in reminders.saved()] if later else []
    have = [*([] if rang else active_timers()),
            *(SimpleNamespace(label=i["text"], ends=i["at"], total=i.get("total", 0), item=i, rang=at) for at, i in kept)]
    words = [w.rstrip("s") for w in re.findall(r"\w+", which.lower()) if not re.fullmatch(r"all|the|my|timers?|reminders?|alarms?", w)]
    return sorted((t for t in have if all(re.search(rf"\b{w}", f"{t.label} {_nice_minutes(t.total / 60)}".lower()) for w in words)),
                  key=lambda t: t.ends)


def _nice_minutes(minutes) -> str:
    try:
        m = float(minutes)
    except (TypeError, ValueError):
        return str(minutes)
    if m < 1:
        return f"{round(m * 60)}-second"
    if m >= 60 and m % 60 == 0:
        return f"{int(m // 60)}-hour"
    return f"{m:g}-minute"


def _timer_name(t) -> str:
    return f"the {t.label} {'timer' if t.total else 'reminder'}" if t.label != "timer" else f"the {_nice_minutes(t.total / 60)} timer"


def _left(t) -> str:
    """"4 minutes", or the day for a reminder."""
    if not t.total:
        return f"{dt.datetime.fromtimestamp(t.ends):%A %d %B}, {reminders.clock(t.ends)}"
    seconds = max(0, round(t.ends - time.time()))
    hours, minutes = divmod(round(seconds / 60), 60)
    parts = [(hours, "hour"), (minutes, "minute")] if seconds >= 90 else [(seconds, "second")]
    return " ".join(f"{n} {unit}{'s' * (n != 1)}" for n, unit in parts if n) or "0 seconds"


def _timer_desc(a: dict) -> str:
    which = f"{a.get('label') or ''} timer".removeprefix("timer ").strip()
    return {"cancel": f"cancelling the {which}", "add": f"changing the {which}", "change": f"changing the {which}",
            "snooze": f"snoozing the {which}",
            "list": "looking at your timers"}.get(a.get("action"), f"setting a {_nice_minutes(a.get('minutes', 0))} timer")


@tool("Set a timer or reminder; Toby announces it when time is up. Or add minutes to one, change its length, cancel, "
      "snooze or list them.",
      {"minutes": {"type": "number", "description": "Minutes from now; for add: how many more, or fewer (-5)"},
       "label": _str("What it's for; else which one: 'tea', 'rent reminder' or 'all'"),
       "action": _str("Default: set", enum=["set", "add", "change", "cancel", "list", "snooze"])},
      describe=_timer_desc, risk="read")
def set_timer(minutes: float = 0, label: str = "", action: str = "set", at: float = 0) -> str:
    """at: the moment itself, for a time of day (hinglish.py); then it's a reminder, never a countdown."""
    minutes = float(minutes)
    if action != "set":
        return _change_timers(action, minutes, label)
    label = label or "timer"
    if not 0 < minutes <= 366 * 24 * 60:
        raise ToolError("a timer needs minutes: more than 0, and at most a year")
    if at or minutes > 24 * 60:  # another day: no countdown on the screen
        at = dt.datetime.fromtimestamp(at) if at else dt.datetime.now() + dt.timedelta(minutes=minutes)
        buddy.can_undo(reminders.put({"at": at.timestamp(), "text": label}))
        return f"reminder '{label}' set for {at:%A %d %B}, {reminders.clock(at.timestamp())}; it's saved, so a restart is fine"
    buddy.can_undo(reminders.timer(label, minutes * 60))
    return f"timer '{label}' set, ends at {reminders.clock(time.time() + minutes * 60)}; it's saved, so a restart is fine"


def _change_timers(action: str, minutes: float, which: str) -> str:
    """Cancel, list, or make one longer or shorter. What it says is for you as it is."""
    every = "all" in which.split()
    snooze = action == "snooze"
    found = which_timers(which, later=action == "list" or "reminder" in which, rang=snooze)  # "all timers" spares the reminders
    if not found:
        if snooze:
            raise ToolError("nothing like that went off in the last hour")
        have = ", ".join(map(_timer_name, which_timers(later=True)))
        raise ToolError(f"there is no such timer, only {have}" if have else "no timer is running")
    if action == "list":
        return " ".join(f"{_timer_name(t).capitalize()}: {_left(t)}{' left' if t.total else ''}." for t in found)
    if snooze:  # the last one, and any that went off together with it
        found = [t for t in found if t.rang > max(f.rang for f in found) - 60]
    if len({(_timer_name(t), _left(t)) for t in found}) == 1 and not every:
        found = found[:1]  # twins: nobody can tell them apart, so either one is right
    if len(found) > 1 and not every:
        raise ToolError(f"which one: {', or '.join(_timer_name(t) + f' ({_left(t)})' * (not snooze) for t in found)}")
    if snooze:
        return _snooze(minutes or 10, found)
    if action == "cancel":
        for t in found:
            reminders.drop(t.item["id"])
        buddy.can_undo(lambda: [reminders.put(t.item) for t in found])
        return f"Cancelled {', '.join(map(_timer_name, found))}."
    new = []
    for t in found:
        start = t.ends - t.total if t.total else time.time()  # a reminder: "make it 2 days" is from now
        ends = minutes * 60 + (t.ends if action == "add" else start)
        if not minutes or not 0 < ends - time.time() <= (24 if t.total else 366 * 24) * 3600:
            raise ToolError(f"{_timer_name(t)} has {_left(t)} left, so I can't make it that. A timer can be up to 24 hours" if t.total
                            else f"{_timer_name(t)} is for {_left(t)}, so I can't make it that")
        new.append({**t.item, "at": ends, **({"total": ends - start} if t.total else {})})
    _undo_all([reminders.change(i) for i in new])
    names = [SimpleNamespace(label=i["text"], ends=i["at"], total=i.get("total", 0)) for i in new]
    return " ".join(f"{_timer_name(t).capitalize()} now " + (f"ends at {reminders.clock(t.ends)}, in {_left(t)}." if t.total
                                                             else f"comes on {_left(t)}.") for t in names)


def _undo_all(backs: list) -> None:
    """One undo for all of them. One that went off meanwhile doesn't keep the others from going back."""
    def back() -> None:
        failed = []
        for one in backs:
            try:
                one()
            except ToolError as exc:
                failed.append(exc)
        if len(failed) == len(backs):
            raise failed[0]
    buddy.can_undo(back)


def _snooze(minutes: float, found: list) -> str:
    """Say it once more, in so many minutes."""
    if not 0 < minutes <= 24 * 60:
        raise ToolError("I can snooze for up to 24 hours")
    at = time.time() + minutes * 60
    _undo_all([reminders.put({**t.item, "at": at, **({"total": minutes * 60} if t.total else {})}) for t in found])
    return f"Okay, I'll say it again at {reminders.clock(at)}: {', '.join(t.label for t in found)}."


@tool("Remember a lasting fact about the user (preferences, paths, names), forget one, or list them. "
      "Use only when the user asks you to remember, forget or list.",
      {"action": _str("What to do", enum=["remember", "forget", "list"]),
       "fact": _str("The fact, e.g. 'project folder is D:\\work'; for forget, a word it contains")}, ["action"],
      confirm=lambda a: "read" if a.get("action") == "list" else "write",  # never quietly: the user sees the words
      describe=lambda a: {"remember": f"remembering: {a.get('fact', '')}", "forget": f"forgetting: {a.get('fact', '')}"}.get(a.get("action"),
                                                                                         "checking my memory"), risk="read")
def memory(action: str, fact: str = "") -> str:
    from . import chat
    from . import memory as mem

    if action == "remember":
        if not fact.strip():
            raise ToolError("nothing to remember")
        if not mem.remember(fact):
            return "already known"
        buddy.can_undo(partial(mem.forget, fact, exact=True))
        return "saved"
    if action == "forget":
        have = mem.facts()
        gone = mem.forget(fact)
        if gone:
            buddy.can_undo(partial(mem.put_back, [f for f in have if f["fact"] in gone]))
        all_gone = gone + chat.forget(fact)
        return f"forgot: {'; '.join(all_gone)}" if all_gone else "nothing matched"
    return mem.for_prompt() or "nothing remembered yet"


@tool("Search by meaning inside the user's documents (Documents, Desktop: txt, md, pdf, docx) or inside "
      "Toby's own code and docs. Use for 'find my notes about X', 'that pdf about Y', or 'how does Toby do Z'.",
      {"query": _str("What to look for, in plain words"),
       "where": _str("documents or project (Toby itself)", enum=["documents", "project"])}, ["query"],
      describe=lambda a: "searching your documents" if a.get("where", "documents") == "documents"
      else "reading my own code", risk="read")
def search_knowledge(query: str, where: str = "documents") -> str:
    from . import knowledge, semantic

    if not semantic.available():
        raise ToolError("search by meaning isn't set up (pip install fastembed)")
    try:
        hits = knowledge.search(query, where)
    except semantic.SemanticUnavailable as exc:
        raise ToolError(str(exc)) from None
    if not hits:
        return "nothing relevant found" + (" (run `toby index` if the documents were never indexed)"
                                           if not len(semantic.index(where)) else "")
    return "\n\n".join(f"{it['path']} (match {score:.2f}):\n{it['text'][:500]}" for score, it in hits)


FROM_OTHERS = "(with text from others)"  # on a note or draft made after reading a mail, a page … (trust.py)


def _write_note(note: str) -> None:
    before = config.NOTES_FILE.read_bytes() if config.NOTES_FILE.exists() else None
    _write_over(config.NOTES_FILE, before, _joined(config.NOTES_FILE, before or b"", f"- {dt.datetime.now():%Y-%m-%d %H:%M} {note}\n"))


def _notes() -> list[str]:
    """Every note, oldest first. Its further lines are indented, so they stay with it."""
    found: list[str] = []
    for line in config.NOTES_FILE.read_text("utf-8").splitlines() if config.NOTES_FILE.exists() else ():
        if found and (not line.strip() or line[0] in " \t"):
            found[-1] += f"\n{line}"
        else:
            found.append(line)
    return found


YOUR_DRAFT = "Your draft"  # how the answer starts when there is one
_DRAFT = re.compile(rf"- (\d{{4}}-\d\d-\d\d \d\d:\d\d) Draft(?: for (.+?))?( {re.escape(FROM_OTHERS)})?:")


def drafts(to: str = "", about: str = "") -> list[str]:
    """The drafts for this person with these words in them, newest first, ready to show."""
    def has(words: str, where: str) -> bool:
        return all(re.search(rf"(?<!\w){re.escape(w)}", where, re.I) for w in re.findall(r"\w+", words)
                   if w.lower() not in ("the", "my", "our", "a"))

    found = []
    for note in reversed(_notes()):
        head, _, body = note.partition("\n")
        m, text = _DRAFT.fullmatch(head.rstrip()), "\n".join(line.removeprefix("  ") for line in body.splitlines()).strip()
        if m and text and has(to, m[2] or "") and has(about, f"{m[2]} {text}"):
            found.append(f"{YOUR_DRAFT}{' for ' + m[2] if m[2] else ''}, from {m[1]}{m[3] or ''}:\n{text}")
    return found


def _find_draft(to: str, about: str) -> str:
    found = drafts(to, about)
    if found:
        more = len(found) - 1
        return found[0] + (f"\n\nThis is the newest. {more} more draft{'s fit' if more > 1 else ' fits'}." if more else "")
    which = f"{' for ' + to if to else ''}{' about ' + about if about else ''}"
    return f"There's no draft{which} in your notes."


@tool("Save a note, read back recent notes, or save a message you wrote for the user to send later "
      "('draft me a message to the team'; not a mail, not a reply in the chat they have open). Never sends anything.",
      {"action": _str("add or read a note; draft: save a message; find: such a draft", enum=["add", "read", "draft", "find"]),
       "text": _str("The note, the whole message you wrote, or for find: words in it"),
       "to": _str("draft, find: who it's for, as the user said it")}, ["action"],
      describe=lambda a: {"add": "saving a note", "read": "reading notes"}.get(a.get("action"))
      or f"{'looking for your' if a.get('action') == 'find' else 'saving a'} draft{' for ' + a['to'] if a.get('to') else ''}",
      risk="read")
def notes(action: str, text: str = "", to: str = "", others: bool = False) -> str:
    """others: the AI had read text from others when it wrote this (core.py says so, never the AI)."""
    config.ensure_home()
    if action == "read":
        kept: list[str] = []
        for note in reversed(_notes()[-10:]):  # the newest ones that the AI gets to see whole
            if kept and len("\n".join([note, *kept])) > 1400:
                break
            kept.insert(0, note.rstrip())
        return "\n".join(kept) or "no notes yet"
    if action == "find":
        return _find_draft(to, text)
    if not text.strip():
        raise ToolError(f"{'note' if action == 'add' else 'draft'} is empty")
    if action == "add":
        _write_note((f"{FROM_OTHERS} " if others else "") + "\n  ".join(text.strip().splitlines()))
        return "saved"
    who = " ".join(to.split()).strip(" :.")[:60]
    body = "\n".join(f"  {line}".rstrip() for line in text.strip().splitlines())
    _write_note(f"Draft{' for ' + who if who else ''}{' ' + FROM_OTHERS if others else ''}:\n{body}")
    return "saved in the notes. The user sees the text on the screen, so don't repeat it. Nothing was sent"


# ==== setups (setups.py) =============================================================

@tool("Save the open windows as a named setup ('study mode'), or bring it back.",
      {"action": {"type": "string", "enum": ["save", "restore", "list", "rename", "delete", "continue"],
                  "description": "continue: what they had open last time"},
       "name": {"type": "string"}, "new_name": {"type": "string"}}, ["action"],
      confirm=lambda a: "write" if a.get("action") == "delete" else "read",
      describe=lambda a: "looking up your setups" if a.get("action") == "list" else
      "opening what you had open last time" if a.get("action") == "continue" else
      {"save": "saving your windows as", "restore": "bringing back", "rename": "renaming the setup"}.get(
          a.get("action"), "deleting the setup") + f" {a.get('name', '')}", risk="read")
def window_setup(action: str, name: str = "", new_name: str = "") -> str:
    from . import setups

    return setups.run(action, name, new_name)


from . import coding, connectors  # noqa: E402, F401  (last: they use the names above)

TOOLS.update(connectors.tools())

from . import (  # noqa: E402, F401  (each adds its own tool)
    apps,
    automations,
    carry,
    clips,
    filework,
    focus,
    get_ready,
    living,
    looking,
    pc_settings,
    plans,
    tidy,
    watching,
    web,
)
