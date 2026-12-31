"""Toby's main screen: a control room in cyan light on black glass.

    header     TOBY, how many tasks are running, your colors, the clock
    centre     a greeting and a one-line summary; the core: a segmented ring that
               turns faster while Toby works, showing the task load (running / slots)
    left       usage limits (AI tokens, voice minutes, memory), timers and music,
               PC pulse (CPU heartbeat, memory, disk, battery, alerts)
    right      tokens today, the task roster (working, queued, needs you, done;
               × cancels), and a timestamped activity log of everything Toby does
    bottom     ask Toby: the latest lines and the input; when Toby needs permission
               it becomes "waiting on you" with Approve and Deny

Colors are personal: four palettes or any color you pick, in /settings.
The screen runs nothing itself: it reads the bar's state every frame and hands what
you type to the bar, so brain, tools, voice and Allow/Deny are shared.
Open: hotkey tap, /hud, or `toby hud`. Esc hides it. Ctrl+M shrinks it to a corner. Ctrl+K searches
every page, setting and skill (finder.py).
"""

from __future__ import annotations

import contextlib
import ctypes
import datetime as dt
import math
import os
import random
import re
import socket
import subprocess
import threading
import time
import tkinter as tk
from collections import deque
from ctypes import wintypes
from dataclasses import dataclass, field
from tkinter import font as tkfont

import psutil

from . import (
    automations,
    away,
    buddy,
    bug,
    config,
    details,
    driving,
    fixes,
    focus,
    minutes,
    private,
    shield,
    showme,
    steps,
    tasks,
    theme,
    tools,
    voice,
    web,
    winapi,
    work,
)
from .canvas import LiveCanvas
from .theme import (
    AMBER,
    BADGE_LINE,
    BG,
    BODY,
    DIM,
    GRID,
    HEAD,
    LIGHT,
    LINE,
    MINI_W,
    MINT,
    MONO,
    PANEL,
    RED,
    STATUS_COLOR,
    SURFACE,
    TEXT,
    VIOLET,
    blend,
    load_fonts,
    spaced,
    use_palette,
)

ROSTER_WORD = {"running": "WORKING", "queued": "QUEUED", "waiting": "NEEDS YOU", "paused": "PAUSED", "done": "DONE", "failed": "FAILED",
               "cancelled": "CANCELLED"}


def task_word(task) -> str:
    """Its state in a word. A pause or stop counts from the next step on, so until then it says so."""
    if task.active and task.cancelled.is_set():
        return "STOPPING"
    return "PAUSING" if task.status == "running" and not task.resume.is_set() else ROSTER_WORD[task.status]
TAG_COLOR = {"YOU": DIM, "FAILED": RED, "ALERT": AMBER, "MEMORY": VIOLET, "DONE": MINT}
FPS_MS, CALM_MS = 33, 50  # between two frames: while something opens or you point at it, and the rest of the time
EVENT_SECONDS = 45  # how long a result counts as fresh
CARD_MIN = 120  # a task card beside the core: narrower than this isn't readable
TASK_SECONDS = 25  # a finished task's card (and its line in mini mode) stays this long
PLATE = 132  # mini mode: least height of the part with the beetle
MINI_ROWS = 4  # mini mode: tasks in the list
LEAF = 7  # mini mode: how far a card behind the plate sticks out
STAY = 0.4  # seconds the details stay after the mouse has left
HAPPY_SECONDS = 6  # the mini buddy's beetle, after a job is done
OPENERS = ("open_app", "open_web", "web_page", "open_path", "vscode_open", "compose", "type_into", "rewrite_selection", "reply_here",
           "message_contact", "send_file", "put_file", "tell_claude", "open_claude", "coding_agents")  # results that put something on screen

# how fast the core turns in each of Toby's moods, and what it says
MOODS = {"idle": 0.4, "thinking": 3.0, "working": 2.2, "talking": 1.4, "listening": 0.8, "happy": 1.2,
         "error": 0.4, "sleeping": 0.1}
PAGE_TITLES = [("overview", "OVERVIEW"), ("skills", "SKILLS"), ("approvals", "APPROVALS"), ("tasks", "TASKS"),
               ("schedule", "SCHEDULE"), ("usage", "USAGE"), ("connections", "CONNECTIONS"), ("log", "LOG"),
               ("memory", "MEMORY"), ("config", "CONFIG")]
PAGE_KEYS = [p for p, _ in PAGE_TITLES]
MOOD_WORD = {"idle": "READY", "happy": "DONE", "thinking": "THINKING", "working": "WORKING", "talking": "SPEAKING",
             "listening": "LISTENING", "error": "PROBLEM", "sleeping": "SLEEPING"}


# ------------------------------------------------------------------ readings ---------

def sample(prev: dict | None = None) -> dict:
    """One reading of the PC. Network speed needs the previous reading."""
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage(os.path.expanduser("~"))
    bat = psutil.sensors_battery()
    net = psutil.net_io_counters()
    now = time.time()
    span = max(0.001, now - prev["t"]) if prev else 1
    return {
        "t": now, "rx": net.bytes_recv, "tx": net.bytes_sent,
        "cpu": psutil.cpu_percent(None), "mem": vm.percent, "mem_used": vm.used, "mem_total": vm.total,
        "disk": disk.percent, "disk_free": disk.free,
        "bat": bat.percent if bat else None, "plugged": bat.power_plugged if bat else True,
        "down": (net.bytes_recv - prev["rx"]) / span if prev else 0.0,
        "up": (net.bytes_sent - prev["tx"]) / span if prev else 0.0,
        "uptime": now - psutil.boot_time(),
    }


def speed(bps: float) -> tuple[str, str]:
    for unit, size in (("MB/s", 1e6), ("KB/s", 1e3)):
        if bps >= size:
            return f"{bps / size:.1f}", unit
    return f"{bps:.0f}", "B/s"


