"""Toby's main screen: a control room built around Toby's core.

    header       Toby, a greeting, the date and a connection badge
    top panels   live readings: the brain (online, model, tokens today), tasks, and
                 this PC (all clear, or the alert that matters right now)
    the core     a slowly turning globe of light with the beetle at its heart. It never
                 moves; it spins faster and glows brighter while Toby thinks and works.
                 Cards sit either side of it: music and timers on the left; results,
                 alerts and recalled memories on the right, each carried out by a spark.
                 Under it: what Toby is doing, the state pills, the latest lines,
                 the input and a strip of vitals.
    task stack   every request: running now (highlighted), up next, finished. × cancels.

The screen runs nothing itself: it reads the bar's state every frame and hands what
you type to the bar, so brain, tools, voice and Allow/Deny are shared.
Open: hotkey tap, /hud, or `toby hud`. Esc hides it. Ctrl+M shrinks it to a corner.
"""

from __future__ import annotations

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
from ctypes import wintypes
from dataclasses import dataclass, field
from tkinter import font as tkfont

import psutil

from . import bug, config, tasks, tools

BG, PANEL, INSET, LINE = "#03101a", "#061723", "#020b12", "#0f3344"
SURFACE = "#0a2231"  # cards, the running task, the input
TEXT, DIM, FAINT = "#d4f1ff", "#6f9db0", "#3d6475"
CYAN, GLOW, AMBER, CORAL, MINT, VIOLET = "#5fd7ff", "#1d8fbf", "#f5b45b", "#ff6b6b", "#5fe0a0", "#a99bff"
KIND_COLOR = {"done": MINT, "failed": CORAL, "info": CYAN, "timer": AMBER, "media": CYAN, "alert": CORAL,
              "recall": VIOLET}
STATUS_COLOR = {"running": CYAN, "queued": DIM, "waiting": AMBER, "done": MINT, "failed": CORAL, "cancelled": FAINT}
FPS_MS = 33
EVENT_SECONDS = 45  # how long an action card stays
MAX_EVENTS = 4
TASK_SECONDS = 25  # mini mode: a finished task stays listed this long
MINI_W = 380
FLIGHT = 0.5  # seconds a spark takes to carry a result from the core to its card

# per mood: (how fast the core turns, its color)
MOODS = {"idle": (0.5, GLOW), "thinking": (3.0, CYAN), "working": (2.2, CYAN), "talking": (1.4, CYAN),
         "listening": (0.8, CYAN), "happy": (1.2, MINT), "error": (0.5, CORAL), "sleeping": (0.15, FAINT)}
MOOD_WORD = {"idle": "Ready", "happy": "Done", "thinking": "Thinking", "working": "Working", "talking": "Speaking",
             "listening": "Listening", "error": "Something went wrong", "sleeping": "Going to sleep"}
PILLS = [("Ready", ("idle", "happy")), ("Listening", ("listening",)), ("Thinking", ("thinking",)),
         ("Working", ("working", "talking"))]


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


def blend(a: str, b: str, k: float) -> str:
    """Color between a and b (k=0 → a, 1 → b). tk has no transparency, so fades blend."""
    k = min(1.0, max(0.0, k))
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * k) for x, y in zip(pa, pb))


def alerts(d: dict, online: bool, hog: tuple[str, float] | None) -> list[tuple[str, str, str]]:
    """(key, title, detail) for each thing worth interrupting you about right now."""
    out = []
    if d["bat"] is not None and not d["plugged"] and d["bat"] <= 20:
        out.append(("battery", f"Battery at {d['bat']:.0f}%", "Plug in soon."))
    if d["mem"] >= 90:
        detail = f"{hog[0]} is using {hog[1]:.1f} GB." if hog else "Close something you're not using."
        out.append(("memory", f"Memory is {d['mem']:.0f}% full", detail))
    if d["disk_free"] < 5e9:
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
                socket.create_connection(("1.1.1.1", 53), timeout=2).close()
                ONLINE["ok"] = True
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
    if name == "find_files":
        paths = [ln for ln in result.splitlines() if re.match(r"^[A-Za-z]:\\", ln)]
        if not paths:
            return "info", "No files found", [first[:80]], []
        title = f"Found {len(paths)} file{'s' * (len(paths) != 1)}"
        return "info", title, [os.path.basename(p) for p in paths[:4]], paths[:4]
    if name == "notes":
        return ("done", "Note saved", [str(args.get("text", ""))[:80]], []) if args.get("action") == "add" else None
    if name == "memory" and args.get("action") == "remember":
        return "recall", "I'll remember that", [str(args.get("fact", ""))[:80]], []
    if name == "system_status":
        return "info", "Your PC", [first[:80]], []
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


class Spark:
    """A crystal drifting around the core."""

    def __init__(self):
        self.angle = random.uniform(0, math.tau)
        self.speed = random.uniform(0.08, 0.3) * random.choice((-1, 1))
        self.dist = random.uniform(1.05, 1.7)
        self.flat = random.uniform(0.35, 0.8)
        self.lift = random.uniform(-0.25, 0.25)
        self.size = random.uniform(2.0, 5.0)
        self.blink = random.uniform(0.6, 1.8)
        self.bright = random.uniform(0.4, 1.0)