def duration(seconds: float) -> str:
    m = int(seconds // 60)
    return f"{m // 1440}d {m // 60 % 24}h" if m >= 1440 else f"{m // 60}h {m % 60:02d}m"


def countdown(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def ease(k: float) -> float:
    return 1 - (1 - min(1.0, max(0.0, k))) ** 3


def alerts(d: dict, online: bool, hog: tuple[str, float] | None) -> list[tuple[str, str, str]]:
    """(key, title, detail) for each thing worth interrupting you about right now."""
    out = []
    if d["bat"] is not None and not d["plugged"] and d["bat"] <= fixes.LOW_BATTERY:
        out.append(("battery", f"Battery at {d['bat']:.0f}%", "Plug in soon."))
    if d["mem"] >= fixes.FULL_MEMORY:
        detail = f"{hog[0]} is using {hog[1]:.1f} GB." if hog else "Close something you're not using."
        out.append(("memory", f"Memory is {d['mem']:.0f}% full", detail))
    if d["disk_free"] < fixes.LITTLE_SPACE:
        out.append(("disk", f"Only {d['disk_free'] / 1e9:.1f} GB of disk left", "Empty Downloads or the Recycle Bin."))
    if not online:
        out.append(("offline", "You're offline", "Simple commands still work. The AI needs internet."))
    return out


def memory_hog() -> tuple[str, float] | None:
    """The app using the most memory, as (name, GB)."""
    best = None
    for p in psutil.process_iter(["name", "memory_info"]):
        info = p.info.get("memory_info")
        if info and (best is None or info.rss > best[1]):
            best = (p.info.get("name") or "?", info.rss)
    return (best[0].removesuffix(".exe").capitalize(), best[1] / 2**30) if best else None


HOG = {"app": None, "looking": False}


def look_for_hog() -> None:
    """Find it in the background: asking every process takes a second or more. Like watch_internet, it holds no window."""
    if HOG["looking"]:
        return
    HOG["looking"] = True

    def look():
        try:
            HOG["app"] = memory_hog()
        finally:
            HOG["looking"] = False

    threading.Thread(target=look, daemon=True, name="toby-memory").start()


user32 = ctypes.windll.user32
ONLINE = {"ok": True, "watching": False}


def watch_internet() -> None:
    """One background check for the whole process (every 20 s). It must not hold a
    window: if a thread drops the last reference to a Tk window, Tk aborts."""
    if ONLINE["watching"]:
        return
    ONLINE["watching"] = True

    def loop():
        while True:
            try:
                with private.out("a look whether there's internet"):
                    socket.create_connection(("1.1.1.1", 53), timeout=2).close()
                ONLINE["ok"] = True
            except private.Private:
                pass
            except OSError:
                ONLINE["ok"] = False
            time.sleep(20)

    threading.Thread(target=loop, daemon=True, name="toby-online").start()


def now_playing() -> str:
    """What's playing, read from window titles: Spotify shows "Artist - Song" while it
    plays, and a browser shows "<video> - YouTube" on the active tab.
    shortcut: window titles only see Spotify and the active browser tab; use Windows'
    media session API (winrt) if other players matter."""
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(300)
            user32.GetWindowTextW(hwnd, buf, 300)
            title = buf.value
            if " - YouTube" in title:
                found.append(title.split(" - YouTube")[0])
            elif " - " in title:
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                try:
                    if psutil.Process(pid.value).name().lower() == "spotify.exe":
                        found.append(title)
                except psutil.Error:
                    pass
        return True

    user32.EnumWindows(each, 0)
    return found[0] if found else ""


def card_for_result(name: str, args: dict, result: str) -> tuple[str, str, list[str], list[str]] | None:
    """Turn a finished tool call into (kind, title, lines, clickable paths), or None."""
    first = result.strip().splitlines()[0] if result.strip() else ""
    if result.startswith("error:"):
        return "failed", "That didn't work", [result[6:].strip()[:80]], []
    if name in ("open_app", "close_app"):
        verb = "Opened" if name == "open_app" else "Closed"
        return "done", f"{verb} {str(args.get('name', 'the app')).title()}", [], []
    if name == "open_web":
        return "done", f"Opened {args.get('query') or args.get('url') or 'the web'}", [], []
    if name == "open_path":
        return "done", f"Opened {args.get('path', 'the folder')}", [], []
    if name == "vscode_open":
        return "done", f"Opened {args.get('target', 'a file')} in VS Code", [], []
    if name == "claude_prompt":
        said, _, prompt = result.partition("\n\n")
        return "info", "Prompt for Claude" if prompt else "About your idea", [(prompt or said)[:80]], []
    if name == "find_files":
        paths = [ln for ln in result.splitlines() if re.match(r"^[A-Za-z]:\\", ln)]
        if not paths:
            return "info", "No files found", [first[:80]], []
        title = f"Found {len(paths)} file{'s' * (len(paths) != 1)}"
        return "info", title, [os.path.basename(p) for p in paths[:4]], paths[:4]
    if name == "web_answer":
        pages = web.links(result)
        return "info", "From the web", [title for title, _ in pages] or [first[:80]], [url for _, url in pages]
    if name == "notes" and args.get("action") == "draft":
        return "done", f"Draft saved{' for ' + args['to'] if args.get('to') else ''}", [str(args.get("text", ""))[:80]], \
            [str(config.NOTES_FILE)]
    if name == "notes" and result.startswith(tools.YOUR_DRAFT):
        head, _, text = result.partition(":\n")
        return "info", head, [text.splitlines()[0][:80]], [str(config.NOTES_FILE)]
    if name == "notes":
        return ("done", "Note saved", [str(args.get("text", ""))[:80]], []) if args.get("action") == "add" else None
    if name == "memory" and args.get("action") == "remember":
        return "recall", "I'll remember that", [str(args.get("fact", ""))[:80]], []
    if name == "system_status":
        return "info", "Your PC", [first[:80]], []
    if name == "clips" or name == "clipboard" and args.get("action") != "write":
        return None  # what you copied may be private: don't put it on screen
    if name in ("set_timer", "media_keys", "power"):
        return None  # timers get their own live card; media and power speak for themselves
    return "done", name.replace("_", " ").capitalize(), [first[:80]] if first else [], []


def recall_card(kind: str, text: str, path: str) -> tuple[str, list[str], list[str]]:
    """(title, lines, links) for something Toby recalled."""
    if kind == "document":
        snippet = " ".join(text.split("\n", 1)[-1].split())[:90]
        return os.path.basename(path), [snippet], [path]
    if kind == "chat":
        said = text.split("\n")[0].removeprefix("You said: ")
        answer = text.split("Toby answered: ")[-1]
        return "We talked about this", [f"You: {said}"[:90], f"Me: {answer}"[:90]], []
    return "You told me", [text[:90]], []


@dataclass
class Card:
    key: str
    kind: str
    title: str
    lines: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    side: str = "right"
    born: float = field(default_factory=time.time)  # in the future while its firefly is flying
    ttl: float | None = EVENT_SECONDS
    ends: float = 0.0  # timers: when it rings
    total: float = 0.0  # timers: full length, for the progress line
    gone: float = 0.0  # when it started leaving
    pos: tuple[float, float] | None = None  # where it was last drawn (the firefly's target)


def task_detail(task) -> str:
    """One line about a task: its current step, its answer, or its state."""
    if task.status in ("done", "failed"):
        answer = task.reply.split("\n")[0] or tasks.STATUS_WORDS[task.status]
        return f"{steps.trouble(task)} · {answer}" if steps.trouble(task) else answer
    if task.status == "running" and task.last_step:
        return task.last_step[:1].upper() + task.last_step[1:] + "…" if task.steps[-1][1] is None else "Thinking…"
    return tasks.STATUS_WORDS[task.status]


def ago(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds}s" if seconds < 60 else f"{seconds // 60}m" if seconds < 3600 else f"{seconds // 3600}h"


def until_midnight() -> str:
    now = dt.datetime.now()
    left = (dt.datetime.combine(now.date() + dt.timedelta(days=1), dt.time()) - now).seconds
    return f"{left // 3600}h {left % 3600 // 60}m"


# ------------------------------------------------------------------ the screen -------

class Hud:
    def __init__(self, root: tk.Misc, cfg: dict, on_close=None, ov=None):
        self.cfg, self.on_close, self.ov = cfg, on_close, ov  # ov: the running bar (None when standalone)
        use_palette(cfg.get("hud_palette", "cyan"), cfg.get("hud_accent", ""))
        self.win = tk.Toplevel(root, bg=BG)
        self.win.attributes("-alpha", 0.0)  # invisible first, then fade in (no flash)
        self.win.title("Toby")
        self.win.attributes("-fullscreen", True)
        self.win.bind("<Escape>", self._on_escape)
        self.win.bind("<Control-m>", lambda e: self.toggle_mini())
        self.win.bind("<Return>", lambda e: self.ov and self.ov.fresh_enter(e) and self.approve())
        self.win.bind("<KeyRelease-Return>", lambda e: self.ov and self.ov._enter_up())
        for n, page in enumerate(PAGE_KEYS, 1):  # the tenth is Ctrl+0, as on the keyboard
            self.win.bind(f"<Control-Key-{n % 10}>", lambda e, page=page: self.set_page(page))
        for key in ("<Control-k>", "<Control-K>"):  # the second one: with Caps Lock on
            self.win.bind(key, self.find)
        self.finder = None  # the Ctrl+K search, while it's open
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        load_fonts()
        families = set(tkfont.families(self.win))
        self.font = next((f for f in HEAD if f in families), "TkDefaultFont")
        self.light = next((f for f in LIGHT if f in families), self.font)
        self.body = next((f for f in BODY if f in families), "TkDefaultFont")
        self.mono = next((f for f in MONO if f in families), "TkFixedFont")
        self.widths: dict[tuple, int] = {}  # measure()
        self.c = LiveCanvas(self.win, bg=BG, highlightthickness=0)
        self.alpha = 0.0  # how visible the window is
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Motion>", lambda e: setattr(self, "mouse", (e.x, e.y)))  # for the core's sight
        self.c.bind("<Leave>", lambda e: setattr(self, "mouse", (-1, -1)))
        self.c.bind("<Button-1>", self._on_click, add="+")
        for key in ("<Return>", "<space>"):
            self.c.bind(key, self._press)
        self.c.bind("<KeyRelease-space>", lambda e: self.ov and self.ov._enter_up())
        for event in ("<Enter>", "<Motion>"):  # on the window, so also over the Ask Toby box in it
            self.win.bind(event, lambda e: self._pointer(True), add="+")
        self.win.bind("<Leave>", lambda e: self._pointer(False), add="+")
        self.alive, self.opened, self.closing = True, time.time(), 0.0
        self.last_t = time.time()
        self.data = sample()
        self.shown = {"cpu": 0.0, "mem": 0.0}
        self.cpu_hist: deque[float] = deque([0.0] * 90, maxlen=90)
        self.token_hist: deque[int] = deque(maxlen=90)
        self.cards: dict[str, Card] = {}
        self.read: dict | None = None  # the question whose details you had on screen, to the end
        self.ask_part = 0  # which part of long details the Approvals page shows
        self.ask_lines: tuple = (None, 0, [])  # (question, width, its details in lines)
        self.activity: deque[tuple[float, str, str, str, str]] = deque(maxlen=40)  # (when, tag, text, color, link)
        self.task_seen: dict[int, str] = {}
        self.bound: set[str] = set()
        self.presses: dict[str, object] = {"core": self.roll_call}  # everything you can click: tag → what it does
        self.picked, self.picked_for = "", []  # the one Tab brought you to, and the questions there were then
        self.phase = 0.0
        self.still = False  # Windows' animation effects are off: every frame looks like the one before, unless something happened
        self.usage = config.usage_today()
        self.facts = 0
        self.results_seen = len(ov.results) if ov is not None else 0
        self.related_seen = len(ov.related) if ov is not None else 0
        self.online = None  # None = use the shared watcher; tests can force True/False
        self.playing, self.ticks = "", 0
        self.size = (0, 0)
        self.mouse = (-1, -1)
        self.moved = self.mouse, 0.0  # where the mouse was, and when it last moved
        self.roll = 0.0  # when the last roll call started
        self.roll_result: tuple[int, int] = (0, 0)
        self.fx: list[tuple] = []  # answered approval rows sliding away
        self.core_at = (0, 0, 0)
        self.scrambles: dict[str, tuple[str, float]] = {}
        self.hushed: set[str] = set()  # alerts you said Not now to
        self.card_slots: dict[int, int] = {}  # task → its place beside the core (card_places)
        self.card_y: dict[int, float] = {}
        self.core_now = ()  # what the core was last drawn with
        self.whole = 0.0  # when the whole screen was last drawn
        self.covered = (False, "")  # whether private things were hidden then, and why
        self.card_time = 0.0  # when they last moved
        self.card_new = 0.0  # when one last came or went
        self.card_screen = (0, 0)  # the core's middle when they got their place
        self.carded = False  # are there cards beside the core right now?
        self.ask_seen: tuple = (None, 0.0)  # the question on the main screen, and since when
        self.mini = False
        self.beetle = None  # where it is on the canvas, and its picture
        self.calm = 0  # the window that was told to leave you the keyboard; Tk makes a new one when it changes shape
        self.hover, self.left = False, 0.0  # the mouse is over the mini buddy; when it left
        self.page = "overview"
        self.pbox: dict[str, tuple] = {}  # panel boxes of the current page
        self.sel_skill = ""
        self.history = config.usage_history()
        self.accounts: list[tuple] = []  # Connections page: (connector, permissions you gave)
        self.export_note = ""  # Log page: where the exported file went
        self.connecting, self.connect_note = "", ""  # the service being signed in to; what came of it
        self.entry = None
        for box in (self.c, self.win):
            box.bind("<Tab>", lambda e: self._tab(1))
            box.bind("<Shift-Tab>", lambda e: self._tab(-1))
        if ov is not None:
            self.entry = tk.Entry(self.c, bg=SURFACE, fg=TEXT, insertbackground=theme.ACCENT, relief="flat",
                                  font=(self.body, 12), highlightthickness=0, bd=0)
            self.entry.bind("<Return>", self._on_enter)
            self.entry.bind("<Tab>", lambda e: self._tab(1))  # by itself, a text box only goes to the next text box
            self.entry.bind("<Shift-Tab>", lambda e: self._tab(-1))
            self.entry.bind("<FocusIn>", lambda e: setattr(self, "picked", ""))
            # a label on top, never text in the box itself: that could be sent
            self.hint = tk.Label(self.entry, text="Ask Toby anything", bg=SURFACE, fg=DIM, bd=0, padx=0, pady=0, cursor="xterm")
            self.hint.bind("<Button-1>", lambda e: (self.mini and self.win.focus_force(), self.entry.focus_set()))
            for key in ("<Control-k>", "<Control-K>"):  # by itself, a text box would delete the rest of the line
                self.entry.bind(key, self.find)
            # the corner box is borderless, and Windows won't give it the keyboard on a click by itself
            self.entry.bind("<Button-1>", lambda e: self.mini and self.win.focus_force(), add="+")
        watch_internet()
        self.focus()
        self._sample()
        self._frame()

    # ------------------------------------------------------------------ state ------

    @property
    def mood(self) -> str:
        return self.ov.bug_state if self.ov else "idle"

    @property
    def buddy_move(self) -> str:
        """What the mini buddy's beetle does now, one of bug.STATES. What needs you comes first."""
        ov, drive = self.ov, driving.now()
        if ov and ov.pending_confirm or drive and drive.handed:
            return "asking"
        if drive:
            return "watching"
        if self.mood in ("listening", "talking") or not ov:
            return self.mood
        ended = {t.status: time.time() - t.finished for t in ov.runner.tasks if not t.active}  # the newest of each kind
        if self.mood == "error" or ended.get("failed", TASK_SECONDS) < TASK_SECONDS:
            return "worried"
        if any(t.status in ("running", "waiting") for t in ov.runner.tasks):
            return "thinking" if self.mood == "thinking" else "working"
        if ended.get("done", HAPPY_SECONDS) < HAPPY_SECONDS:
            return "done"
        return "dozing" if self.mood == "idle" and voice.late(self.cfg) else self.mood

    @property
    def level(self) -> float:
        return self.ov.recorder.level if self.ov and self.ov.recorder.recording else 0.0

    def focus(self) -> None:
        self.win.focus_force()
        if self.entry:
            self.entry.focus_set()

    def _sample(self) -> None:
        """Once a second: readings, alerts, music and timers."""
        if not self.alive:
            return
        self.ticks += 1
        self.data = d = sample(self.data)
        self.cpu_hist.append(d["cpu"])
        if self.ticks % 5 == 1:
            from . import memory

            self.usage = config.usage_today()
            self.facts = len(memory.facts())
            if self.page == "usage":
                self.history = config.usage_history()
        self.token_hist.append(self.usage.get("tokens", 0))
        if d["mem"] >= 90 and self.ticks % 10 == 1:
            look_for_hog()
        if self.ticks % 2 == 1:
            self.playing = now_playing()
        live = set()
        online = ONLINE["ok"] if self.online is None else self.online
        for key, title, detail in alerts(d, online, HOG["app"]):
            live.add(f"alert:{key}")
            self.upsert(Card(f"alert:{key}", "alert", title, [detail], ttl=None))
        if self.playing:
            live.add("media")
            self.upsert(Card("media", "media", "Now playing", [self.playing[:60]], side="left", ttl=None))
        for t in tools.active_timers():
            key = f"timer:{id(t)}"
            live.add(key)
            self.upsert(Card(key, "timer", str(t.label).capitalize(), side="left", ttl=None, ends=t.ends,
                             total=t.total))
        self.hushed &= live  # once it's over, the next time counts again
        for key, card in self.cards.items():  # standing cards leave when their reason is gone
            if card.ttl is None and key.split(":")[0] in ("alert", "media", "timer") and key not in live \
                    and not card.gone:
                card.gone = time.time()
        if self.mini:
            self._mini_geometry()
        self.win.after(1000, self._sample)

    def log(self, tag: str, text: str, color: str = "", link: str = "") -> None:
        self.activity.appendleft((time.time(), tag, text, color or TEXT, link))

    def _watch_tasks(self) -> None:
        """New requests, ones that need you, and finished ones go into the activity log."""
        for t in list(self.ov.runner.tasks) if self.ov else []:
            before = self.task_seen.get(t.id)
            if before == t.status:
                continue
            self.task_seen[t.id] = t.status
            if t.private:
                continue
            if before is None:
                self.log("YOU", t.text, DIM)
            if t.status == "waiting":
                self.log("TOBY", f"Needs your OK: {t.text}", AMBER)
            elif t.status == "done":
                self.log("TOBY", task_detail(t))
            elif t.status == "failed":
                self.log("FAILED", task_detail(t), RED)

    def close_card(self, key: str) -> None:
        """× on a task or card: cancel the task if it's still going, otherwise put the card away."""
        if key.startswith("task:") and self.ov:
            task_id = int(key.split(":")[1])
            if any(t.id == task_id and t.active for t in self.ov.runner.tasks):
                self.ov.runner.cancel(task_id)
                return
        self.dismiss(key)

    def recolor(self) -> None:
        """You picked another color (/settings)."""
        if self.entry:
            self.entry.configure(insertbackground=theme.ACCENT)
        self.size = (0, 0)  # redraw the fixed parts in the new colors

    def set_page(self, page: str) -> None:
        """Switch tabs: Overview, Skills, Approvals, Tasks, Schedule, Usage, Connections."""
        if page != self.page:
            self.page = page
            self.size = (0, 0)  # redraw the panels for this page
            if page == "usage":
                self.history = config.usage_history()

    # ------------------------------------------------------------------ mini mode --

    def toggle_mini(self) -> None:
        """Full screen ⇄ the mini buddy: a small always-on-top box in the corner, to watch work happen.
        The mini buddy never takes the keyboard; only a click in its Ask Toby box does."""
        if self.finder:
            self.finder.close()
        self.mini, self.hover = not self.mini, False
        if self.ov:
            self.ov.hud_mini = self.mini  # the hotkey brings it back the same way
        if self.mini:
            self.win.attributes("-fullscreen", False)
            self.win.overrideredirect(True)
            self.win.attributes("-topmost", True)
            self._mini_geometry()
        else:
            self._mini_h = 0
            if self.calm:
                winapi.leave_keyboard(self.calm, False)
                self.calm = 0
            self.win.overrideredirect(False)
            self.win.attributes("-topmost", False)
            self.win.attributes("-fullscreen", True)
            self.focus()

    def _line_height(self, size: int) -> int:
        return int(self.win.tk.call("font", "metrics", (self.body, size), "-linespace"))

    def _plate(self) -> int:
        """Height of the part with the beetle: Windows' text size decides how much the lines beside it need."""
        return max(PLATE, 20 + 2 * self._line_height(13) + 3 * self._line_height(11))

    def _ring(self) -> int:
        """From the top of that part to the ring: it's in the middle."""
        return (self._plate() - 104) // 2

    def _mini_row(self) -> int:
        """Height of one task in the details: its name, and its state under it."""
        return 10 + self._line_height(11) + self._line_height(9)

    def _doing(self) -> str:
        """What Toby is doing now, in a few words."""
        ov, drive = self.ov, driving.shown()
        if not ov:
            return "Watching over your PC."
        if ov.pending_confirm:
            return "I need your OK"
        if drive:
            return f"Your turn: {drive.yours}" if drive.handed else drive.yours or drive.step or drive.what
        if self.mood not in ("listening", "talking"):
            now = time.time()
            for task in reversed(ov.runner.tasks):
                if task.status == "failed" and now - task.finished < TASK_SECONDS:
                    return f"Problem: {task.text}"
            running = [task for task in ov.runner.tasks if task.status == "running"]
            if running:
                return task_detail(running[-1])
        return ov.subtitle.cget("text")

    def _counts(self) -> tuple[str, str]:
        """("2 running, 1 waiting for you", its color)"""
        listed = self._recent_tasks()
        parts = [f"{n} {word}" for status, word in (("running", "running"), ("waiting", "waiting for you"), ("failed", "with a problem"),
                                                    ("queued", "queued"), ("paused", "paused"))
                 if (n := sum(task.status == status for task in listed))]
        urgent = any(task.status in ("waiting", "failed") for task in listed)
        return ", ".join(parts) or "No tasks running", AMBER if urgent else theme.ACCENT if parts else DIM

    def _next_up(self) -> str:
        """The next timer, or the next rule for a time of day."""
        now = time.time()
        coming = [(t.ends, str(t.label)) for t in tools.active_timers()]
        coming += [(at, r["does"]) for r in automations.rules() if (at := automations.next_at(r, now))]
        if not coming:
            return "No reminders"
        at, what = min(coming)
        return f"{dt.datetime.fromtimestamp(at):%H:%M}  {what[:1].upper()}{what[1:]}"

    def _mic(self) -> tuple[str, str, object]:
        """What the mic does, its color, and what a click changes (None: nothing)."""
        ov = self.ov
        if not ov or not self.cfg.get("voice_input", True):
            return "Mic off in the settings", DIM, None
        if private.on():
            return "Mic off: you're private", DIM, None
        if ov.recorder.recording:
            return ("Mic on: just answer" if ov.talk_source == "answer" else "Mic on: listening to you"), theme.ACCENT, ov._mic_clicked
        if ov.dictating:
            return "Mic on: typing what you say", theme.ACCENT, None
        if ov.wake:
            return f"Mic on: waiting for “{ov.wake.phrase}”", theme.ACCENT, ov._toggle_wake
        return "Mic off", DIM, ov._mic_clicked

    def _mic_click(self) -> None:
        action = self._mic()[2]
        if action:
            action()

    def open_page(self, page: str) -> None:
        """From the mini buddy to the full screen. Not while Toby types: it would cover the app it types in."""
        drive = driving.now()
        if drive and not drive.handed:
            return
        if self.mini:
            self.toggle_mini()
        self.set_page(page)

    def _open_home(self) -> None:
        self.open_page("approvals" if self.ov and self.ov.pending_confirm else "overview")

    def _pointer(self, inside: bool) -> None:
        self.hover = self.hover or inside
        self.left = 0.0 if inside else time.time()  # going from the picture to the box in it is a leave too

    @property
    def details_open(self) -> bool:
        """The part above the mini buddy: while the mouse is there, or you're typing in it."""
        if self.left and time.time() - self.left > STAY:
            self.hover, self.left = False, 0.0
        return self.hover or bool(self.entry) and self.entry.focus_get() is self.entry

    def _mini_parts(self) -> dict[str, int]:
        """The corner view from top to bottom: {part: its height}. The beetle is last, so it stays where it is."""
        opened, covered = self.details_open, shield.on(self.cfg)
        recent = self._recent_tasks()
        listed, going = len(recent), sum(t.active or t.status == "failed" for t in recent)
        above = {
            "tasks": 14 + self._mini_row() * max(1, min(MINI_ROWS, listed)) + self._line_height(9) * (listed > MINI_ROWS)
            if opened and not covered else 0,
            "ask": 52 if opened and self.entry else 0,
            "question": 64 if self.ov and self.ov.pending_confirm and not covered else 0,
            "strip": 86 if covered else 64 + self._line_height(11) * (len(self._strip_lines()) - 1) if self.strip() else 0}
        # more than one task: edges of cards behind it, unless something else is on top
        stack = 0 if any(above.values()) else LEAF * min(2, max(0, going - 1))
        return {"stack": stack, **above, "plate": self._plate()}

    def _mini_top(self, part: str) -> int:
        parts = self._mini_parts()
        return sum(list(parts.values())[:list(parts).index(part)])

    def _mini_height(self) -> int:
        return sum(self._mini_parts().values())

    def _mini_geometry(self) -> None:
        height = self._mini_height()
        if getattr(self, "_mini_h", 0) == height:
            return
        self._mini_h = height
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        self.win.geometry(f"{MINI_W}x{height}+{sw - MINI_W - 24}+{sh - height - 64}")

    def _recent_tasks(self) -> list:
        """Everything still going, and what ended a moment ago."""
        if not self.ov:
            return []
        now = time.time()
        return [t for t in self.ov.runner.tasks if t.active or now - t.finished < TASK_SECONDS]

    def _mini_tasks(self) -> list:
        """The ones there is room for: first what needs you, then what runs, then who is next in line."""
        need = {"waiting": 0, "failed": 1, "running": 2, "paused": 3, "queued": 4}
        recent = self._recent_tasks()
        keep = sorted(range(len(recent)), key=lambda i: (need.get(recent[i].status, 5), tasks.place(recent[i]) if recent[i].status == "queued" else (-i,)))[:MINI_ROWS]
        return [recent[i] for i in sorted(keep)]

    def upsert(self, card: Card) -> None:
        old = self.cards.get(card.key)
        if old and not old.gone:
            old.kind, old.title, old.lines, old.ends = card.kind, card.title, card.lines, card.ends  # in place
            return
        self.cards[card.key] = card
        tag = {"done": "DONE", "info": "FOUND", "failed": "FAILED", "recall": "MEMORY", "alert": "ALERT",
               "timer": "TIMER"}.get(card.kind)
        if tag and not private.on():
            detail = f": {card.lines[0]}" if card.lines and card.kind != "alert" else ""
            color = {"failed": RED, "alert": AMBER, "recall": VIOLET}.get(card.kind, TEXT)
            self.log(tag, card.title + detail, color, card.links[0] if card.links else "")

    def _take_results(self) -> None:
        """New tool results and recalled memories from the bar."""
        results = self.ov.results if self.ov else []
        for name, args, result in results[self.results_seen:]:
            made = card_for_result(name, args, str(result))
            if made:
                kind, title, lines, links = made
                self.upsert(Card(f"r{self.results_seen}", kind, title, lines, links))
                if name == "web_answer":
                    for title, url in web.links(str(result))[1:]:  # the card itself logged the first one
                        self.log("FOUND", title, TEXT, url)
                if name in OPENERS and kind == "done":
                    self.step_aside()
            self.results_seen += 1
        found_lists = self.ov.related if self.ov else []
        for found in found_lists[self.related_seen:]:
            for n, (kind, text, path) in enumerate(found):
                self.upsert(Card(f"recall{self.related_seen}.{n}", "recall", *recall_card(kind, text, path)))
            self.related_seen += 1

    def step_aside(self) -> None:
        """Toby just opened something: get out of its way (setting: After opening)."""
        after = self.cfg.get("hud_after_open", "corner")
        if after == "corner" and not self.mini:
            self.toggle_mini()
        elif after == "hide":
            self.close()

    def dismiss(self, key: str) -> None:
        card = self.cards.get(key)
        if card and not card.gone:
            card.gone = time.time()

    def open_link(self, path: str) -> None:
        """Open a web page, or show a found file in Explorer, selected, rather than running it."""
        if path.startswith(("https://", "http://")):
            with contextlib.suppress(private.Private):  # the page above says it's private
                private.browse(path)
            return
        subprocess.Popen(["explorer", "/select,", path])

    # ------------------------------------------------------------------ input ------

    def _on_enter(self, _ev=None) -> str:
        """Hand what was typed to the bar, exactly as if typed there."""
        ov = self.ov
        text, fresh = self.entry.get().strip(), ov.fresh_enter(_ev)
        if ov.pending_confirm and not text:
            if fresh:
                self.approve()
            return "break"
        if text:
            self.entry.delete(0, "end")
            ov.entry.delete(0, "end")
            ov.entry.insert(0, text)
            ov._on_enter()
        return "break"

    def approve(self) -> None:
        """Yes to the question on screen, once you could read all of it."""
        ov = self.ov
        if not (ov and ov.pending_confirm) or shield.on(self.cfg):  # never a yes to a question that's covered
            return
        entry = next((e for e in ov.confirm_waiting if e.get("shown")), None)
        if entry and self.unread(entry):
            self.review()
        else:
            ov._answer_confirm(True)

    def unread(self, entry: dict) -> bool:
        return self.read is not entry and details.must_read(entry)

    def review(self) -> None:
        """Show the details: the Approvals page, or the next part when you're on it."""
        if self.page == "approvals" and not self.mini:
            self.ask_part += 1
            return
        if self.mini:
            self.toggle_mini()
        self.set_page("approvals")

    def find(self, _ev=None) -> str:
        """Ctrl+K: search every page, setting and skill."""
        from .finder import Finder

        if self.mini:
            self.toggle_mini()
        self.finder = self.finder or Finder(self)
        return "break"

    def _on_escape(self, _ev=None) -> str:
        if self.ov and (self.ov.pending_confirm or self.ov.recorder.recording):
            self.ov._on_escape()  # say no / stop listening
        elif self.ov and self.ov.hush():
            pass  # the first Esc only silences Toby
        else:
            self.close()
        return "break"

    def feed_rows(self) -> list[tuple[str, str, str, str]]:
        """(icon, icon color, text, text color) for each line in the bar's feed."""
        rows = []
        for row in self.ov.feed.winfo_children() if self.ov else ():
            labels = [w for w in row.winfo_children() if isinstance(w, tk.Label)]
            if not labels:
                continue
            icon = labels[0] if len(labels) > 1 else None
            text = labels[-1]
            rows.append((icon.cget("text") if icon else "", icon.cget("fg") if icon else DIM,
                         text.cget("text"), text.cget("fg")))
        return rows

    # ------------------------------------------------------------------ loop -------

    def close(self) -> None:
        if not self.closing:
            self.closing = time.time()
            if self.ov:
                self.ov.hud_mini = self.mini  # reopen the same way

    def _destroy(self) -> None:
        self.alive = False
        self.win.destroy()
        if self.on_close:
            self.on_close()

    def _frame(self) -> None:
        if not self.alive:
            return
        wait = 1000  # a frame that couldn't be drawn: the error is in the log, and the screen goes on
        try:
            wait = self._draw()
        finally:
            if self.alive:
                self.win.after(wait, self._frame)

    def _draw(self) -> int:
        """One frame. Returns how long the next one can wait, in milliseconds."""
        w, h = self.c.winfo_width(), self.c.winfo_height()
        if w < 50:
            w, h = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        if (size := (w, h, self.mini, self.page, self._mini_parts() if self.mini else None)) != self.size:
            self.size = size
            self.c.delete("all")
            if self.entry:
                font = (self.body, 12 if self.mini else self.px(1))
                self.entry.configure(font=font), self.hint.configure(font=font)
            self._static_mini(w, h) if self.mini else self._static(w, h)
        now, self.still = time.time(), winapi.less_motion()
        t = now - self.opened
        if self.closing:
            alpha = 0 if self.still else 1 - (now - self.closing) / 0.25
            if alpha <= 0:
                self._destroy()
                return 0
        else:
            alpha = 1.0 if self.still else min(1.0, t / 0.35)
        if alpha != self.alpha:
            self.alpha = alpha
            self.win.attributes("-alpha", max(0.0, alpha))
        dt_s, self.last_t = now - self.last_t, now
        if self.still:
            t, dt_s = 1.5, 0.0
        for key in self.shown:
            self.shown[key] += (self.data[key] - self.shown[key]) * 0.1
        self._take_results()
        self._watch_tasks()
        for key, c in list(self.cards.items()):
            if c.ttl and not c.gone and now - c.born > c.ttl:
                c.gone = now
            if c.gone and now - c.gone > 0.3:
                del self.cards[key]
        if self.entry and bool(self.entry.get()) == bool(self.hint.winfo_manager()):
            self.hint.place_forget() if self.entry.get() else self.hint.place(x=4, rely=0.5, anchor="w")  # 4: the cursor
        lively = self._lively(now)
        if not lively and self._core_only(now, t, dt_s):
            return CALM_MS
        self.whole, self.covered = 0.0, (shield.on(self.cfg), shield.why(self.cfg))  # 0: if this one fails halfway, the next is whole again
        self.c.begin()
        self._live_mini(w, h, t, dt_s) if self.mini else self._live(w, h, t, dt_s)
        if self.finder:
            self.finder.draw(w, h)
        if not self.mini and not shield.on(self.cfg):
            self._effects(now)
        self._you_are_here()
        self.c.end()
        self.whole = now
        return FPS_MS if lively else CALM_MS

    def _lively(self, now: float) -> bool:
        """Something opens or closes, you point at something or you talk: that needs the most frames."""
        if self.mouse != self.moved[0]:
            self.moved = self.mouse, now
        return bool(self.closing or self.fx or self.finder or self.level or now - self.roll < 4
                    or now - max(self.opened, self.moved[1], self.card_new) < 1
                    or any(c.gone or now - c.born < 1 for c in self.cards.values())
                    or any(now - since < 0.5 for _, since in self.scrambles.values()))

    def _core_only(self, now: float, t: float, dt_s: float) -> bool:
        """Nothing happens: four whole frames a second are enough, and between them only the core moves."""
        if (now - self.whole > 0.25 or self.covered != (shield.on(self.cfg), shield.why(self.cfg)) or self.page != "overview" or self.mini or self.card_slots or not self.core_now
                or self.mood not in ("idle", "sleeping")
                or self.ov and (self.ov.pending_confirm or any(t.active for t in self.ov.runner.tasks))):
            return False
        L, *counts = self.core_now
        return self.still or self.c.again(lambda: self._core(L, t, dt_s, *counts))

    # ------------------------------------------------------------------ drawing ----

    def _layout(self, w: int, h: int) -> dict:
        """Every place on the screen, with the sizes of design/mockup-u0.html. "rem" is its base size in
        pixels: gaps and texts (`px`) are multiples of it, so they grow and shrink together."""
        def clamp(low, size, high):
            return max(low, min(high, size))

        rem = clamp(14, w * 0.0055 + h * 0.0085, 21)
        fx1, fy1 = int(clamp(14, w * 0.03, 60)), int(clamp(14, h * 0.025, 28))
        fx2, fy2 = w - fx1, h - fy1
        head = fy1 + int(max(50, h * 0.066))
        pad, gap = int(rem * 1.5), int(rem)
        y0, y_end = head + int(rem * 1.3), fy2 - 28 - int(rem * 0.5)  # 28: the footer, inside the frame
        cw = int((fx2 - fx1 - 4 * pad) * 22 / 97)
        span = y_end - y0 - 2 * gap

        def column(x1, ratios):
            out, y = [], y0
            for r in ratios:
                out.append((x1, y, x1 + cw, y + int(span * r)))
                y += int(span * r) + gap
            return out

        left = column(fx1 + pad, (0.27, 0.36, 0.37))
        right = column(fx2 - pad - cw, (0.31, 0.32, 0.37))
        bottom = (left[0][2] + pad, y_end - int((y_end - y0) * 0.34), right[0][0] - pad, y_end)
        top = y0 + int(rem * 4.6)  # under the greeting
        R = int(min((bottom[1] - top) * 0.34, (fx2 - fx1) * 0.15))  # clear of the greeting and Ask Toby
        return {"frame": (fx1, fy1, fx2, fy2), "head": head, "left": left, "right": right, "bottom": bottom,
                "top": top, "cx": w // 2, "cy": (top + bottom[1]) // 2, "R": R, "y0": y0, "rem": rem}

    def px(self, rem: float) -> int:
        """A text size of the page as Tk wants it; negative is in pixels, whatever Windows' scaling is."""
        return -round(self._layout(*self.size[:2])["rem"] * rem)

    def _grown(self, size: int) -> int:
        """The other pages give sizes in points (10 is normal text): they follow the screen like the page's sizes."""
        return -round(max(size, 8) * max(1.25, self._layout(*self.size[:2])["rem"] * 0.08)) if size > 0 and not self.mini else size

    @staticmethod
    def card_places(L: dict, slots) -> dict[int, tuple]:
        """{slot: box} for the task cards beside the core: 0 and 2 on the left, 1 on the right.
        The core never makes room for them; {} on a screen too small to have any beside it."""
        ring, rem = int(L["R"] * 1.22) + 12, L["rem"]
        width = L["cx"] - ring - L["bottom"][0]
        if width < CARD_MIN:
            return {}
        gap = int(0.7 * rem)
        # as high as two lines of name and three steps need, or half the room; all the same, so they line up
        height = int(min(11.2 * rem, (L["bottom"][1] - L["top"] - gap - rem) / 2))
        out = {}
        for side in (0, 1):
            here = sorted(s for s in slots if s % 2 == side)
            x = L["cx"] + ring if side else L["cx"] - ring - width
            y = L["cy"] - (len(here) * (height + gap) - gap) // 2  # centered on the core
            for n, slot in enumerate(here):
                top = y + n * (height + gap)
                out[slot] = (x, top, x + width, top + height)
        return out

    def _text(self, x, y, text, size, color=TEXT, anchor="nw", font=None, tag="live", angle=0):
        return self.c.create_text(x, y, text=text, fill=color, anchor=anchor, tags=tag, angle=angle,
                                  font=(font or self.body, self._grown(size)))

    def measure(self, text: str, size: int, font: str | None = None) -> int:
        # No tkfont.Font objects kept: their cleanup calls Tk, and Tk aborts if that
        # happens on a background thread. Ask Tk to measure directly instead.
        # The same words come back every frame, and each question to Tk takes time, so the widths are kept.
        key = text, self._grown(size), font or self.body
        if key not in self.widths:
            if len(self.widths) > 5000:
                self.widths.clear()
            self.widths[key] = int(self.win.tk.call("font", "measure", (key[2], key[1]), text))
        return self.widths[key]

    def fit(self, text: str, size: int, width: float, font: str | None = None) -> str:
        """Shorten text with … until it fits `width` pixels in that font."""
        if self.measure(text, size, font) <= width:
            return text
        while text and self.measure(text + "…", size, font) > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def _effects(self, now: float) -> None:
        """Motion layered on top: answered approval rows sliding away."""
        keep = []
        for fx in self.fx if not self.still else ():
            p = (now - fx[-1]) / 0.45
            if p >= 1:
                continue
            keep.append(fx)
            if fx[0] == "gone":  # a row that was answered slides right and fades
                _, text, (x1, y1, x2, y2), ok, _t = fx
                dx, fade = 80 * p * p, 1 - p
                self.c.create_rectangle(x1 + dx, y1, x2 + dx, y2, fill=blend(PANEL, SURFACE, fade), width=0,
                                        tags="live")
                self._text(x1 + 24 + dx, (y1 + y2) / 2, text, self.px(1), blend(PANEL, TEXT, fade), "w")
                self._text(x2 - 20 + dx, (y1 + y2) / 2, spaced("APPROVED" if ok else "DENIED"), self.px(0.76),
                           blend(PANEL, MINT if ok else RED, fade), "e", font=self.font)
        self.fx = keep

    def _on_click(self, ev) -> None:
        cx, cy, R = self.core_at
        if self.page == "overview" and not self.mini and R and math.hypot(ev.x - cx, ev.y - cy) < R * 0.5:
            self.roll_call()

    def roll_call(self) -> None:
        """Click the core: every part of Toby answers, and the ones that don't are named."""
        from . import semantic

        ov, cfg = self.ov, self.cfg
        online = ONLINE["ok"] if self.online is None else self.online
        parts = [("brain", bool(config.api_key(cfg)) and online), ("ears", cfg.get("voice_input", True)),
                 ("voice", not (ov and ov.muted)), ("memory", True), ("search", semantic.available()),
                 ("task slots", True)]
        ok = sum(1 for _, up in parts if up)
        self.roll, self.roll_result = time.time(), (ok, len(parts))
        quiet = [name for name, up in parts if not up]
        self.log("ROLL", f"{ok} of {len(parts)} parts answered." + (f" Not answering: {', '.join(quiet)}."
                                                                     if quiet else " All good."),
                 MINT if not quiet else AMBER)

    def _clickable(self, tag: str, action) -> None:
        self.presses[tag] = action
        self.c.tag_bind(tag, "<Button-1>", lambda e: action())
        self.c.tag_bind(tag, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
        self.c.tag_bind(tag, "<Leave>", lambda e: self.c.configure(cursor=""))

    def _bind_once(self, tag: str, action) -> None:
        if tag not in self.bound:
            self.bound.add(tag)
            self._clickable(tag, action)

    def _place_of(self, tag: str) -> tuple | None:
        """Where this button is on the screen; None while it isn't there."""
        cx, cy, R = self.core_at
        if tag == "core":
            r = R * 0.5
            return (cx - r, cy - r, cx + r, cy + r) if self.page == "overview" and not self.mini and R else None
        return self.c.bbox(tag)

    def _tab(self, by: int) -> str:
        """Tab: from the Ask Toby box to everything you can click, left to right and down, and back to the box."""
        places = {tag: box for tag in self.presses if (box := self._place_of(tag))}
        tags = ["", *sorted(places, key=lambda tag: (places[tag][1] // 12, places[tag][0]))]  # 12: one line, give or take
        at = tags.index(self.picked) if self.picked in tags else 0
        self.picked, self.picked_for = tags[(at + by) % len(tags)], self._asking()
        (self.c if self.picked or not self.entry else self.entry).focus_set()
        self.whole = 0.0  # the ring shows with the next frame
        return "break"

    def _asking(self) -> list[int]:
        return [id(e) for e in self.ov.confirm_waiting] if self.ov else []

    def _press(self, ev) -> str:
        """Enter or Space on the one with the ring. It never reaches the window: there, Enter would say yes to a question."""
        fresh = not self.ov or self.ov.fresh_enter(ev)
        same, self.picked_for = self.picked_for == self._asking(), self._asking()  # else it may be another question's button by now
        if fresh and same and self.picked in self.presses and self._place_of(self.picked):
            self.presses[self.picked]()
        return "break"

    def _you_are_here(self) -> None:
        if self.picked and self.c.focus_lastfor() is self.c and (box := self._place_of(self.picked)):
            self.c.create_rectangle(box[0] - 4, box[1] - 3, box[2] + 4, box[3] + 3, outline=theme.TITLE, width=2, tags="live")

    def _panel(self, box, title: str, link: str = "") -> None:
        """Chamfered glass panel: two cut corners, hairline border, accent brackets.
        link: a page; clicking the title opens it (the overview's panels lead to their pages)."""
        x1, y1, x2, y2 = box
        k, b, S = 16, 15, "static"
        rem = self._layout(*self.size[:2])["rem"]
        self.c.create_polygon(x1, y1, x2 - k, y1, x2, y1 + k, x2, y2, x1 + k, y2, x1, y2 - k, fill=PANEL,
                              outline=LINE, tags=S)
        self.c.create_line(x1, y1 + b, x1, y1, x1 + b, y1, fill=theme.ACCENT, tags=S)
        self.c.create_line(x2 - b, y2, x2, y2, x2, y2 - b, fill=theme.ACCENT, tags=S)
        tag = (S, f"open_{link}") if link else S
        self._text(x1 + rem * 0.95, y1 + rem * 1.32, spaced(title), self.px(0.84), theme.TITLE, "w", font=self.font, tag=tag)
        if link:
            self._clickable(f"open_{link}", lambda: self.set_page(link))

    def _badge(self, box, text: str, color: str) -> None:
        rem = self._layout(*self.size[:2])["rem"]
        x2, y, side, half = box[2] - rem * 0.95, box[1] + rem * 1.32, rem * 0.45, rem * 0.6
        item = self._text(x2 - side, y, spaced(text), self.px(0.66), color, "e", font=self.font)
        left = self.c.bbox(item)[0]
        self.c.create_rectangle(left - side, y - half, x2, y + half, outline=BADGE_LINE if color == theme.ACCENT else color,
                                tags="live")

    def _segments(self, x1, y, x2, frac, color, n=30, height=7) -> None:
        """A meter made of small blocks."""
        step = (x2 - x1) / n
        lit = round(max(0.0, min(1.0, frac)) * n)
        for i in range(n):
            self.c.create_rectangle(x1 + i * step, y, x1 + (i + 1) * step - 2, y + height, width=0, tags="live",
                                    fill=color if i < lit else blend(PANEL, DIM, 0.18))

    def _spark(self, x1, y1, x2, y2, values, top, fill_under=False) -> None:
        values = list(values)
        if len(values) < 2:
            return
        top = max(top, 1e-9)
        pts = []
        for i, v in enumerate(values):
            pts += [x1 + (x2 - x1) * i / (len(values) - 1), y2 - (y2 - y1) * min(1.0, v / top)]
        if fill_under:
            self.c.create_polygon(x1, y2, *pts, x2, y2, fill=blend(PANEL, theme.ACCENT, 0.12), width=0, tags="live")
        self.c.create_line(*pts, fill=theme.ACCENT, width=2, tags="live")

    def _static(self, w: int, h: int) -> None:
        L, S = self._layout(w, h), "static"
        fx1, fy1, fx2, fy2 = L["frame"]
        mid = (fy1 + L["head"]) / 2
        for x in range(fx1 + 32, fx2, 32):  # the faint grid behind everything
            self.c.create_line(x, L["head"], x, fy2, fill=GRID, tags=S)
        for y in range(L["head"] + 32, fy2, 32):
            self.c.create_line(fx1, y, fx2, y, fill=GRID, tags=S)
        self.c.create_rectangle(fx1, fy1, fx2, fy2, outline=LINE, tags=S)
        for x, y, dx, dy in ((fx1, fy1, 1, 1), (fx2, fy1, -1, 1), (fx1, fy2, 1, -1), (fx2, fy2, -1, -1)):
            ox, oy = x - dx * 5, y - dy * 5  # brackets just outside the frame's corners
            self.c.create_line(ox, oy + dy * 22, ox, oy, ox + dx * 22, oy, fill=theme.ACCENT, width=2, tags=S)
        self.c.create_line(fx1, L["head"], fx2, L["head"], fill=LINE, tags=S)
        pad = int(L["rem"] * 1.5)
        name = self._text(fx1 + pad, mid, spaced("TOBY"), self.px(1.45), theme.TITLE, "w", font=self.font, tag=S)
        self.status_x = self.c.bbox(name)[2] + int(L["rem"])
        self.chips_x = fx2 - pad - self.measure("00:00", self.px(1.3), self.mono) - int(L["rem"])
        self.header = None  # the chips and tabs draw themselves with the next frame
        fy, small = fy2 - 14, self.px(0.68)
        self._text(fx1 + pad, fy, spaced(dict(PAGE_TITLES)[self.page]), small, DIM, "w", font=self.font, tag=S)
        self._text(fx2 - pad, fy, spaced("SHRINK CTRL+M"), small, DIM, "e", font=self.font, tag=(S, "shrink"))
        self._text(self.c.bbox("shrink")[0], fy, spaced(f"CTRL+K SEARCH  ·  CTRL+1…{len(PAGE_KEYS) % 10} PAGES  ·  "),
                   small, DIM, "e", font=self.font, tag=S)
        self._clickable("shrink", self.toggle_mini)
        if self.page != "overview":
            from . import hud_pages

            hud_pages.STATIC[self.page](self, (L["left"][0][0], L["y0"], L["right"][0][2], L["left"][2][3]))
            return
        for box, title, link in zip(L["left"] + L["right"], ("USAGE LIMITS", "TIMERS / NOW", "PC PULSE",
                                                             "TOKENS TODAY", "TASK ROSTER", "ACTIVITY"),
                                    ("usage", "schedule", "", "usage", "tasks", "skills")):
            self._panel(box, title, link)
        self._panel(L["bottom"], "ASK TOBY", "approvals")
        self._core_static(L)
        b = L["bottom"]
        if self.entry:
            from .hud_pages import button

            x1, y, x2, rem = b[0] + L["rem"] * 0.95, b[3] - L["rem"] * 0.75 - 20, b[2] - L["rem"] * 0.95, L["rem"]
            right = x2 - rem * 4
            self.c.create_rectangle(x1, y - 20, right, y + 20, fill=SURFACE, outline=LINE, tags=S)
            self.c.create_window(x1 + rem * 0.8, y, window=self.entry, anchor="w", width=right - x1 - rem * 1.6, tags=S)
            # nothing typed: nothing happens, because Enter in an empty box answers what waits for you
            button(self, x2, y, "ASK", lambda: self.entry.get().strip() and self._on_enter(), width=rem * 3.5, height=40, layer=S)

    def _tabs(self, x2: float, y1: float, y2: float, write, pad: float) -> None:
        """The header's page tabs, words only, ending at x2; the open one is lit and underlined."""
        self.c.delete("tabs")
        x2 = round(x2)
        for page, title in reversed(PAGE_TITLES):
            on, tag = page == self.page, f"tab_{page}"
            x1 = round(x2 - self.measure(write(title), self.px(0.74), self.font) - pad)
            self.c.create_rectangle(x1, y1 + 1, x2, y2 - 1, fill=blend(BG, theme.ACCENT, 0.1) if on else BG, width=0,
                                    tags=("static", "tabs", tag))
            if on:
                self.c.create_line(x1, y2 - 1, x2, y2 - 1, fill=theme.ACCENT, width=2, tags=("static", "tabs"))
            self._text((x1 + x2) / 2, (y1 + y2) / 2, write(title), self.px(0.74), theme.TITLE if on else DIM, "center",
                       font=self.font, tag=("static", "tabs", tag))
            self._clickable(tag, lambda p=page: self.set_page(p))
            x2 = x1

    def _core_static(self, L: dict) -> None:
        """The parts of the core that don't move: the ring of text, thin rings, connectors."""
        S, cx, cy, R = "static", L["cx"], L["cy"], L["R"]
        ring = "TOBY CORE // TASKS // VOICE // MEMORY // TOOLS // YOUR PC // "
        n = 100
        for i in range(n):
            a = math.pi / 2 - math.tau * i / n
            self._text(cx + R * 1.13 * math.cos(a), cy - R * 1.13 * math.sin(a), ring[i % len(ring)], -max(8, round(R * 0.062)), DIM,
                       "center", font=self.font, tag=S, angle=math.degrees(a) - 90)
        for r in (1.04, 1.22):
            self.c.create_oval(cx - R * r, cy - R * r, cx + R * r, cy + R * r, outline=LINE, tags=S)
        for side, boxes in ((-1, L["left"][:2]), (1, L["right"][:2])):
            wires = (S, "wires_left" if side < 0 else "wires_right")
            for box in boxes:
                px, py = (box[2] if side < 0 else box[0]), (box[1] + box[3]) / 2
                bend = cx + side * R * 1.5
                a = math.atan2(py - cy, bend - cx)
                ex, ey = cx + R * 1.22 * math.cos(a), cy + R * 1.22 * math.sin(a)
                self.c.create_line(px, py, bend, py, ex, ey, fill=LINE, tags=wires)
                for x, y in ((px, py), (bend, py)):
                    self.c.create_rectangle(x - 3, y - 3, x + 3, y + 3, fill=theme.ACCENT, width=0, tags=wires)

    def _static_mini(self, w: int, h: int) -> None:
        self.beetle = None  # the canvas was cleared
        S, parts, top = "static", self._mini_parts(), self._mini_top("plate")
        stack = parts["stack"]
        for y in range(1, stack, LEAF):  # the farthest one first; the plate covers their lower parts
            inset = 8 * (stack - y + 1) // LEAF
            self.c.create_rectangle(inset, y, w - 14 - inset, stack + 2, fill=SURFACE, outline=BADGE_LINE, tags=S)
        self._mini_panel(w, top + 1, h - 2)
        ring = top + self._ring()
        self.c.create_rectangle(12, ring, 116, ring + 104, fill=PANEL, width=0, tags=(S, "home"))  # a click between the ring's parts
        self._bind_once("home", self._open_home)
        self._text(w - 20, top + 4, "⤢", 11, DIM, "ne", tag=(S, "expand"))
        self._clickable("expand", self.toggle_mini)
        if parts["tasks"] or parts["ask"]:
            self._mini_panel(w, 1, self._mini_top("question") - 6)
        if parts["ask"]:
            from . import hud_pages

            y, right = self._mini_top("ask"), w - 78
            self.c.create_rectangle(14, y, right, y + 36, fill=SURFACE, outline=LINE, tags=S)
            self.c.create_window(26, y + 18, window=self.entry, anchor="w", width=right - 36, tags=S)
            # with nothing typed it does nothing: Enter in an empty box would allow what Toby asks
            hud_pages.button(self, w - 14, y + 18, "ASK", lambda: self.entry.get().strip() and self._on_enter(), width=56, height=36, layer=S)

    def _mini_panel(self, w: int, y1: int, y2: int) -> None:
        """The page's glass panel, without a title."""
        k, x2 = 16, w - 2
        self.c.create_polygon(1, y1, x2 - k, y1, x2, y1 + k, x2, y2, 1 + k, y2, 1, y2 - k, fill=PANEL, outline=LINE, tags="static")
        self.c.create_line(1, y1 + 15, 1, y1, 16, y1, fill=theme.ACCENT, tags="static")
        self.c.create_line(x2 - 15, y2, x2, y2, x2, y2 - 15, fill=theme.ACCENT, tags="static")

    def _draw_buddy(self, t: float, top: int) -> None:
        """The beetle inside a small core ring. Amber: it needs you, or something went wrong."""
        move = self.buddy_move
        color, lead = AMBER if move in ("asking", "worried") else theme.ACCENT, int(self.phase * 2) % 12
        for i in range(12):
            self.c.create_arc(17, top + 5, 111, top + 99, start=87 - i * 30, extent=-24, style="arc", width=5,
                              outline=color if i in (lead, (lead + 6) % 12) else blend(BG, color, 0.3), tags=("live", "home"))
        rows = bug.still(move, self.level) if self.still else bug.frame(move, t, self.level)
        if (top, rows) == self.beetle:
            return
        self.beetle = top, rows
        self.c.delete("beetle")
        for y, row in enumerate(rows):
            for same in re.finditer(r"([^.])\1*", row):  # neighbours of one color are one rectangle
                self.c.create_rectangle(37 + same.start() * 3, top + 26 + y * 3, 37 + same.end() * 3, top + 29 + y * 3,
                                        fill=bug.PALETTE[same[1]], width=0, tags=("beetle", "home"))

    def _buddy_lines(self, w: int, top: int, covered: bool) -> None:
        """Beside the beetle: what it's doing, how much there is to do, what's next, and the mic."""
        from . import hud_pages

        x, width = 130, w - 130 - 18
        doing = hud_pages.wrapped(self, shield.words(self.cfg)[1] if covered else " ".join(self._doing().split()), 13, width - 14)
        big, small = self._line_height(13), self._line_height(11)
        y = top + (self._plate() - big * min(2, len(doing)) - 3 * small) // 2  # all of it in the middle, beside the ring
        for n, line in enumerate(doing[:2]):
            more = n == 1 and len(doing) > 2
            self._text(x, y, self.fit(line + "…", 13, width - 14) if more else line, 13, theme.TITLE, tag=("live", "home"))
            y += big
        text, color = self._counts()
        self._text(x, y, self.fit(text, 11, width), 11, color, tag=("live", "home"))
        self._text(x, y + small, "" if covered else self.fit(self._next_up(), 11, width), 11, DIM, tag=("live", "next"))
        self._bind_once("next", lambda: self.open_page("schedule"))
        text, color, _ = self._mic()
        y += 2 * small
        self.c.create_oval(x + 1, y + small // 2 - 4, x + 9, y + small // 2 + 4, fill=DIM if color == DIM else MINT, width=0, tags=("live", "mic"))
        self._text(x + 18, y, self.fit(text, 11, width - 18), 11, DIM, tag=("live", "mic"))
        self._bind_once("mic", self._mic_click)

    def _live_mini(self, w: int, h: int, t: float, dt_s: float) -> None:
        self._mini_geometry()
        window = int(self.win.frame(), 16)
        if window != self.calm:
            winapi.leave_keyboard(window)
            self.calm = window
        self.phase += dt_s * MOODS.get(self.mood, MOODS["idle"])
        ov, parts, covered, top = self.ov, self._mini_parts(), shield.on(self.cfg), self._mini_top("plate")
        self._draw_buddy(t, top + self._ring())
        self._buddy_lines(w, top, covered)
        x = w - 36
        for tag, text, color, action in self._switches():
            item = self._text(x, top + 11, spaced(text.upper()), 6, color, "ne", font=self.mono, tag=("live", tag))
            self._bind_once(tag, action)
            x = self.c.bbox(item)[0] - 10
        if self.cfg.get("rewind") and not private.on():
            self._text(x, top + 11, spaced("●  REWIND ON"), 6, AMBER, "ne", font=self.mono)
        strip = self.strip()
        if covered:
            y = self._mini_top("strip")
            self._text(18, y + 8, self.fit(self._hidden_note(), 9, w - 36), 9, AMBER if ov and ov.pending_confirm else DIM)
            self._text(18, y + 30, self.fit(strip[0], 10, w - 36), 10, TEXT)
            self._strip_buttons(strip[1], w - 18, y + 65)
            return
        if parts["tasks"]:
            self._mini_rows(w, t)
        if parts["question"]:
            from . import hud_pages

            y = self._mini_top("question") + 4
            shown = next((e for e in ov.confirm_waiting if e.get("shown")), None)
            question = hud_pages.question_text(shown) if shown else "Allow this?"
            self.c.create_rectangle(1, y - 3, w - 2, y + 54, fill=blend(PANEL, AMBER, 0.08), outline=AMBER, tags="live")
            self._text(16, y + 1, self.fit(question, 11, w - 32), 11, AMBER, tag=("live", "home"))
            hud_pages.button(self, w - 14, y + 38, "REVIEW" if shown and self.unread(shown) else "APPROVE", self.approve,
                             width=90)
            hud_pages.button(self, w - 112, y + 38, "DENY", lambda: ov._answer_confirm(False), primary=False,
                             width=70)
            if self.win.tk.call("focus"):  # only when the keys go to Toby
                self._text(16, y + 38, "Enter / Esc", 9, DIM, "w")
        if strip and parts["strip"]:
            y = self._mini_top("strip") + 4
            lines, high = self._strip_lines(), self._line_height(11)
            more = high * (len(lines) - 1)
            self.c.create_rectangle(1, y - 3, w - 2, y + 54 + more, fill=SURFACE, outline=LINE, tags="live")
            for n, line in enumerate(lines):
                self._text(16, y + 1 + n * high, self.fit(line, 11, w - 32), 11, TEXT)
            self._strip_buttons(strip[1], w - 14, y + 39 + more)

    def _mini_rows(self, w: int, t: float) -> None:
        """The details: each task with the step it's at, and what you can do with it."""
        from . import hud_pages

        y, rows, high = 8, self._mini_tasks(), self._mini_row()
        if not rows:
            last = self.feed_rows()[-1:] if self.ov else []
            text = last[0][2].replace("\n", " ") if last else "Nothing running. Type below or hold the hotkey."
            self._text(16, y + high // 2, self.fit(text, 10, w - 40), 10, DIM, "w")
        wide = self.measure(spaced("RESUME"), 8, self.font) + 18
        for n, task in enumerate(rows):
            if n:
                self.c.create_line(14, y, w - 16, y, fill=LINE, tags="live")
            labels = len(hud_pages.task_buttons(task))
            left = w - 14 - labels * (wide + 8)
            hud_pages.steer_buttons(self, task, left + 8, y + high // 2 - 14, w - 14, y + high // 2 + 14, "mini")
            self._text(16, y + 4, self.fit(task.text, 11, left - 20), 11, TEXT, tag=("live", "home"))
            said, low = spaced(f"{task_word(task)} {hud_pages.at_step(task)}".strip()), y + 4 + self._line_height(11)
            state = self._text(16, low + 2, said, 8, STATUS_COLOR.get(task.status, theme.ACCENT), font=self.font)
            x = self.c.bbox(state)[2] + 10
            if x + 40 < left:
                self._text(x, low, self.fit(task_detail(task), 9, left - x - 4), 9, DIM, tag=("live", "home"))
            y += high
        more = len(self._recent_tasks()) - len(rows)
        if more > 0:
            self._text(16, y - 2, f"and {more} more", 9, theme.ACCENT, tag=("live", "more_tasks"))
            self._bind_once("more_tasks", lambda: self.open_page("tasks"))

    def _hidden_note(self) -> str:
        return ("I need your OK. Press SHOW ANYWAY to read it first." if self.ov and self.ov.pending_confirm else
                shield.words(self.cfg)[1])

    def _switches(self) -> list[tuple[str, str, str, object]]:
        """(tag, words, color, what a click does): private mode always, presenting only while it's on."""
        ov = self.ov
        if not ov:
            return []
        words, color = ("● Private: end", AMBER) if private.on() else ("Go private", DIM)
        out = [("chip_private", words, color, lambda: ov.set_private(not private.on()))]
        return out + [("chip_presenting", "● Presenting: end", AMBER, lambda: ov.set_presenting(False))] * bool(self.cfg.get("presenting"))

    def _cover(self, box) -> None:
        x1, y1, x2, y2 = box
        self.c.create_rectangle(x1, y1, x2, y2, fill=PANEL, outline=LINE, tags="live")
        self._text((x1 + x2) / 2, (y1 + y2) / 2, self._hidden_note(), 13, TEXT, "center")

    # ------------------------------------------------------------------ the strip --

    def strip(self) -> tuple[str, list] | None:
        """What Toby offers right now without being asked: (text, [(button, action)])."""
        drive = driving.shown()
        if drive:
            if drive.handed:
                return f"You're driving: {drive.yours}", [("GO ON", driving.go_on), ("STOP", driving.stop)]
            if drive.yours:
                return f"Toby waits: {drive.yours}", [("STOP", driving.stop)]
            step = "" if shield.on(self.cfg) else f": {drive.step or drive.what}"  # it can name people and quote you
            return f"Toby is driving{step} (Esc stops it)", [("STOP", driving.stop)]
        rec = showme.recording()
        if rec:
            return f"Recording steps: {showme.progress(rec)}", [("STOP", showme.stop)]
        notes = minutes.current()
        if notes:
            return f"Taking notes, microphone on: {minutes.progress(notes)}", [("STOP", minutes.stop)]
        if shield.on(self.cfg):
            return shield.words(self.cfg)[0], [("SHOW ANYWAY", lambda: shield.show_anyway(self.cfg))]
        nudge = buddy.current() if self.ov else None
        if nudge:
            yes = [(nudge.button[0].upper(), lambda: self.ov._accept_nudge(nudge))] if nudge.button else []
            no = [(nudge.no.upper(), lambda: self.ov._answer_nudge(nudge, False))] if nudge.no else []
            return nudge.text, yes + no + [("NEVER", lambda: self.ov._answer_nudge(nudge, True))]
        change = buddy.just_changed() if self.ov else None
        if change:
            action_id, what = change
            return what[:1].upper() + what[1:], [("UNDO", lambda: self.ov._undo(action_id))]
        for key, card in self.cards.items():
            if card.kind == "alert" and not card.gone and key not in self.hushed:
                return f"{card.title}. {card.lines[0]}", [("NOT NOW", lambda key=key: self.hushed.add(key))]
        session = focus.current()
        if session:
            return f"Focus: {countdown(focus.left(session))} until your break", [("STOP", focus.stop)]
        working = work.current() if self.ov else None
        if working:
            return f"Working on {working.name}" + (f": {working.goal}" if working.goal else ""), \
                [("DONE", lambda: self.ov._submit("stop working"))]
        return None

    def _strip_lines(self) -> list[str]:
        """The strip's text in the small Toby. What he says himself is shown whole, up to three lines."""
        from . import hud_pages

        text, nudge = self.strip()[0], buddy.current()
        if not nudge or nudge.text != text:
            return [text]
        lines = hud_pages.wrapped(self, text, 11, theme.MINI_W - 32)
        return lines[:2] + [" ".join(lines[2:])] if len(lines) > 3 else lines

    def _strip_click(self, label: str) -> None:
        strip = self.strip()
        action = dict(strip[1]).get(label) if strip else None
        if action:
            action()

    def _strip_buttons(self, buttons: list, x2: float, y: float, key: str = "strip", click=None) -> float:
        """Small chamfered buttons, right to left. Returns the left edge."""
        click = click or self._strip_click
        for label, _ in reversed(buttons):
            tag, x1 = f"{key}_{label}", x2 - self.measure(spaced(label), 7, self.font) - 24
            self.c.create_polygon(x1, y - 10, x2 - 6, y - 10, x2, y - 4, x2, y + 10, x1 + 6, y + 10, x1, y + 4,
                                  fill=PANEL, outline=theme.ACCENT, tags=("live", tag))
            self._text((x1 + x2) / 2, y, spaced(label), 7, TEXT, "center", font=self.font, tag=("live", tag))
            self._bind_once(tag, lambda label=label: click(label))
            x2 = x1 - 8
        return x2

    def _draw_strip(self, L: dict, strip: tuple[str, list]) -> None:
        """What Toby offers: in place of the greeting, or on the other pages in the gap under the header."""
        from .hud_pages import button

        rem, main = L["rem"], self.page == "overview"
        size, side = self.px(1 if main else 0.8), rem * 0.9
        words = [self.measure(spaced(label), self.px(0.76), self.font) + rem * 1.4 for label, _ in strip[1]]
        room = L["bottom"][2] - L["bottom"][0] - sum(words) - len(words) * rem * 0.5 - side * 2
        text = self.fit(strip[0], size, room * (1.8 if main else 1))  # two lines at most
        half = min(room, self.measure(text, size) + 2) / 2 + (L["bottom"][2] - L["bottom"][0] - room) / 2
        y, high = (L["y0"] + rem * 1.95, rem * 3.9) if main else ((L["head"] + L["y0"]) / 2, L["y0"] - L["head"] - 4)
        x1, x2 = L["cx"] - half, L["cx"] + half
        self.c.create_rectangle(x1, y - high / 2, x2, y + high / 2, fill=SURFACE, outline=AMBER, tags="live")
        self.c.itemconfigure(self._text(x1 + side, y, text, size, TEXT, "w"), width=room if main else 0)
        x2 -= side * (1 if main else 0.2)
        for n, ((label, _), width) in reversed(list(enumerate(zip(strip[1], words)))):
            button(self, x2, y, label, lambda label=label: self._strip_click(label), primary=not n and len(words) > 1, width=width,
                   height=30 if main else high - 4, tag=f"strip_{label}")
            x2 -= width + rem * 0.5

    def _centered(self, y, parts, size, font=None) -> None:
        """Several differently colored pieces on one line, centered as a whole; y is the line's middle."""
        x = self.size[0] / 2 - sum(self.measure(text, size, font) for text, _ in parts) / 2
        for text, color in parts:
            self._text(x, y, text, size, color, "w", font=font)
            x += self.measure(text, size, font)

    def _chips(self, L: dict, status: str) -> None:
        """The header: what Toby does, the tabs, and next to the time: is the mic open, does anything wait for your OK?"""
        ov, rem, pad = self.ov, L["rem"], L["rem"] * 0.7
        size, y = self.px(1), (L["frame"][1] + L["head"]) / 2
        mic, need, listening = "", 0, bool(ov and (ov.wake or ov.recorder.recording or ov.dictating))  # the mic is open: always say so
        if ov:
            mic = "Mic on" if listening else "Mic ready" if self.cfg.get("voice_input", True) and not private.on() else "Mic off"
            need = sum("early" not in e for e in ov.confirm_waiting) or int(bool(ov.pending_confirm))
        phrase = f": “{ov.wake.phrase}”" if ov and ov.wake else ""
        needs = f"{need} need{'s' * (need == 1)} you" if need else ""
        switches = self._switches()
        also = "".join(text for _, text, _, _ in switches)

        def wide(words: str, dot: float = 0) -> float:
            return self.measure(words, size) + 2 * pad + dot if words else 0

        dot = 8 + rem * 0.45
        if self.header is None or self.header[0] != (status, mic, phrase, needs, also):  # only when the words change
            left = self.status_x + self.measure(status, size) + rem
            for extra, write, room in ((phrase, spaced, 1.36), ("", spaced, 1.36), ("", str, 0.84), ("", str, 0.4)):
                right = self.chips_x - wide(mic + extra, dot) - wide(needs) - rem * (0.6 if needs else 0) - rem \
                    - sum(wide(text) + rem * 0.6 for _, text, _, _ in switches)
                tabs = sum(self.measure(write(t), self.px(0.74), self.font) for _, t in PAGE_TITLES) + rem * room * len(PAGE_TITLES)
                if right - tabs >= left:
                    break
            self.header = (status, mic, phrase, needs, also), mic + extra, right - tabs
            self._tabs(right, L["frame"][1], L["head"], write, rem * room)
        _, words, end = self.header
        self._text(self.status_x, y, self.fit(status, size, end - self.status_x - rem / 2), size, TEXT, "w")
        x2 = self.chips_x
        for text, color, tag in ((words, theme.ACCENT if listening else LINE, "chip_mic"), (needs, AMBER, "chip_need"),
                                 *((text, color if color == AMBER else LINE, tag) for tag, text, color, _ in switches)):
            if not text:
                continue
            x1 = x2 - wide(text, dot if tag == "chip_mic" else 0)
            self.c.create_rectangle(x1, y - 15, x2, y + 15, fill=BG, outline=color, tags=("live", tag))
            self._text(x2 - pad, y, text, size, AMBER if color == AMBER else TEXT, "e", tag=("live", tag))
            if tag == "chip_mic":  # a full dot: the mic is open
                self.c.create_oval(x1 + pad, y - 4, x1 + pad + 8, y + 4, fill=MINT if listening else BG,
                                   outline=MINT if listening else DIM, tags=("live", tag))
            x2 = x1 - rem * 0.6
        if ov:
            self._bind_once("chip_mic", lambda: ov._toggle_voice_input(redraw=False))
            self._bind_once("chip_need", lambda: self.set_page("approvals"))
        for tag, _, _, action in switches:
            self._bind_once(tag, action)

    def status(self, all_tasks: list) -> str:
        """The one line next to Toby's name."""
        if not self.ov:
            return "Asleep"
        many = {s: sum(x.status == s for x in all_tasks) for s in ("running", "queued", "paused")}
        return " · ".join(f"{n} {s}" for s, n in many.items() if n) or \
            ("Waiting for you" if any(x.status == "waiting" for x in all_tasks) else "Ready")

    def _live(self, w: int, h: int, t: float, dt_s: float) -> None:
        L, d = self._layout(w, h), self.data
        _, fy1, fx2, fy2 = L["frame"]
        now = dt.datetime.now()
        mid = (fy1 + L["head"]) / 2
        rem = L["rem"]
        self._text(fx2 - int(rem * 1.5), mid, now.strftime("%H:%M"), self.px(1.3), theme.TITLE, "e", font=self.mono)
        self._text(w * 0.41, fy2 - 14, spaced(now.strftime("%a %d %b %Y").upper()), self.px(0.68), DIM, "center", font=self.font)
        all_tasks = list(self.ov.runner.tasks) if self.ov else []
        running = [x for x in all_tasks if x.status == "running"]
        waiting = [x for x in all_tasks if x.status == "waiting"]
        queued = [x for x in all_tasks if x.status in ("queued", "paused") and not x.holds_slot]
        done = [x for x in all_tasks if x.status == "done"]
        busy = len(running) + len(waiting)
        self._chips(L, self.status(all_tasks))
        strip = self.strip()
        if strip and self.page != "overview":
            self._draw_strip(L, strip)
        if self.cfg.get("rewind") and not private.on():  # always in sight while it's recording
            y, x = L["frame"][3] - 14, w * 0.46
            for label, color, action in (("●  REWIND ON", AMBER, None), ("PAUSE", theme.ACCENT, "_set_rewind"),
                                         ("WIPE", theme.ACCENT, "_wipe_rewind")):
                tag = f"rewind_{label[-5:].strip()}"
                item = self._text(x, y, spaced(label), 7, color, "w", font=self.mono, tag=("live", tag))
                x = self.c.bbox(item)[2] + 18
                if self.ov and action:
                    self._bind_once(tag, lambda do=action: getattr(self.ov, do)(*[False] * (do == "_set_rewind")))
        covered = shield.on(self.cfg)
        if covered and self.page != "overview":
            self._cover((w * 0.3, h * 0.45, w * 0.7, h * 0.45 + 90))
            return
        if self.page != "overview":
            from . import hud_pages

            hud_pages.LIVE[self.page](self, t)
            return

        name = config.user_name(self.cfg) or "there"
        late = voice.late(self.cfg)
        part = "night" if late else "morning" if now.hour < 12 else "afternoon" if now.hour < 17 else "evening"
        summary = (f"{len(running)} running, {len(queued)} queued, {len(done)} done today. " if all_tasks
                   else f"I speak softly until {voice.QUIET_END}. Reminders you set still work. " if late
                   else "All quiet. Ask me anything, or give me a few things at once. ")
        parts = [(summary, TEXT)] + ([(f"{len(waiting)} need{'s' * (len(waiting) == 1)} your OK.", AMBER)]
                                     if waiting else [])
        if strip:
            self._draw_strip(L, strip)
        else:
            self._centered(L["y0"] + rem * 1.2, [(f"Good {part}, ", TEXT), (f"{name}.", theme.ACCENT)], self.px(2.1), self.light)
            self._centered(L["y0"] + rem * 3.3, parts, self.px(1))

        self._task_cards(L, [] if covered else all_tasks)
        self.core_now = L, busy, len(waiting)
        self.c.alone(lambda: self._core(L, t, dt_s, busy, len(waiting)))
        lb, rb = L["left"], L["right"]
        self._limits(lb[0])
        self._pulse(lb[2], d)
        self._tokens(rb[0])
        if covered:
            for box in (lb[1], rb[1], rb[2]):
                self._text(*self._inside(box)[:2], shield.words(self.cfg)[1], self.px(1), DIM)
            self._text(*self._inside(L["bottom"])[:2], self._hidden_note(), self.px(1),
                       AMBER if self.ov and self.ov.pending_confirm else DIM)
            return
        around = (L["cx"] - L["R"] * 1.6, L["cx"] + L["R"] * 1.6) if self.carded else (lb[0][2], rb[0][0])
        self._while_away((around[0], L["top"], around[1]))  # between the task cards
        self._timers(lb[1])
        self._roster(rb[1], all_tasks)
        self._activity(rb[2])
        self._ask(L["bottom"], queued)

    def _core(self, L, t, dt_s, busy, need) -> None:
        """The heart: a segmented ring around a glowing well, showing how busy Toby is."""
        cx, cy, R = L["cx"], L["cy"], L["R"]
        mood = self.mood
        if mood in ("idle", "sleeping"):
            mood = "working" if busy else "sleeping" if voice.late(self.cfg) else mood
        self.phase += dt_s * MOODS.get(mood, MOODS["idle"])
        ph = self.phase

        def box(r):
            return cx - r, cy - r, cx + r, cy + r

        lead = int(ph * 1.5) % 12  # two bright blocks travel around the ring
        for i in range(12):
            bright = i in (lead, (lead + 6) % 12)
            self.c.create_arc(*box(R * 0.9), start=90 - i * 30 - 3, extent=-24, style="arc", width=int(R * 0.13),
                              outline=blend(theme.ACCENT, "#ffffff", 0.5) if bright else blend(BG, theme.ACCENT, 0.3),
                              tags="live")
        for i in range(2):
            self.c.create_arc(*box(R * 0.73), start=-ph * 40 + i * 180, extent=110, style="arc", width=3,
                              outline=theme.ACCENT, tags="live")
        for i in range(36):
            self.c.create_arc(*box(R * 0.63), start=ph * 18 + i * 10, extent=5, style="arc", width=4,
                              outline=blend(BG, theme.ACCENT, 0.85), tags="live")
        glow = 0.5 + 0.5 * math.sin(t * (3 if busy else 1.2))
        for k, a in ((0.55, 0.1), (0.51, 0.2), (0.48, 0.32)):
            self.c.create_oval(*box(R * k), fill=blend(BG, theme.ACCENT, a * (0.6 + 0.4 * glow)), width=0, tags="live")
        self.c.create_oval(*box(R * 0.45), fill="#060d12", outline=blend(BG, theme.ACCENT, 0.9), width=2, tags="live")
        if self.level:  # your voice swells a ring inside
            self.c.create_oval(*box(R * (0.2 + 0.2 * self.level)), outline=theme.ACCENT, width=2 + 3 * self.level,
                               tags="live")
        self.core_at = (cx, cy, R)
        mx, my = self.mouse
        hover = math.hypot(mx - cx, my - cy) < R * 0.5
        if hover:  # a sight on the core: it can be clicked
            for a, b in (((cx - R * 1.25, cy), (cx + R * 1.25, cy)), ((cx, cy - R * 1.25), (cx, cy + R * 1.25))):
                self.c.create_line(*a, *b, fill=blend(BG, theme.ACCENT, 0.35), tags="live")
        self._orbit(cx, cy, R, t)
        since = time.time() - self.roll
        ok, total = self.roll_result
        if since < 3.5:  # roll call: a sonar sweep while the parts answer one by one
            p = min(1.0, since / 1.2)
            r = R * (0.45 + 0.85 * p)
            if not self.still:
                self.c.create_oval(*box(r), outline=blend(BG, theme.ACCENT, 1 - p), width=3, tags="live")
            top = "ROLL CALL" if since < 1.6 else "ANSWERED"
            value = f"{min(ok, int(since / 1.4 * ok))} / {total}" if since < 1.6 else f"{ok} / {total}"
        else:
            top = "ROLL CALL" if hover else "TASK LOAD"
            value = f"{busy} / {tasks.MAX_PARALLEL}"
        small = -max(10, round(R * 0.07))
        self._text(cx, cy - R * 0.2, spaced(top), small, theme.ACCENT if hover or since < 3.5 else DIM, "center",
                   font=self.font)
        self._text(cx, cy + R * 0.02, value.replace(" ", ""), -max(18, round(R * 0.19)), theme.TITLE, "center",
                   font=self.mono)
        self._text(cx, cy + R * 0.22, spaced("NEEDS YOU" if need else MOOD_WORD.get(mood, "READY")), small,
                   AMBER if need or mood == "error" else theme.ACCENT, "center", font=self.font)

    def _task_cards(self, L: dict, all_tasks: list) -> None:
        """A card beside the core for each task that has started, until a moment after it ends."""
        now, slots = time.time(), self.card_slots
        had = set(self.card_slots)
        show = {x.id: x for x in all_tasks if x.holds_slot or (x.started and now - x.finished < TASK_SECONDS)}
        for gone in slots.keys() - show.keys():
            del slots[gone]
        for task in sorted(show.values(), key=lambda x: not x.working):
            if task.id not in slots:  # a card keeps its place, so none jumps to the other side
                free = {0, 1, 2} - set(slots.values())
                spare = [i for i in slots if not show[i].working] if task.working else []
                if free or spare:
                    slots[task.id] = min(free) if free else slots.pop(spare[0])
        if had != set(slots):
            self.card_new = now
        places = self.card_places(L, slots.values())
        self.carded = bool(places)
        if self.card_screen != (L["cx"], L["cy"]):  # another screen size: they're in place at once
            self.card_screen, self.card_y = (L["cx"], L["cy"]), {}
        for side, n in (("left", 0), ("right", 1)):  # the card's own line takes over from the panels' lines
            self.c.itemconfigure(f"wires_{side}", state="hidden" if any(s % 2 == n for s in places) else "normal")
        for key in self.card_y.keys() - slots.keys():
            del self.card_y[key]
        step, self.card_time = 1 if self.still else 1 - 0.75 ** ((now - self.card_time) / 0.033), now  # by the clock: just as fast on a busy PC
        for key, slot in slots.items() if places else ():
            x1, y1, x2, y2 = places[slot]
            y = self.card_y.get(key, y1)
            y = self.card_y[key] = y + (y1 - y) * step  # glides when another card comes or goes
            task = show[key]
            left = TASK_SECONDS - (now - task.finished) if not task.active else 1
            self.c.flush()
            self._task_card(L, task, (x1, y, x2, y + y2 - y1), 1.0 if self.still else min(1.0, (now - task.started) / 0.35, left / 0.6))

    def _task_card(self, L: dict, task, box, k: float) -> None:
        """k: how far it has faded in, 0 to 1."""
        x1, y1, x2, y2 = box
        cx, cy, R, mid, cut = L["cx"], L["cy"], L["R"] * 1.22, (y1 + y2) / 2, 16
        color = STATUS_COLOR.get(task.status, theme.ACCENT)
        edge = blend(BG, color if task.status in ("waiting", "paused", "failed") else BADGE_LINE, k)
        start, turn = (x2, x2 + 9) if x2 < cx else (x1, x1 - 9)  # its line: straight out, then to the core's ring
        a, tie = math.atan2(mid - cy, turn - cx), ("live", f"tie:{task.id}")
        ex, ey = cx + R * math.cos(a), cy + R * math.sin(a)
        self.c.create_line(start, mid, turn, mid, ex, ey, fill=blend(BG, color, 0.55 * k), tags=tie)
        dots = [(start, mid, 3), (ex, ey, 2)]
        if task.status == "running" and not self.still:  # a spark runs from the core to its card
            p = time.time() * 0.8 % 1
            dots.append((ex + (turn - ex) * p, ey + (mid - ey) * p, 2))
        for x, y, r in dots:
            self.c.create_rectangle(x - r, y - r, x + r, y + r, fill=blend(BG, color, k), width=0, tags=tie)
        self.c.create_polygon(x1, y1, x2 - cut, y1, x2, y1 + cut, x2, y2, x1 + cut, y2, x1, y2 - cut,
                              fill=blend(BG, PANEL, k), outline=edge, tags="live")
        for x, y, d in ((x1, y1, 14), (x2, y2, -14)):  # the bright corners every panel has
            self.c.create_line(x, y + d, x, y, x + d, y, fill=blend(BG, color if color != DIM else BADGE_LINE, k), tags="live")
        from . import hud_pages

        rem = L["rem"]
        x1, x2, y = x1 + 0.7 * rem, x2 - 0.7 * rem, y1 + 1.2 * rem
        name = hud_pages.wrapped(self, " ".join(task.text.split()), self.px(1), x2 - x1)
        for n, line in enumerate(name[:2]):
            more = n == 1 and len(name) > 2
            self._text(x1, y, self.fit(line + "…", self.px(1), x2 - x1) if more else line, self.px(1), blend(BG, theme.TITLE, k), "w")
            y += 1.2 * rem
        hud_pages.live_steps(self, task, x1, y - 0.35 * rem, x2, y2 - 0.65 * rem, k)

    def _while_away(self, place) -> None:
        """What happened while you were away, under the greeting, until you close it or an hour later."""
        r = away.report
        if not r or time.time() - r.back > 3600:
            return
        left, y, right = place
        x1, x2 = left + (right - left) * 0.12, right - (right - left) * 0.12
        rows, rem = r.lines[:6], self._layout(*self.size[:2])["rem"]
        side, row, first, size = rem * 0.95, rem * 1.6, y + rem * 3, self.px(1)
        bottom = first + row * (len(rows) + (len(r.lines) > 6) - 0.5) + rem * 0.5
        self.c.create_rectangle(x1, y, x2, bottom, fill=SURFACE, outline=theme.ACCENT, tags="live")
        close = self._text(x2 - side, y + rem * 1.3, "×", self.px(1.3), DIM, "e", tag=("live", "away_x"))
        title = spaced(f"WHILE YOU WERE AWAY  ·  {ago(r.back - r.since).upper()}")
        self._text(x1 + side, y + rem * 1.3, self.fit(title, self.px(0.76), self.c.bbox(close)[0] - x1 - side * 2, self.font),
                   self.px(0.76), theme.ACCENT, "w", font=self.font)
        self._bind_once("away_x", lambda: setattr(away, "report", None))
        for n, (kind, what) in enumerate(rows):
            color = {"Needs your OK": AMBER, "Didn't work": RED, "Done, but not confirmed": AMBER, "Partly done": AMBER}.get(kind, MINT)
            end = self.c.bbox(self._text(x1 + side, first + row * n, kind, size, color, "w"))[2] + rem * 0.6
            self._text(end, first + row * n, self.fit(what, size, x2 - side - end), size, TEXT, "w")
        if len(r.lines) > 6:
            self._text(x1 + side, first + row * len(rows), f"and {len(r.lines) - 6} more on the Tasks page", size, DIM, "w")

    def _inside(self, box) -> tuple[float, float, float, float, float]:
        """A panel's room under its title, inside the page's margins, and the page's base size."""
        rem = self._layout(*self.size[:2])["rem"]
        return box[0] + rem * 0.95, box[1] + rem * 2.45, box[2] - rem * 0.95, box[3] - rem * 0.75, rem

    def _meter(self, x1, y, x2, name: str, frac: float, value: str, note: str, color: str) -> None:
        """One row with its bar: the name on the left, the value and a quiet note on the right. 1.3 rem + 7 high."""
        rem = self._layout(*self.size[:2])["rem"]
        mid = y + rem * 0.55
        self._text(x1, mid, spaced(name), self.px(0.76), TEXT, "w", font=self.font)
        if note:
            x = self.c.bbox(self._text(x2, mid, note, self.px(1), DIM, "e"))[0] - rem * 0.6
        else:
            x = x2
        self._text(x, mid, value, self.px(0.88), color, "e", font=self.mono)
        self._segments(x1, y + rem * 1.3, x2, frac, color)

    def _limits(self, box) -> None:
        from . import memory

        budget = int(self.cfg.get("daily_token_budget", 150_000))
        audio = float(self.cfg.get("daily_audio_minutes", 30)) * 60
        rows = [("GROQ AI", self.usage.get("tokens", 0) / budget if budget else 0.0,
                 f"resets {until_midnight()}"),
                ("VOICE", self.usage.get("audio_seconds", 0.0) / audio if audio else 0.0,
                 f"resets {until_midnight()}"),
                ("MEMORY", self.facts / memory.MAX_FACTS, f"{self.facts} saved")]
        high = max(r[1] for r in rows)
        self._badge(box, "OK" if high < 0.8 else "HIGH", theme.ACCENT if high < 0.8 else AMBER)
        x1, y, x2, bottom, rem = self._inside(box)
        row = rem * 1.3 + 7
        gap = (bottom - y - len(rows) * row) / (len(rows) + 1)
        for name, frac, note in rows:
            y += gap
            self._meter(x1, y, x2, name, frac, f"{frac * 100:.0f}%", note, AMBER if frac >= 0.8 else theme.ACCENT)
            y += row

    def _timers(self, box) -> None:
        x1, y, x2, bottom, rem = self._inside(box)
        now = time.time()
        timers = sorted((c for c in self.cards.values() if c.kind == "timer" and not c.gone), key=lambda c: c.ends)
        media = self.cards.get("media")
        self._badge(box, f"{len(timers)} RUNNING" if timers else "IDLE", theme.ACCENT if timers else DIM)
        nxt, more = rem * 4, rem * 1.5  # the next one's height, and a line for each one after it
        foot = rem * 2.7
        rest = timers[1:1 + max(0, int((bottom - y - nxt - foot - rem) / more))]
        gap = (bottom - y - nxt - len(rest) * more - foot) / 3
        y += gap
        self._text(x1, y + rem * 0.5, spaced("NEXT UP"), self.px(0.76), DIM, "w", font=self.font)
        self._text(x1, y + rem * 1.9, self.fit(timers[0].title if timers else "No timers running", self.px(1.25), x2 - x1),
                   self.px(1.25), theme.ACCENT if timers else DIM, "w")
        if timers:
            self._text(x1, y + rem * 3.35, f"{time.strftime('%H:%M', time.localtime(timers[0].ends))}  in {countdown(timers[0].ends - now)}",
                       self.px(0.88), TEXT, "w", font=self.mono)
        y += nxt
        for c in rest:
            left = self._text(x2, y + more / 2, countdown(c.ends - now), self.px(0.88), DIM, "e", font=self.mono)
            self._text(x1, y + more / 2, self.fit(c.title, self.px(1), self.c.bbox(left)[0] - x1 - rem), self.px(1), TEXT, "w")
            y += more
        y += gap
        playing = media and not media.gone
        self._text(x1, y + rem * 0.65, "Now playing" if playing else "Try it", self.px(1), theme.ACCENT if playing else DIM, "w")
        self._text(x1, y + rem * 2.05, self.fit("♪ " + media.lines[0] if playing else "Say “set a timer for 10 minutes”.", self.px(1), x2 - x1),
                   self.px(1), TEXT if playing else DIM, "w")

    def _pulse(self, box, d) -> None:
        x1, y, x2, bottom, rem = self._inside(box)
        problems = [c for c in self.cards.values() if c.kind == "alert" and not c.gone]
        self._badge(box, f"{len(problems)} ALERT{'S' * (len(problems) != 1)}" if problems else "ALL CLEAR",
                    AMBER if problems else theme.ACCENT)
        bat = f"{d['bat']:.0f}%" if d["bat"] is not None else "On AC power"
        rows = [("MEMORY", self.shown["mem"] / 100, f"{self.shown['mem']:.0f}%", True),
                ("DISK USED", d.get("disk", 0) / 100, f"{d.get('disk', 0):.0f}%", True),
                ("BATTERY", (d["bat"] or 100) / 100, bat, False)]
        down, unit = speed(d["down"])
        notes = [(c.title, AMBER) for c in problems[:2]] or [(f"Up for {duration(d['uptime'])}, {down} {unit} down", DIM)]
        big, row, note = rem * 2.1, rem * 1.3 + 7, rem * 1.35
        gap = max(0, (bottom - y - big - 3 * row - len(notes) * note) / 6)
        y += gap
        left = self.c.bbox(self._text(x1, y + big / 2, f"{self.shown['cpu']:.0f}", self.px(2.1), theme.TITLE, "w", font=self.mono))[2]
        left = self.c.bbox(self._text(left + rem * 0.6, y + big / 2, spaced("CPU %"), self.px(0.76), DIM, "w", font=self.font))[2]
        self._spark(left + rem * 0.7, y, x2, y + big, self.cpu_hist, 100)
        y += big + gap
        for name, frac, value, warn_high in rows:
            self._meter(x1, y, x2, name, frac, value, "", AMBER if warn_high and frac >= 0.9 else theme.ACCENT)
            y += row + gap
        for text, color in notes:
            self._text(x1, y + note / 2, self.fit(text, self.px(1), x2 - x1), self.px(1), color, "w")
            y += note

    def _tokens(self, box) -> None:
        x1, y, x2, bottom, rem = self._inside(box)
        used, budget = self.usage.get("tokens", 0), int(self.cfg.get("daily_token_budget", 150_000))
        online = ONLINE["ok"] if self.online is None else self.online
        if not config.api_key(self.cfg):
            self._badge(box, "NO KEY", AMBER)
        elif not online:
            self._badge(box, "OFFLINE", RED)
        else:
            ok = used < budget * 0.8
            self._badge(box, "UNDER BUDGET" if ok else "NEAR LIMIT", theme.ACCENT if ok else AMBER)
        big = self._text(x1, y + rem * 1.05, f"{used:,}", self.px(2.1), theme.TITLE, "w", font=self.mono)
        self._text(self.c.bbox(big)[2] + rem * 0.6, y + rem * 1.4, f"of {budget // 1000}K", self.px(1), DIM, "w")
        self._spark(x1, y + rem * 2.4, x2, bottom - rem * 3.1, self.token_hist or [0, 0],
                    max(max(self.token_hist, default=0), 1), fill_under=True)
        cols = [("CALLS", str(self.usage.get("calls", 0))),
                ("VOICE", f"{self.usage.get('audio_seconds', 0.0) / 60:.1f} min"),
                ("MODEL", str(self.cfg.get("model", "")).split("/")[-1])]
        for (name, value), at in zip(cols, (0, 0.28, 0.6)):  # a model's name needs the most room
            x = x1 + (x2 - x1) * at
            self._text(x, bottom - rem * 1.9, spaced(name), self.px(0.76), DIM, "w", font=self.font)
            self._text(x, bottom - rem * 0.65, self.fit(value, self.px(0.88), x2 - x, self.mono), self.px(0.88), TEXT, "w",
                       font=self.mono)

    def _roster(self, box, all_tasks) -> None:
        x1, y1, x2, y2 = box
        active = [x for x in all_tasks if x.holds_slot]
        order = active + sorted((x for x in all_tasks if x.status in ("queued", "paused") and not x.holds_slot),
                                 key=tasks.place) + \
            [x for x in reversed(all_tasks) if not x.active]
        self._badge(box, f"{sum(x.takes_slot for x in active)} / {tasks.MAX_PARALLEL} WORKING", theme.ACCENT)
        rem = -self.px(1)
        left, right, y, row = x1 + 0.95 * rem, x2 - 0.95 * rem, y1 + 2.6 * rem, 1.8 * rem
        if not all_tasks:
            note = self._text(left, y, "No tasks yet. Ask for a few things at once and they line up here: working, queued, then done.",
                              self.px(1), DIM)
            self.c.itemconfigure(note, width=right - left)
            return
        name = left + self.measure("#00", self.px(0.95), self.mono) + 0.5 * rem  # all names start at the same place
        room = int((y2 - 0.4 * rem - y) // row)
        for task in self._fitting(order, room):
            mid, edge = y + row / 2, right
            if task.active and x1 < self.mouse[0] < x2 and y <= self.mouse[1] < y + row:  # the row under the mouse: × stops it
                tag, edge = f"x_task:{task.id}", right - 1.2 * rem
                self.c.create_rectangle(x1 + 0.4 * rem, y, x2 - 0.4 * rem, y + row, fill=SURFACE, width=0, tags="live")
                self.c.create_rectangle(edge, y, x2 - 0.4 * rem, y + row, fill=SURFACE, width=0, tags=("live", tag))
                self._text(right, mid, "×", self.px(1.2), TEXT, "e", tag=("live", tag))
                self._bind_once(tag, lambda key=f"task:{task.id}": self.close_card(key))
            self._text(left, mid, f"#{task.id}", self.px(0.95), DIM, "w", font=self.mono)
            state = self._text(edge, mid, spaced(task_word(task)), self.px(0.68), STATUS_COLOR.get(task.status, theme.ACCENT), "e",
                               font=self.font)
            wide = self.c.bbox(state)[0] - 0.6 * rem - name
            self._text(name, mid, self.fit(task.text, self.px(1), wide), self.px(1), TEXT if task.active else DIM, "w")
            y += row
        self._and_more("roster", len(order), room, name, y + row / 2)

    @staticmethod
    def _fitting(items: list, room: int) -> list:
        """The first ones there are rows for. If they don't all fit, the last row is for _and_more."""
        return items if len(items) <= room else items[:max(0, room - 1)]

    def _and_more(self, where: str, count: int, room: int, x: float, y: float) -> None:
        """"and 3 more" in the last row, when a list doesn't fit; it opens the Tasks page."""
        if count > room:
            tag = f"more_{where}"
            self._text(x, y, f"and {count - max(0, room - 1)} more", self.px(0.92), theme.ACCENT, "w", tag=("live", tag))
            self._bind_once(tag, lambda: self.set_page("tasks"))

    def _activity(self, box) -> None:
        x1, y, x2, bottom, rem = self._inside(box)
        self._badge(box, "LIVE", theme.ACCENT)
        if not self.activity:
            note = self._text(x1, y, "What I do shows up here, as it happens.", self.px(1), DIM)
            self.c.itemconfigure(note, width=x2 - x1)
            return
        row = rem * 1.7
        words = x1 + rem * 3.1 + max(self.measure(spaced(tag), self.px(0.76), self.font) for _, tag, *_ in self.activity) + rem * 0.7
        for n, (when, tag, text, color, link) in enumerate(self.activity):
            if y + row > bottom:
                break
            mid, item_tag = y + row / 2, f"act_{when}_{n}"
            self._text(x1, mid, time.strftime("%H:%M", time.localtime(when)), self.px(0.88), DIM, "w", font=self.mono)
            self._text(x1 + rem * 3.1, mid, spaced(tag), self.px(0.76),
                       TAG_COLOR.get(tag, theme.ACCENT if color == TEXT else color), "w", font=self.font)
            self._text(words, mid, self.fit(text, self.px(1), x2 - words), self.px(1),
                       theme.ACCENT if link else DIM if color == DIM else TEXT, "w",
                       tag=("live", item_tag) if link else "live")
            if link:
                self._bind_once(item_tag, lambda p=link: self.open_link(p))
            y += row

    def _orbit(self, cx, cy, R, t) -> None:
        """Every task that has started circles the core with its number, like on its card and in the roster."""
        for task in [x for x in (self.ov.runner.tasks if self.ov else []) if x.holds_slot]:
            a = task.id * 2.4 + t * (0.22 if task.status == "running" else 0.06)
            x, y = cx + R * 1.04 * math.cos(a), cy - R * 1.04 * math.sin(a)
            color, tag = STATUS_COLOR.get(task.status, theme.ACCENT), ("live", f"mark:{task.id}")
            self.c.create_polygon(x, y - 6, x + 6, y, x, y + 6, x - 6, y, fill=BG, outline=color, tags=tag)
            self.c.create_line(x - 9, y, x + 9, y, fill=color, tags=tag)
            self.c.create_line(x, y - 9, x, y + 9, fill=color, tags=tag)
            if self.carded:  # its card says the rest
                item = self._text(x, y + 17, f"#{task.id}", self.px(0.55), theme.TITLE, "center", font=self.mono, tag=tag)
            else:
                side = 1 if math.cos(a) >= 0 else -1
                item = self._text(x + side * 12, y - 10, spaced(f"#{task.id} {task_word(task)}"), 6, theme.TITLE,
                                  "w" if side > 0 else "e", font=self.mono, tag=tag)
            x1, y1, x2, y2 = self.c.bbox(item)
            back = self.c.create_rectangle(x1 - 3, y1, x2 + 3, y2, fill=BG, outline=blend(BG, color, 0.6), tags=tag)
            self.c.tag_lower(back, item)

    def _ask(self, box, queued) -> None:
        x1, y1, x2, y2 = box
        ov = self.ov
        waiting = [e for e in (ov.confirm_waiting if ov else []) if "early" not in e]
        if ov and ov.pending_confirm and not any(e.get("shown") for e in waiting):  # asked outside confirm()
            waiting.insert(0, {"question": getattr(ov, "confirm_question", ""), "shown": True, "asked": time.time()})
        if waiting:
            self._question(box, waiting)
        elif ov:
            self._queue(box, t_now=time.time())
        else:
            self._text(x1 + 16, y1 + 56, "I'm asleep. Run  toby start  to talk to me.", 10, DIM)

    def _question(self, box, waiting: list) -> None:
        """What waits for your OK, in the Ask Toby panel: the first one with everything it will do, then the others."""
        from . import hud_pages

        L = self._layout(*self.size[:2])
        (x1, y1, x2, y2), rem, k = box, L["rem"], 16
        self.c.create_polygon(x1, y1, x2 - k, y1, x2, y1 + k, x2, y2, x1 + k, y2, x1, y2 - k, fill="", outline=AMBER, tags="live")
        x1, y, x2, bottom = x1 + rem * 0.95, y1 + rem * 2.45, x2 - rem * 0.95, y2 - rem * 1.15 - 40  # 40: the input
        self.c.create_rectangle(x1, y1 + rem * 0.7, x1 + rem * 12, y1 + rem * 2, fill=PANEL, width=0, tags="live")
        self._text(x1, y1 + rem * 1.32, spaced("WAITING ON YOU"), self.px(0.84), theme.TITLE, "w", font=self.font)
        waiting.sort(key=lambda e: not e.get("shown"))  # the one Enter/Esc answers goes first
        first, now, self.ask_rows = waiting[0], time.time(), []
        level = hud_pages.risk(first.get("tool", ""))[0]
        self._badge(box, f"HIGH RISK  ·  {len(waiting)} PENDING" if level == "HIGH" else f"{len(waiting)} PENDING", RED if level == "HIGH" else AMBER)
        if self.ask_seen[0] is not first:
            self.ask_seen = (first, now)
        plan, row = hud_pages.plan_of(self.ov, first), rem * 1.95
        for i, e in enumerate(waiting):
            if i and (plan or y + row > bottom):
                break
            text, top, left = hud_pages.question_text(e), y, x2
            if i:
                self.c.create_rectangle(x1, y, x2, y + row, fill=SURFACE, width=0, tags="live")
            else:  # first, because reading them to the end is what makes the yes possible
                under = y + self._ask_text(e, text, x1, y, x2 - rem * 13)
                if plan:
                    hud_pages.plan_list(self, plan, x1, under, x2, bottom, asking=True)
                else:
                    read, y = self.read, hud_pages._exactly(self, e, x1, under, x2, bottom)
                    if now - self.ask_seen[1] < 1:  # an Enter that was already on its way is no yes to this
                        self.read = read
            for label, ok in (("DENY", False), ("APPROVE", True)):
                tag, word = f"ask_{i}_{label}", spaced("REVIEW" if ok and self.unread(e) else label)
                right, left = left, left - self.measure(word, self.px(0.76), self.font) - rem * 1.7
                self.c.create_rectangle(left, top + 1, right, top + rem * 1.55, fill=theme.ACCENT if ok else PANEL,
                                        outline=theme.ACCENT if ok else BADGE_LINE, tags=("live", tag))
                self._text((left + right) / 2, top + rem * 0.8, word, self.px(0.76), BG if ok else TEXT, "center", font=self.font,
                           tag=("live", tag))
                self._bind_once(tag, lambda i=i, ok=ok: self._answer_row(i, ok))
                left -= rem * 0.4
            if i:
                self._text(x1 + rem * 0.5, y + row / 2, self.fit(text, self.px(1), left - x1 - rem), self.px(1), TEXT, "w")
                y += row + 3
            self.ask_rows.append((e, top, text))
        more = len(waiting) - len(self.ask_rows)
        if more:
            self._bind_once("open_queue", lambda: self.set_page("approvals"))
        if y + rem * 1.3 < bottom and not plan:
            hint = f"Waited {ago(now - first['asked'])}. Enter approves the first, Esc denies it."
            self._text(x1, bottom - rem * 0.6, hint, self.px(0.9), DIM, "w")
            if more:
                self._text(x2, bottom - rem * 0.6, f"{more} more in the queue", self.px(0.9), theme.ACCENT, "e", tag=("live", "open_queue"))

    def _ask_text(self, entry: dict, text: str, x: float, y: float, right: float) -> float:
        """The question itself, on two lines at most when its details follow. Returns its height."""
        from .hud_pages import lines

        if details.of(entry):
            text = self.fit(text, self.px(1.1), (right - x) * 1.7)
        return max(self._layout(*self.size[:2])["rem"] * 1.95, lines(self, x, y, text, self.px(1.1), theme.TITLE, right - x) - y)

    def scramble(self, key: str, text: str) -> str:
        """New text decodes into place: letters settle left to right over half a second."""
        now = time.time()
        old = self.scrambles.get(key)
        if not old or old[0] != text:
            old = self.scrambles[key] = (text, now)
        p = (now - old[1]) / 0.5
        if p >= 1 or self.still:
            return text
        n = int(len(text) * p)
        return text[:n] + "".join(c if c == " " else random.choice("abcdefghijklmnopqrstuvwxyz") for c in text[n:])

    def _answer_row(self, i: int, ok: bool) -> None:
        rows = getattr(self, "ask_rows", [])
        if i >= len(rows) or not self.ov:
            return
        entry, ry, text = rows[i]
        if ok and self.unread(entry):
            self.review()
            return
        x1, _, x2, _ = self._layout(*self.size[:2])["bottom"]
        rem = -self.px(1)
        self.fx.append(("gone", text, (x1 + rem, ry, x2 - rem, ry + 2 * rem), ok, time.time()))
        self.ov.answer_entry(entry, ok)

    def _queue(self, box, t_now: float) -> None:
        """The queue: what's executing in Toby's worker slots, what's waiting, what's ready."""
        from . import hud_pages

        x1, y1, x2, y2 = box
        ov = self.ov
        all_tasks = list(ov.runner.tasks)
        lanes = [("EXECUTING", [x for x in all_tasks if x.holds_slot], theme.ACCENT),
                 ("IN QUEUE", sorted((x for x in all_tasks if x.status in ("queued", "paused") and not x.holds_slot),
                                     key=tasks.place), DIM),
                 ("READY", [x for x in reversed(all_tasks) if not x.active], MINT)]
        busy = sum(x.takes_slot for x in lanes[0][1])
        self._badge(box, f"{busy} / {tasks.MAX_PARALLEL} SLOTS BUSY" if busy else MOOD_WORD.get(self.mood, "READY"),
                    theme.ACCENT)
        rem = -self.px(1)
        self.c.flush()  # the rings that turn here are far from the core
        bottom, gap, row = y2 - 0.75 * rem - 40 - 0.3 * rem, 0.9 * rem, 1.67 * rem  # 40: the input
        most = min(tasks.MAX_PARALLEL, max(len(items) for _, items, _ in lanes))
        if roomy := y1 + 3.95 * rem + most * (row + 3) < bottom - 1.4 * rem:  # the latest line, if every running task still fits
            bottom -= 1.4 * rem
        width = (x2 - x1 - 1.9 * rem - 2 * gap) / 3
        for n, (label, items, color) in enumerate(lanes):
            lx, y = x1 + 0.95 * rem + n * (width + gap), y1 + 2.5 * rem
            self._text(lx, y, spaced(label), self.px(0.68), theme.TITLE, font=self.font)
            self._text(lx + width, y, str(len(items)), self.px(0.72), theme.TITLE, "ne", font=self.mono)
            y += 1.15 * rem
            self.c.create_line(lx, y, lx + width, y, fill=LINE, tags="live")
            y += 0.3 * rem
            if not items:
                self._text(lx, y, {"EXECUTING": "Nothing running.", "IN QUEUE": "No one waiting.",
                                   "READY": "Nothing finished yet."}[label], self.px(1), DIM)
            fit = int((bottom + 3 - y) // (row + 3))
            for i, task in enumerate(self._fitting(items, fit)):
                self.c.create_rectangle(lx, y, lx + width, y + row, fill=SURFACE, width=0, tags="live")
                self.c.create_rectangle(lx, y, lx + 2, y + row, fill=STATUS_COLOR.get(task.status, color), width=0,
                                        tags="live")
                mx, my, r = lx + 0.8 * rem, y + row / 2, 0.3 * rem
                state = STATUS_COLOR.get(task.status, color)
                if task.status == "running":
                    self.c.create_arc(mx - r, my - r, mx + r, my + r, start=-t_now * 360 % 360, extent=270,
                                      style="arc", outline=theme.ACCENT, width=2, tags="live")
                    side = hud_pages.at_step(task) if task_word(task) == "WORKING" else task_word(task)
                elif task.holds_slot:
                    self.c.create_oval(mx - r, my - r, mx + r, my + r, fill=AMBER, width=0, tags="live")
                    side = task_word(task)
                elif task.active:
                    self._text(mx, my, str(i + 1), self.px(0.8), DIM, "center", font=self.mono)
                    side = "PAUSED" if task.status == "paused" else "NEXT" if i == 0 else ""
                else:
                    self._text(mx, my, {"done": "✓", "failed": "✗"}.get(task.status, "–"), self.px(0.9), state, "center")
                    side = ago(t_now - task.finished)
                room = width - 1.5 * rem - 0.5 * rem
                if side:
                    tag = self._text(lx + width - 0.5 * rem, my, spaced(side) if side.isupper() else side, self.px(0.62),
                                     state if task.holds_slot else DIM, "e", font=self.font)
                    room = self.c.bbox(tag)[0] - (lx + 1.5 * rem) - 0.4 * rem
                text = task.text if task.active else f"{task.text}: {task_detail(task)}"
                self._text(lx + 1.5 * rem, my, self.fit(text, self.px(1), room), self.px(1), TEXT if task.active else DIM, "w")
                y += row + 3
            self._and_more(label, len(items), fit, lx + 1.5 * rem, y + row / 2)
        if not roomy:
            return
        last = next((r for r in reversed(self.feed_rows())  # Toby's latest line, not what you said
                     if r[0] != "›" and not r[2].startswith("\u201c")), None)
        line = last[2].replace("\n", " ") if last else f"Type below, or hold {ov.hotkey_label or 'the hotkey'} and talk."
        self._text(x1 + 0.95 * rem, bottom + 0.75 * rem, self.fit(line, self.px(0.95), x2 - x1 - 1.9 * rem), self.px(0.95), last[3] if last else DIM, "w")


def run_standalone(cfg: dict) -> int:
    """`toby hud` while Toby is asleep: just the HUD, in this process."""
    root = tk.Tk()
    root.withdraw()
    Hud(root, cfg, on_close=root.destroy)
    root.mainloop()
    return 0