def task_detail(task) -> str:
    """One line under a task: its current step, its answer, or its state."""
    if task.status in ("done", "failed"):
        return task.reply.split("\n")[0] or tasks.STATUS_WORDS[task.status]
    if task.status == "running" and task.last_step:
        return task.last_step[:1].upper() + task.last_step[1:] + "…"
    return tasks.STATUS_WORDS[task.status]


# ------------------------------------------------------------------ the screen -------

class Hud:
    def __init__(self, root: tk.Misc, cfg: dict, on_close=None, ov=None):
        self.cfg, self.on_close, self.ov = cfg, on_close, ov  # ov: the running bar (None when standalone)
        self.win = tk.Toplevel(root, bg=BG)
        self.win.attributes("-alpha", 0.0)  # invisible first, then fade in (no flash)
        self.win.title("Toby")
        self.win.attributes("-fullscreen", True)
        self.win.bind("<Escape>", self._on_escape)
        self.win.bind("<Control-m>", lambda e: self.toggle_mini())
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        families = set(tkfont.families(self.win))
        self.font = next((f for f in ("Bahnschrift", "Segoe UI") if f in families), "TkDefaultFont")
        self.icons = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in families), None)
        self.mono = next((f for f in ("Cascadia Mono", "Consolas") if f in families), "TkFixedFont")
        self.light = next((f for f in ("Bahnschrift Light", "Segoe UI Light") if f in families), self.font)
        self.body = "Segoe UI" if "Segoe UI" in families else self.font
        self.c = tk.Canvas(self.win, bg=BG, highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.c.bind("<Double-Button-1>", lambda e: self.mini and self.toggle_mini())
        self.alive, self.opened, self.closing = True, time.time(), 0.0
        self.last_t = time.time()
        self.data = sample()
        self.shown = {"cpu": 0.0, "mem": 0.0}
        self.cards: dict[str, Card] = {}
        self.bound: set[str] = set()
        self.sparks = [Spark() for _ in range(34)]
        self.phase = 0.0
        self.usage = config.usage_today()
        self.results_seen = len(ov.results) if ov is not None else 0
        self.related_seen = len(ov.related) if ov is not None else 0
        self.online = None  # None = use the shared watcher; tests can force True/False
        self.hog, self.playing, self.ticks = None, "", 0
        self.size = (0, 0)
        self.mini = False
        self.entry = None
        if ov is not None:
            self.entry = tk.Entry(self.c, bg=SURFACE, fg=TEXT, insertbackground=CYAN, relief="flat",
                                  font=(self.body, 13), highlightthickness=0, bd=0)
            self.entry.bind("<Return>", self._on_enter)
        watch_internet()
        self.focus()
        self._sample()
        self._frame()

    # ------------------------------------------------------------------ state ------

    @property
    def mood(self) -> str:
        return self.ov.bug_state if self.ov else "idle"

    @property
    def level(self) -> float:
        return self.ov.recorder.level if self.ov and self.ov.recorder.recording else 0.0

    def focus(self) -> None:
        self.win.focus_force()
        if self.entry:
            self.entry.focus_set()

    def _sample(self) -> None:
        """Once a second: readings, alerts, music and timers → cards."""
        if not self.alive:
            return
        self.ticks += 1
        self.data = d = sample(self.data)
        if self.ticks % 5 == 1:
            self.usage = config.usage_today()
        if d["mem"] >= 90 and self.ticks % 10 == 1:
            self.hog = memory_hog()
        if self.ticks % 2 == 1:
            self.playing = now_playing()
        live = set()
        online = ONLINE["ok"] if self.online is None else self.online
        for key, title, detail in alerts(d, online, self.hog):
            live.add(f"alert:{key}")
            self.upsert(Card(f"alert:{key}", "alert", title, [detail], ttl=None))
        if self.playing:
            live.add("media")
            self.upsert(Card("media", "media", "Now playing", [self.playing[:48]], side="left", ttl=None))
        for t in tools.active_timers():
            key = f"timer:{id(t)}"
            live.add(key)
            self.upsert(Card(key, "timer", str(t.label).capitalize(), side="left", ttl=None, ends=t.ends,
                             total=t.total))
        for key, card in self.cards.items():  # standing cards leave when their reason is gone
            if card.ttl is None and key.split(":")[0] in ("alert", "media", "timer") and key not in live \
                    and not card.gone:
                card.gone = time.time()
        if self.mini:
            self._mini_geometry()
        self.win.after(1000, self._sample)

    def close_card(self, key: str) -> None:
        """× on a card or a task: cancel the task if it's still going, otherwise put the card away."""
        if key.startswith("task:") and self.ov:
            task_id = int(key.split(":")[1])
            if any(t.id == task_id and t.active for t in self.ov.runner.tasks):
                self.ov.runner.cancel(task_id)
                return
        self.dismiss(key)

    # ------------------------------------------------------------------ mini mode --

    def toggle_mini(self) -> None:
        """Full screen ⇄ a small always-on-top box in the corner, to watch work happen."""
        self.mini = not self.mini
        if self.mini:
            self.win.attributes("-fullscreen", False)
            self.win.overrideredirect(True)
            self.win.attributes("-topmost", True)
            self._mini_geometry()
        else:
            self.win.overrideredirect(False)
            self.win.attributes("-topmost", False)
            self.win.attributes("-fullscreen", True)
            self.focus()

    def _mini_geometry(self) -> None:
        rows = min(5, len(self._mini_tasks()))
        height = 84 + 44 * max(1, rows)
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        self.win.geometry(f"{MINI_W}x{height}+{sw - MINI_W - 24}+{sh - height - 64}")

    def _mini_tasks(self) -> list:
        if not self.ov:
            return []
        now = time.time()
        return [t for t in self.ov.runner.tasks if t.active or now - t.finished < TASK_SECONDS][-5:]

    def upsert(self, card: Card) -> None:
        old = self.cards.get(card.key)
        if old and not old.gone:
            old.kind, old.title, old.lines, old.ends = card.kind, card.title, card.lines, card.ends  # in place
        else:
            self.cards[card.key] = card

    def _take_results(self) -> None:
        """New tool results from the bar become cards, each carried there by a firefly."""
        results = self.ov.results if self.ov else []
        for name, args, result in results[self.results_seen:]:
            made = card_for_result(name, args, str(result))
            if made:
                kind, title, lines, links = made
                self.upsert(Card(f"r{self.results_seen}", kind, title, lines, links, born=time.time() + FLIGHT))
            self.results_seen += 1
        found_lists = self.ov.related if self.ov else []
        for found in found_lists[self.related_seen:]:
            for n, (kind, text, path) in enumerate(found):
                self.upsert(Card(f"recall{self.related_seen}.{n}", "recall", *recall_card(kind, text, path),
                                 born=time.time() + FLIGHT + 0.15 * n))
            self.related_seen += 1

    def dismiss(self, key: str) -> None:
        card = self.cards.get(key)
        if card and not card.gone:
            card.gone = time.time()

    def open_link(self, path: str) -> None:
        """Show a found file in Explorer, selected, rather than running it."""
        subprocess.Popen(["explorer", "/select,", path])

    # ------------------------------------------------------------------ input ------

    def _on_enter(self, _ev=None) -> str:
        """Hand what was typed to the bar, exactly as if typed there."""
        ov = self.ov
        if ov.pending_confirm:
            ov._answer_confirm(True)
            return "break"
        text = self.entry.get().strip()
        if text:
            self.entry.delete(0, "end")
            ov.entry.delete(0, "end")
            ov.entry.insert(0, text)
            ov._on_enter()
        return "break"

    def _on_escape(self, _ev=None) -> str:
        if self.ov and (self.ov.pending_confirm or self.ov.recorder.recording):
            self.ov._on_escape()  # say no / stop listening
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

    def _destroy(self) -> None:
        self.alive = False
        self.win.destroy()
        if self.on_close:
            self.on_close()

    def _frame(self) -> None:
        if not self.alive:
            return
        w, h = self.c.winfo_width(), self.c.winfo_height()
        if w < 50:
            w, h = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        if (w, h, self.mini) != self.size:
            self.size = (w, h, self.mini)
            self.c.delete("all")
            self._static_mini(w, h) if self.mini else self._static(w, h)
        now = time.time()
        t = now - self.opened
        if self.closing:
            alpha = 1 - (now - self.closing) / 0.25
            if alpha <= 0:
                return self._destroy()
        else:
            alpha = min(1.0, t / 0.35)
        self.win.attributes("-alpha", max(0.0, alpha))
        dt_s, self.last_t = now - self.last_t, now
        for key in self.shown:
            self.shown[key] += (self.data[key] - self.shown[key]) * 0.1
        self._take_results()
        self.c.delete("live")
        self._live_mini(w, h, t) if self.mini else self._live(w, h, t, dt_s)
        self.win.after(FPS_MS, self._frame)

    # ------------------------------------------------------------------ drawing ----

    def _layout(self, w: int, h: int) -> dict:
        m, mt = int(w * 0.022), int(h * 0.03)
        main = (int(h * 0.235), h - mt)
        core, stack = (m, int(w * 0.695)), (int(w * 0.707), w - m)
        inset = (core[0] + int(w * 0.014), main[0] + int(h * 0.065), core[1] - int(w * 0.014), int(h * 0.615))
        return {"m": m, "mt": mt, "top": (int(h * 0.125), int(h * 0.215)), "main": main, "core": core,
                "stack": stack, "inset": inset, "cx": (core[0] + core[1]) // 2, "cy": (inset[1] + inset[3]) // 2,
                "R": int(min((inset[3] - inset[1]) * 0.4, w * 0.09)), "cw": int(w * 0.165)}

    def _text(self, x, y, text, size, color=TEXT, anchor="nw", font=None, tag="live"):
        return self.c.create_text(x, y, text=text, fill=color, anchor=anchor, tags=tag,
                                  font=(font or self.body, size))

    def fit(self, text: str, size: int, width: float, font: str | None = None) -> str:
        """Shorten text with … until it fits `width` pixels in that font."""
        # No tkfont.Font objects kept: their cleanup calls Tk, and Tk aborts if that
        # happens on a background thread. Ask Tk to measure directly instead.
        spec = (font or self.body, size)

        def measure(s: str) -> int:
            return int(self.win.tk.call("font", "measure", spec, s))

        if measure(text) <= width:
            return text
        while text and measure(text + "…") > width:
            text = text[:-1]
        return text.rstrip() + "…"

    def _round(self, x1, y1, x2, y2, r, fill, outline="", tag="live"):
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
               x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return self.c.create_polygon(pts, smooth=True, fill=fill, outline=outline, tags=tag)

    def _panel(self, x1, y1, x2, y2) -> None:
        """A panel: thin frame, with brackets on two corners."""
        S, k = "static", 14
        self.c.create_rectangle(x1, y1, x2, y2, fill=PANEL, outline=LINE, tags=S)
        self.c.create_line(x1, y1 + k, x1, y1, x1 + k, y1, fill=GLOW, width=2, tags=S)
        self.c.create_line(x2 - k, y2, x2, y2, x2, y2 - k, fill=GLOW, width=2, tags=S)

    def _clickable(self, tag: str, action) -> None:
        self.c.tag_bind(tag, "<Button-1>", lambda e: action())
        self.c.tag_bind(tag, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
        self.c.tag_bind(tag, "<Leave>", lambda e: self.c.configure(cursor=""))

    def _static(self, w: int, h: int) -> None:
        L, S = self._layout(w, h), "static"
        m, (top1, top2), (main1, main2) = L["m"], L["top"], L["main"]
        self.c.create_line(m, int(h * 0.105), w - m, int(h * 0.105), fill=LINE, tags=S)
        gap = int(w * 0.012)
        width = (w - 2 * m - 2 * gap) / 3
        self.stat_boxes = []
        for i, (title, icon) in enumerate((("Brain", "\uE774"), ("Tasks", "\uE8FD"), ("Your PC", "\uE7F4"))):
            x1 = m + i * (width + gap)
            self._panel(x1, top1, x1 + width, top2)
            ix, iy = x1 + 40, (top1 + top2) / 2
            self.c.create_oval(ix - 20, iy - 20, ix + 20, iy + 20, outline=GLOW, width=2, tags=S)
            if self.icons:
                self._text(ix, iy, icon, 15, CYAN, "center", font=self.icons, tag=S)
            self._text(x1 + 76, top1 + 14, title, 10, DIM, tag=S)
            self.stat_boxes.append((x1 + 76, top1, x1 + width))
        (c1, c2), (s1, s2), inset = L["core"], L["stack"], L["inset"]
        self._panel(c1, main1, c2, main2)
        self._text(c1 + 20, main1 + 18, "Toby's core", 13, TEXT, font=self.font, tag=S)
        self.c.create_line(c1 + 20, main1 + int(h * 0.052), c2 - 20, main1 + int(h * 0.052), fill=LINE, tags=S)
        self.c.create_rectangle(*inset, fill=INSET, outline=LINE, tags=S)
        px = max(3, int(L["R"] * 0.05))
        self._make_beetle(L["cx"] - bug.WIDTH * px / 2, L["cy"] - bug.HEIGHT * px / 2, px)
        if self.entry:
            iw, ih, iy = int((c2 - c1) * 0.62), int(h * 0.046), int(h * 0.842)
            self._round(L["cx"] - iw / 2, iy, L["cx"] + iw / 2, iy + ih, 8, SURFACE, LINE, S)
            self._text(L["cx"] - iw / 2 + 16, iy + ih / 2, "›", 16, CYAN, "w", tag=S)
            self.c.create_window(L["cx"] - iw / 2 + 36, iy + ih / 2, window=self.entry, anchor="w",
                                 width=iw - 52, tags=S)
        self.c.create_line(c1 + 20, int(h * 0.912), c2 - 20, int(h * 0.912), fill=LINE, tags=S)
        self._panel(s1, main1, s2, main2)
        self._text(s1 + 20, main1 + 18, "Task stack", 13, TEXT, font=self.font, tag=S)
        self.c.create_line(s1, main1 + int(h * 0.052), s2, main1 + int(h * 0.052), fill=LINE, tags=S)
        foot = main2 - int(h * 0.045)
        self.c.create_line(s1, foot, s2, foot, fill=LINE, tags=S)
        self._text(s2 - 18, (foot + main2) / 2, "Shrink to a corner  (Ctrl+M)", 9, CYAN, "e", tag=(S, "shrink"))
        self._clickable("shrink", self.toggle_mini)
        self._text(w - m, int(h * 0.105) - 6, "Esc hides me. Tap the hotkey to bring me back.", 8, FAINT, "se",
                   tag=S)

    def _make_beetle(self, bx: float, by: float, px: int) -> None:
        """Beetle cells, created once and recolored each frame by _draw_beetle."""
        self.cells = [[self.c.create_rectangle(bx + x * px, by + y * px, bx + (x + 1) * px, by + (y + 1) * px,
                                               fill="", width=0, tags=("static", "beetle")) for x in range(bug.WIDTH)]
                      for y in range(bug.HEIGHT)]
        self.cell_colors = [[""] * bug.WIDTH for _ in range(bug.HEIGHT)]

    def _draw_beetle(self, t: float) -> None:
        for y, row in enumerate(bug.frame(self.mood, t, self.level)):
            for x, ch in enumerate(row):
                c = bug.PALETTE.get(ch, "")
                if self.cell_colors[y][x] != c:
                    self.cell_colors[y][x] = c
                    self.c.itemconfigure(self.cells[y][x], fill=c)
        self.c.tag_raise("beetle")  # above the orb's glow

    def _static_mini(self, w: int, h: int) -> None:
        self.c.create_rectangle(1, 1, w - 2, h - 2, outline=GLOW, tags="static")
        self._make_beetle(14, 12, 3)
        self._text(w - 14, h - 10, "Double-click to open full screen", 8, FAINT, "se", tag="static")

    def _live_mini(self, w: int, h: int, t: float) -> None:
        self._draw_beetle(t)
        status = self.ov.subtitle.cget("text") if self.ov else "Watching over your PC."
        self._text(92, 18, "Toby", 13, TEXT, font=self.font)
        self._text(92, 42, self.fit(status, 10, w - 106), 10, self.ov.subtitle.cget("fg") if self.ov else DIM)
        rows = self._mini_tasks()
        if not rows:
            self._text(16, 76, "Nothing running. Hold the hotkey and ask me something.", 9, FAINT)
        y = 72
        for task in rows:
            color = STATUS_COLOR.get(task.status, CYAN)
            pulse = 0.5 + 0.5 * math.sin(t * 5) if task.status == "running" else 1
            self.c.create_oval(16, y + 7, 24, y + 15, fill=blend(BG, color, pulse), width=0, tags="live")
            self._text(34, y, self.fit(task.text, 10, w - 50), 10, TEXT)
            self._text(34, y + 19, self.fit(task_detail(task), 9, w - 50), 9, DIM)
            y += 44

    def _live(self, w: int, h: int, t: float, dt_s: float) -> None:
        L, d = self._layout(w, h), self.data
        m, mt, cx, cy, R = L["m"], L["mt"], L["cx"], L["cy"], L["R"]
        now = dt.datetime.now()
        # header: name and greeting, clock, connection
        below = self.c.bbox(self._text(m, mt - 8, "Toby", 26, TEXT, font=self.light))[3]
        name = config.user_name(self.cfg)
        part = "morning" if now.hour < 12 else "afternoon" if now.hour < 17 else "evening"
        self._text(m + 2, below + 2, f"Good {part}{', ' + name if name else ''}. Here's what I'm doing.", 10, DIM)
        online = ONLINE["ok"] if self.online is None else self.online
        bx2, by1 = w - m, mt
        bx1 = bx2 - 200
        color = MINT if online else CORAL
        self.c.create_rectangle(bx1, by1, bx2, by1 + 38, outline=blend(BG, color, 0.6), fill=blend(BG, color, 0.07),
                                tags="live")
        self.c.create_oval(bx1 + 16, by1 + 15, bx1 + 24, by1 + 23, fill=blend(BG, color, 0.6 + 0.4 * math.sin(t * 3)),
                           width=0, tags="live")
        self._text(bx1 + 34, by1 + 19, "Connected" if online else "Offline", 10, color, "w")
        self._text(bx2 - 14, by1 + 19, now.strftime("%H:%M"), 10, DIM, "e")
        self._text(bx1 - 24, mt - 4, now.strftime("%A %d %B").replace(" 0", " "), 10, DIM, "ne")
        self._stats(L, d, online, t)

        # the core: status at the top right, the orb, cards either side
        (c1, c2), (main1, _) = L["core"], L["main"]
        spin, mood_color = MOODS.get(self.mood, MOODS["idle"])
        word = MOOD_WORD.get(self.mood, "Ready")
        hx, hy = c2 - 20, main1 + 28
        label = self._text(hx, hy, word, 10, mood_color, "e")
        wx = self.c.bbox(label)[0] - 12
        amp = 6 if self.mood in ("thinking", "working", "talking", "listening") else 2
        wave = [v for i in range(13) for v in (wx - 36 + 3 * i, hy + amp * math.sin(t * 6 + i * 0.9))]
        self.c.create_line(*wave, fill=mood_color, width=2, smooth=True, tags="live")
        self._orb(cx, cy, R, t, dt_s, spin, mood_color)
        inset = L["inset"]
        left = [c for c in self.cards.values() if c.side == "left"]
        right = sorted([c for c in self.cards.values() if c.side == "right"],
                       key=lambda c: (c.kind != "alert", -c.born))
        for c in right[MAX_EVENTS:]:
            c.gone = c.gone or time.time()
        pad = int(w * 0.01)
        if not left and not right:
            self._text(inset[0] + pad, inset[1] + pad, "Results, timers and music show up here.", 9, FAINT)
        self._column(left, inset[0] + pad, inset[1] + pad, L["cw"], +1, (cx, cy), inset[3] - pad)
        self._column(right[:MAX_EVENTS + 2], inset[2] - pad - L["cw"], inset[1] + pad, L["cw"], -1, (cx, cy),
                     inset[3] - pad)
        clock = time.time()
        for key, c in list(self.cards.items()):
            if c.ttl and not c.gone and clock - c.born > c.ttl:
                c.gone = clock
            if c.gone and clock - c.gone > 0.3:
                del self.cards[key]

        # status, state pills, latest lines, vitals
        self._text(cx, int(h * 0.632), "Right now", 9, FAINT, "n")
        self._text(cx, int(h * 0.652), word, 18, mood_color, "n", font=self.font)
        status = self.ov.subtitle.cget("text") if self.ov else "Watching over your PC."
        self._text(cx, int(h * 0.692), self.fit(status, 10, (c2 - c1) * 0.8), 10, DIM, "n")
        pw, ph, py = int(w * 0.085), int(h * 0.034), int(h * 0.722)
        x = cx - (len(PILLS) * pw + (len(PILLS) - 1) * 10) / 2
        for text, moods in PILLS:
            on = self.mood in moods
            self.c.create_rectangle(x, py, x + pw, py + ph, outline=blend(BG, CYAN, 0.7) if on else LINE,
                                    fill=blend(BG, CYAN, 0.12 + 0.06 * math.sin(t * 4)) if on else PANEL, tags="live")
            self._text(x + pw / 2, py + ph / 2, text, 9, CYAN if on else DIM, "center")
            x += pw + 10
        if self.ov:
            self._conversation(w, h, cx, (c2 - c1) * 0.62)
        down, unit = speed(d["down"])
        bat = (f"Battery {d['bat']:.0f}%{' charging' if d['plugged'] and d['bat'] < 100 else ''}"
               if d["bat"] is not None else "On AC power")
        vitals = [("Processor", f"{self.shown['cpu']:.0f}%", self.shown["cpu"] / 100),
                  ("Memory", f"{self.shown['mem']:.0f}%", self.shown["mem"] / 100),
                  ("Download", f"{down} {unit}", min(1.0, d["down"] / 5e6)),
                  ("Power", bat.removeprefix("Battery "), (d["bat"] or 100) / 100)]
        cell = (c2 - c1 - 40) / len(vitals)
        for i, (name_, value, frac) in enumerate(vitals):
            x1, y1 = c1 + 20 + i * cell, int(h * 0.925)
            self._text(x1, y1, name_, 9, DIM)
            self._text(x1 + cell - 24, y1, value, 9, TEXT, "ne")
            self.c.create_line(x1, y1 + 24, x1 + cell - 24, y1 + 24, fill=LINE, width=2, tags="live")
            self.c.create_line(x1, y1 + 24, x1 + (cell - 24) * max(0.01, min(1.0, frac)), y1 + 24,
                               fill=MINT if name_ == "Power" else GLOW, width=2, tags="live")
        self._stack(L, h, t)

    def _stats(self, L: dict, d: dict, online: bool, t: float) -> None:
        """The three panels along the top: brain, tasks, this PC. All live readings."""
        top1, top2 = L["top"]
        used, budget = self.usage.get("tokens", 0), int(self.cfg.get("daily_token_budget", 150_000))
        if not config.api_key(self.cfg):
            brain = ("No API key", AMBER, "Run  toby setup  to add your Groq key")
        elif not online:
            brain = ("Offline", CORAL, "I'll answer again when the internet is back")
        else:
            brain = ("Online", MINT, f"{used:,} of {budget:,} tokens used today")
        model = str(self.cfg.get("model", "")).split("/")[-1]
        tasks_ = list(self.ov.runner.tasks) if self.ov else []
        running = sum(x.status in ("running", "waiting") for x in tasks_)
        queued = sum(x.status == "queued" for x in tasks_)
        done = sum(x.status == "done" for x in tasks_)
        work = (f"{running} running" if running else "Idle", CYAN if running else DIM,
                f"{queued} waiting their turn, {done} done" if tasks_ else "Ask me a few things at once")
        problems = alerts(d, online, self.hog)
        bat = (f"Battery {d['bat']:.0f}%" if d["bat"] is not None else "On AC power")
        pc = (problems[0][1], CORAL, problems[0][2]) if problems else \
            ("All clear", MINT, f"{bat}, memory {self.shown['mem']:.0f}%")
        for (x, _, x2), (value, color, caption), extra in zip(self.stat_boxes, (brain, work, pc),
                                                              (model, "", "")):
            item = self._text(x, top1 + 34, self.fit(value, 16, x2 - x - 30, self.font), 16, color, font=self.font)
            if extra:
                self._text(self.c.bbox(item)[2] + 12, top1 + 40, extra, 9, FAINT)
            self._text(x, top2 - 12, self.fit(caption, 9, x2 - x - 24), 9, DIM, "sw")

    def _orb(self, cx, cy, R, t, dt_s, spin, color) -> None:
        """Toby's heart: a slowly turning globe of light with the beetle inside.
        It spins faster and glows brighter while Toby thinks and works."""
        self.phase += dt_s * spin
        ph, tag = self.phase, ("live", "orb")
        busy = self.mood in ("thinking", "working", "talking", "listening")
        breathe = 0.5 + 0.5 * math.sin(t * (2.4 if busy else 1.0))
        strength = (1.0 if busy else 0.6) * (0.8 + 0.2 * breathe)

        def box(r, sy=1.0):
            return cx - r, cy - r * sy, cx + r, cy + r * sy

        for i, k in enumerate((1.05, 0.85, 0.66, 0.48)):  # glow: brighter toward the middle
            self.c.create_oval(*box(R * k), fill=blend(INSET, "#12557e", (i + 1) / 4 * strength), width=0, tags=tag)
        self.c.create_oval(*box(R * 0.3), fill=blend(INSET, color, 0.18 + 0.12 * breathe * strength), width=0,
                           tags=tag)
        for i in range(4):  # turning meridians
            rx = R * abs(math.cos(ph * 0.35 + i * math.pi / 4))
            self.c.create_oval(cx - rx, cy - R, cx + rx, cy + R, outline=blend(INSET, GLOW, 0.4), tags=tag)
        for lat in (-0.55, 0.0, 0.55):
            r = R * math.sqrt(1 - lat * lat)
            self.c.create_oval(cx - r, cy + lat * R - R * 0.1, cx + r, cy + lat * R + R * 0.1,
                               outline=blend(INSET, GLOW, 0.3), tags=tag)
        self.c.create_oval(*box(R), outline=blend(INSET, color, 0.75), width=2, tags=tag)
        for tilt, size, speed_, offset in ((-0.2, 1.5, 0.8, 0.0), (0.16, 1.38, -0.6, 2.0)):  # orbit rings
            pts, ca, sa = [], math.cos(tilt), math.sin(tilt)
            for i in range(49):
                a = math.tau * i / 48
                x, y = R * size * math.cos(a), R * size * 0.22 * math.sin(a)
                pts += [cx + x * ca - y * sa, cy + x * sa + y * ca]
            self.c.create_line(*pts, fill=blend(INSET, color, 0.55), width=2, smooth=True, tags=tag)
            a = ph * speed_ + offset
            x, y = R * size * math.cos(a), R * size * 0.22 * math.sin(a)
            dx, dy = cx + x * ca - y * sa, cy + x * sa + y * ca
            self.c.create_oval(dx - 4, dy - 4, dx + 4, dy + 4, fill=TEXT, width=0, tags=tag)
        for i in range(3):  # outer arcs
            self.c.create_arc(*box(R * 1.18), start=ph * 40 + i * 120, extent=46, style="arc", outline=color,
                              width=3, tags=tag)
        for i in range(12):
            self.c.create_arc(*box(R * 0.78), start=-ph * 25 + i * 30, extent=10, style="arc",
                              outline=blend(INSET, GLOW, 0.5), width=4, tags=tag)
        if self.level:  # your voice swells a ring
            self.c.create_oval(*box(R * (0.5 + 0.4 * self.level)), outline=CYAN, width=2 + 4 * self.level, tags=tag)
        for s in self.sparks:  # crystals drifting around the globe
            s.angle += s.speed * dt_s * (1 + spin * 0.5)
            r = R * s.dist
            x, y = cx + r * math.cos(s.angle), cy + r * s.flat * math.sin(s.angle) + s.lift * R
            k = s.size * (0.5 + 0.5 * math.sin(t * s.blink + s.angle))
            self.c.create_polygon(x, y - k * 1.4, x + k, y, x, y + k * 1.4, x - k, y,
                                  fill=blend(INSET, CYAN, 0.35 + 0.5 * strength * s.bright), tags=tag)
        self._draw_beetle(t)

    def _column(self, cards: list[Card], x: int, y: float, cw: int, direction: int, heart, bottom: float) -> None:
        now = time.time()
        for card in sorted(cards, key=lambda c: c.born) if direction > 0 else cards:
            lines = card.lines + ([""] if card.kind == "timer" else [])
            ch = 40 + 20 * len(lines)
            if y + ch > bottom:
                break
            card.pos = (x + cw / 2, y + ch / 2)
            if now < card.born:  # a spark is still flying here from the core
                k = ease(1 - (card.born - now) / FLIGHT)
                fx = heart[0] + (card.pos[0] - heart[0]) * k
                fy = heart[1] + (card.pos[1] - heart[1]) * k - 50 * math.sin(math.pi * k)
                self.c.create_oval(fx - 9, fy - 9, fx + 9, fy + 9, fill="#0b3d52", width=0, tags="live")
                self.c.create_oval(fx - 3, fy - 3, fx + 3, fy + 3, fill=TEXT, width=0, tags="live")
                y += ch + 10
                continue
            k = ease((now - card.born) / 0.35) * (1 - (ease((now - card.gone) / 0.3) if card.gone else 0))
            accent = KIND_COLOR.get(card.kind, CYAN)
            x1 = x + (1 - k) * 24 * direction
            landed = max(0.0, 1 - (now - card.born) / 0.8)  # a flash where the spark landed
            self.c.create_rectangle(x1, y, x1 + cw, y + ch, fill=blend(INSET, SURFACE, k),
                                    outline=blend(LINE, CYAN, landed * 0.8), tags="live")
            self.c.create_rectangle(x1, y, x1 + 3, y + ch, fill=blend(INSET, accent, k), width=0, tags="live")
            room = cw - 30 - (70 if card.kind == "timer" else 30)
            self._text(x1 + 16, y + 10, self.fit(card.title, 11, room, self.font), 11, blend(BG, TEXT, k),
                       font=self.font)
            if card.kind == "timer":
                left_s = card.ends - now
                self._text(x1 + cw - 14, y + 8, countdown(left_s), 15, blend(BG, AMBER, k), "ne", font=self.font)
                frac = 1 - left_s / card.total if card.total else 0
                self.c.create_line(x1 + 16, y + ch - 14, x1 + cw - 14, y + ch - 14, fill=blend(BG, LINE, k), width=3,
                                   tags="live")
                self.c.create_line(x1 + 16, y + ch - 14, x1 + 16 + (cw - 30) * min(1, max(0.01, frac)), y + ch - 14,
                                   fill=blend(BG, AMBER, k), width=3, tags="live")
            for i, line in enumerate(card.lines):
                linked = i < len(card.links)
                tag = f"link_{card.key}_{i}"
                self._text(x1 + 16, y + 34 + 20 * i, self.fit(line, 9, cw - 30), 9,
                           blend(BG, CYAN if linked else DIM, k), tag=("live", tag) if linked else "live")
                if linked and tag not in self.bound:
                    self.bound.add(tag)
                    self._clickable(tag, lambda p=card.links[i]: self.open_link(p))
            if card.side == "right":
                tag = f"x_{card.key}"
                self._text(x1 + cw - 12, y + 8, "×", 12, blend(BG, FAINT, k), "ne", tag=("live", tag))
                if tag not in self.bound:
                    self.bound.add(tag)
                    self._clickable(tag, lambda key=card.key: self.close_card(key))
            y += (ch + 10) * k

    def _stack(self, L: dict, h: int, t: float) -> None:
        """The task stack: what's running now, what's next in line, what just finished."""
        (s1, s2), (main1, main2) = L["stack"], L["main"]
        top, foot = main1 + int(h * 0.052), main2 - int(h * 0.045)
        live_on = 0.5 + 0.5 * math.sin(t * 3)
        self.c.create_oval(s2 - 62, main1 + 24, s2 - 54, main1 + 32, fill=blend(BG, MINT, live_on), width=0,
                           tags="live")
        self._text(s2 - 20, main1 + 28, "Live", 9, MINT, "e")
        all_ = list(self.ov.runner.tasks) if self.ov else []
        groups = [("Running now", [x for x in all_ if x.status in ("running", "waiting")]),
                  ("Up next", [x for x in all_ if x.status == "queued"]),
                  ("Finished", [x for x in reversed(all_) if not x.active][:10])]
        running = len(groups[0][1])
        self._text(s1 + 20, (foot + main2) / 2, f"{running} running, {len(groups[1][1])} waiting" if all_
                   else "Nothing running", 9, DIM, "w")
        if not all_:
            self._text(s1 + 20, top + 20, "Nothing here yet.", 11, DIM)
            note = self._text(s1 + 20, top + 46, "Ask me a few things at once, like \u201copen notes\u201d and "
                              "\u201ccheck my calendar\u201d. They stack up here: running, next in line, "
                              "then finished.", 9, FAINT)
            self.c.itemconfigure(note, width=s2 - s1 - 40)
            return
        y, row_h, width = top + 14, int(h * 0.066), s2 - s1
        mono = self.mono
        for label, items in groups:
            if not items:
                continue
            if y + 22 + row_h > foot:
                break
            self._text(s1 + 20, y, label, 9, DIM)
            self._text(s2 - 20, y, str(len(items)), 9, FAINT, "ne")
            y += 22
            for task in items:
                if y + row_h > foot:
                    break
                color = STATUS_COLOR.get(task.status, CYAN)
                active = task.status in ("running", "waiting")
                if active:  # the one being worked on stands out
                    self.c.create_rectangle(s1 + 10, y, s2 - 10, y + row_h - 6, fill=SURFACE, outline=LINE,
                                            tags="live")
                    self.c.create_rectangle(s1 + 10, y, s1 + 13, y + row_h - 6, fill=color, width=0, tags="live")
                    seg = (t * 0.5) % 1.0
                    x0 = s1 + 24 + (width - 60) * seg
                    self.c.create_line(x0, y + row_h - 8, min(s2 - 14, x0 + 60), y + row_h - 8, fill=color, width=2,
                                       tags="live")
                mx, my = s1 + 30, y + 16
                if task.status == "running":
                    self.c.create_arc(mx - 7, my - 7, mx + 7, my + 7, start=-t * 360, extent=270, style="arc",
                                      outline=color, width=2, tags="live")
                elif task.status == "queued":
                    self.c.create_oval(mx - 5, my - 5, mx + 5, my + 5, outline=color, width=2, tags="live")
                elif task.status == "waiting":
                    self.c.create_oval(mx - 5, my - 5, mx + 5, my + 5, fill=blend(BG, color, live_on), width=0,
                                       tags="live")
                else:
                    self._text(mx, my, {"done": "✓", "failed": "✗"}.get(task.status, "–"), 11, color, "center")
                stamp = time.strftime("%H:%M:%S", time.localtime(task.created))
                self._text(s2 - 20, y + 8, stamp, 8, FAINT, "ne", font=mono)
                room = width - 150
                self._text(mx + 20, y + 6, self.fit(task.text, 11, room), 11, TEXT if task.active else DIM)
                self._text(mx + 20, y + 28, self.fit(task_detail(task), 9, room + 50), 9,
                           color if task.status == "waiting" else DIM if task.active else FAINT)
                if task.active:
                    tag = f"x_task:{task.id}"
                    self._text(s2 - 20, y + 26, "×", 12, DIM, "ne", tag=("live", tag))
                    if tag not in self.bound:
                        self.bound.add(tag)
                        self._clickable(tag, lambda key=f"task:{task.id}": self.close_card(key))
                y += row_h
            y += 8

    def _conversation(self, w, h, cx, width) -> None:
        """The latest lines of the conversation, just above the input."""
        ov = self.ov
        top, bottom = int(h * 0.772), int(h * 0.834)
        rows = self.feed_rows()
        if ov.pending_confirm:
            rows.append(("", DIM, "Press Enter to allow it, or Esc to say no.", AMBER))
        if not rows:
            self._text(cx, top + 10, f"Type below, or hold {ov.hotkey_label or 'the hotkey'} and talk.", 10, FAINT,
                       "n")
            return
        for icon, icon_color, text, color in reversed(rows):  # newest at the bottom
            item = self._text(cx - width / 2 + 22, bottom, text, 10, color, "sw")
            self.c.itemconfigure(item, width=width - 22)
            box = self.c.bbox(item)
            if box[1] < top:
                self.c.delete(item)
                break
            if icon:
                self._text(cx - width / 2, box[1], icon, 10, icon_color)
            bottom = box[1] - 4


def run_standalone(cfg: dict) -> int:
    """`toby hud` while Toby is asleep: just the HUD, in this process."""
    root = tk.Tk()
    root.withdraw()
    Hud(root, cfg, on_close=root.destroy)
    root.mainloop()
    return 0
