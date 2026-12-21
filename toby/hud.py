"""Toby's main screen: a night pond.

    the heart    the beetle sits on a lily pad in the middle and never moves.
                 Ripples spread from the pad: slow when idle, quick while thinking,
                 swelling with your voice while you talk. Fireflies drift around it;
                 more wake up while Toby works.
    left         "now": music that's playing, running timers with a countdown
    right        "news": what Toby just did, alerts, things Toby remembered.
                 When an action finishes, a firefly flies from the pad to its card
                 and the card lights up where it lands.

PC stats sit in one quiet line at the bottom and only become a card when they
matter (battery low, an app hogging memory, disk almost full, offline).

The screen runs nothing itself: it reads the bar's state every frame and hands what
you type to the bar, so brain, tools, voice and Allow/Deny are shared.
Open: hotkey tap, /hud, or `toby hud`. Esc hides it.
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

BG, SURFACE, LINE = "#070d14", "#0d1822", "#1b2d3b"
TEXT, DIM, FAINT = "#e6f2f7", "#7d93a3", "#3a5060"
CYAN, AMBER, CORAL, MINT, VIOLET = "#5fd7ff", "#f5c46b", "#ff7a6b", "#6ee0a0", "#a99bff"
PAD, PAD_EDGE, FIREFLY = "#0e2620", "#1d4436", "#ffe38a"
KIND_COLOR = {"task": CYAN, "waiting": AMBER, "cancelled": FAINT, "done": MINT, "failed": CORAL, "info": CYAN, "timer": AMBER, "media": CYAN, "alert": CORAL,
              "recall": VIOLET}
FPS_MS = 33
EVENT_SECONDS = 45  # how long an action card stays
MAX_EVENTS = 4
TASK_SECONDS = 25  # a finished task's card stays this long
MINI_W = 380
FLIGHT = 0.5  # seconds a firefly takes to carry a result to its card

# per mood: (seconds between ripples, ripple color, fireflies awake)
MOODS = {"idle": (3.2, "#1f5a6e", 5), "thinking": (0.55, CYAN, 12), "working": (0.75, CYAN, 14),
         "talking": (0.9, CYAN, 8), "listening": (9.0, CYAN, 6), "happy": (1.0, MINT, 10),
         "error": (1.4, CORAL, 4), "sleeping": (6.0, FAINT, 1)}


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


class Firefly:
    """Drifts around the pad on a slow, wobbly orbit."""

    def __init__(self):
        self.angle = random.uniform(0, math.tau)
        self.speed = random.uniform(0.05, 0.16) * random.choice((-1, 1))
        self.dist = random.uniform(1.15, 1.75)
        self.wobble = random.uniform(0, math.tau)
        self.blink = random.uniform(0.7, 1.6)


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
        self.ripples: list[tuple[float, float, str]] = []  # (born, strength, color)
        self.next_ripple = 0.0
        self.flies = [Firefly() for _ in range(14)]
        self.results_seen = len(ov.results) if ov is not None else 0
        self.related_seen = len(ov.related) if ov is not None else 0
        self.online = None  # None = use the shared watcher; tests can force True/False
        self.hog, self.playing, self.ticks = None, "", 0
        self.size = (0, 0)
        self.mini = False
        self.entry = None
        if ov is not None:
            self.entry = tk.Entry(self.c, bg=SURFACE, fg=TEXT, insertbackground=FIREFLY, relief="flat",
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

    def _sync_tasks(self) -> None:
        """Every task that's active or just finished gets a live card in the "now" column."""
        if not self.ov:
            return
        now, live = time.time(), set()
        for t in list(self.ov.runner.tasks):
            if not t.active and now - t.finished > TASK_SECONDS:
                continue
            key = f"task:{t.id}"
            live.add(key)
            if t.status in ("done", "failed"):
                detail = t.reply.split("\n")[0][:56]
            else:
                detail = (t.last_step[:1].upper() + t.last_step[1:] + "…") if t.last_step else ""
            kind = {"done": "done", "failed": "failed", "waiting": "waiting", "cancelled": "cancelled"}.get(t.status,
                                                                                                        "task")
            title = t.text if len(t.text) <= 34 else t.text[:33] + "…"
            self.upsert(Card(key, kind, title, [tasks.STATUS_WORDS[t.status]] + ([detail] if detail else []),
                             side="left", ttl=None))
        for key, card in self.cards.items():
            if key.startswith("task:") and key not in live and not card.gone:
                card.gone = now

    def close_card(self, key: str) -> None:
        """× on a card: cancel the task if it's still going, otherwise just put the card away."""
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
        self._sync_tasks()
        self.c.delete("live")
        self._live_mini(w, h, t) if self.mini else self._live(w, h, t, dt_s)
        self.win.after(FPS_MS, self._frame)

    # ------------------------------------------------------------------ drawing ----

    def _layout(self, w: int, h: int) -> dict:
        m = int(w * 0.04)
        R = int(min(w * 0.11, h * 0.17))  # lily pad radius
        return {"m": m, "cx": w // 2, "cy": int(h * 0.37), "R": R, "cw": int(w * 0.24),
                "top": int(h * 0.2), "px": max(3, int(R * 0.06))}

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

    def _static(self, w: int, h: int) -> None:
        L, S = self._layout(w, h), "static"
        cx, cy, R, px = L["cx"], L["cy"], L["R"], L["px"]
        # the lily pad: a circle with a notch, and a few faint veins
        notch = 0.22
        pts = [(cx, cy)]
        for i in range(73):
            a = -math.pi / 2 + notch + (math.tau - 2 * notch) * i / 72
            pts.append((cx + R * math.cos(a), cy + R * 0.86 * math.sin(a)))
        self.c.create_polygon(*[v for p in pts for v in p], fill=PAD, outline=PAD_EDGE, width=2, tags=S)
        for i in range(7):
            a = -math.pi / 2 + notch + (math.tau - 2 * notch) * (i + 0.5) / 7
            self.c.create_line(cx, cy, cx + R * 0.9 * math.cos(a), cy + R * 0.77 * math.sin(a), fill="#12322a",
                               tags=S)
        # the beetle on the pad: cells created once, recolored each frame
        self._make_beetle(cx - bug.WIDTH * px / 2, cy - bug.HEIGHT * px / 2 - R * 0.05, px)
        if self.entry:
            iw, ih, iy = int(w * 0.36), int(h * 0.052), int(h * 0.635)
            self._round(cx - iw / 2, iy, cx + iw / 2, iy + ih, ih / 2, SURFACE, LINE, S)
            self.c.create_window(cx - iw / 2 + ih / 2, iy + ih / 2, window=self.entry, anchor="w",
                                 width=iw - ih, tags=S)
        self._text(w - L["m"], h - L["m"], "Esc hides me. Tap the hotkey to bring me back.", 9, FAINT, "se", tag=S)
        self._text(w - L["m"], h - L["m"] - 22, "Shrink to a corner  (Ctrl+M)", 10, CYAN, "se",
                            tag=(S, "shrink"))
        self.c.tag_bind("shrink", "<Button-1>", lambda e: self.toggle_mini())
        self.c.tag_bind("shrink", "<Enter>", lambda e: self.c.configure(cursor="hand2"))
        self.c.tag_bind("shrink", "<Leave>", lambda e: self.c.configure(cursor=""))

    def _make_beetle(self, bx: float, by: float, px: int) -> None:
        """Beetle cells, created once and recolored each frame by _draw_beetle."""
        self.cells = [[self.c.create_rectangle(bx + x * px, by + y * px, bx + (x + 1) * px, by + (y + 1) * px,
                                               fill="", width=0, tags="static") for x in range(bug.WIDTH)]
                      for y in range(bug.HEIGHT)]
        self.cell_colors = [[""] * bug.WIDTH for _ in range(bug.HEIGHT)]

    def _draw_beetle(self, t: float) -> None:
        for y, row in enumerate(bug.frame(self.mood, t, self.level)):
            for x, ch in enumerate(row):
                c = bug.PALETTE.get(ch, "")
                if self.cell_colors[y][x] != c:
                    self.cell_colors[y][x] = c
                    self.c.itemconfigure(self.cells[y][x], fill=c)

    def _static_mini(self, w: int, h: int) -> None:
        self.c.create_rectangle(1, 1, w - 2, h - 2, outline=LINE, tags="static")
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
            color = {"done": MINT, "failed": CORAL, "waiting": AMBER, "cancelled": FAINT}.get(task.status, CYAN)
            pulse = 0.5 + 0.5 * math.sin(t * 5) if task.status == "running" else 1
            self.c.create_oval(16, y + 7, 24, y + 15, fill=blend(BG, color, pulse), width=0, tags="live")
            self._text(34, y, self.fit(task.text, 10, w - 50), 10, TEXT)
            detail = task.reply.split("\n")[0] if task.status in ("done", "failed") else \
                (task.last_step or tasks.STATUS_WORDS[task.status])
            self._text(34, y + 19, self.fit(detail, 9, w - 50), 9, DIM)
            y += 44

    def _live(self, w: int, h: int, t: float, dt_s: float) -> None:
        L, d = self._layout(w, h), self.data
        m, cx, cy, R = L["m"], L["cx"], L["cy"], L["R"]
        now = dt.datetime.now()
        below = self.c.bbox(self._text(m, m * 0.8, "Toby", 26, TEXT, font=self.light))[3] + 2
        name = config.user_name(self.cfg)
        part = "morning" if now.hour < 12 else "afternoon" if now.hour < 17 else "evening"
        self._text(m + 2, below, f"Good {part}{', ' + name if name else ''}.", 11, DIM)
        self._text(w - m, m * 0.8, now.strftime("%H:%M"), 26, TEXT, "ne", font=self.light)
        self._text(w - m, below, now.strftime("%A %d %B").replace(" 0", " "), 11, DIM, "ne")

        self._pond(cx, cy, R, t, dt_s)
        status = self.ov.subtitle.cget("text") if self.ov else "Watching over your PC."
        self._text(cx, cy + R * 1.3, status, 13, self.ov.subtitle.cget("fg") if self.ov else DIM, "n")
        if self.ov:
            self._conversation(w, h, cx)

        left = [c for c in self.cards.values() if c.side == "left"]
        right = sorted([c for c in self.cards.values() if c.side == "right"],
                       key=lambda c: (c.kind != "alert", -c.born))
        for c in right[MAX_EVENTS:]:
            c.gone = c.gone or time.time()
        if not left:
            self._text(m, L["top"], "Your tasks, music and timers show up here.", 10, FAINT)
        self._column(left, m, L["top"], L["cw"], +1, (cx, cy))
        self._column(right[:MAX_EVENTS + 2], w - m - L["cw"], L["top"], L["cw"], -1, (cx, cy))
        clock = time.time()
        for key, c in list(self.cards.items()):
            if c.ttl and not c.gone and clock - c.born > c.ttl:
                c.gone = clock
            if c.gone and clock - c.gone > 0.3:
                del self.cards[key]

        down, unit = speed(d["down"])
        bat = (f"Battery {d['bat']:.0f}%{' charging' if d['plugged'] and d['bat'] < 100 else ''}"
               if d["bat"] is not None else "On AC power")
        self._text(m, h - m, f"{bat}      CPU {self.shown['cpu']:.0f}%      Memory {self.shown['mem']:.0f}%      "
                                  f"Down {down} {unit}      On for {duration(d['uptime'])}", 10, DIM, "sw")

    def _pond(self, cx, cy, R, t, dt_s) -> None:
        gap, color, awake = MOODS.get(self.mood, MOODS["idle"])
        now = time.time()
        if self.level > 0.15 and now >= self.next_ripple:  # your voice drops pebbles in the pond
            self.ripples.append((now, 0.4 + self.level, CYAN))
            self.next_ripple = now + 0.22
        elif now >= self.next_ripple:
            self.ripples.append((now, 1.0, color))
            self.next_ripple = now + gap
        life = 2.8
        self.ripples = [r for r in self.ripples if now - r[0] < life]
        for born, strength, col in self.ripples:
            k = (now - born) / life
            r = R * (1.0 + 0.9 * ease(k) * strength)
            self.c.create_oval(cx - r, cy - r * 0.86, cx + r, cy + r * 0.86, outline=blend(col, BG, k),
                               width=2 if k < 0.5 else 1, tags=("live", "ripple"))
        self.c.tag_lower("ripple")  # under the lily pad
        for i, f in enumerate(self.flies):  # fireflies; sleepy ones are dark
            f.angle += f.speed * dt_s * (2.5 if self.mood in ("thinking", "working") else 1)
            dist = R * (f.dist + 0.08 * math.sin(t * 0.9 + f.wobble))
            x = cx + dist * math.cos(f.angle)
            y = cy + dist * 0.8 * math.sin(f.angle) + 6 * math.sin(t * 1.3 + f.wobble)
            glow = (0.55 + 0.45 * math.sin(t * f.blink + f.wobble)) * (1.0 if i < awake else 0.0)
            if glow > 0.05:
                self.c.create_oval(x - 6, y - 6, x + 6, y + 6, fill=blend(BG, "#3d3416", glow), width=0, tags="live")
                self.c.create_oval(x - 2, y - 2, x + 2, y + 2, fill=blend(BG, FIREFLY, glow), width=0, tags="live")
        self._draw_beetle(t)

    def _column(self, cards: list[Card], x: int, y: float, cw: int, direction: int, heart) -> None:
        now = time.time()
        for card in sorted(cards, key=lambda c: c.born) if direction > 0 else cards:
            lines = card.lines + ([""] if card.kind == "timer" else [])
            ch = 44 + 21 * len(lines)
            card.pos = (x + cw / 2, y + ch / 2)
            if now < card.born:  # its firefly is still flying here from the pad
                k = ease(1 - (card.born - now) / FLIGHT)
                fx = heart[0] + (card.pos[0] - heart[0]) * k
                fy = heart[1] + (card.pos[1] - heart[1]) * k - 60 * math.sin(math.pi * k)  # a little arc
                self.c.create_oval(fx - 9, fy - 9, fx + 9, fy + 9, fill="#3d3416", width=0, tags="live")
                self.c.create_oval(fx - 3, fy - 3, fx + 3, fy + 3, fill=FIREFLY, width=0, tags="live")
                y += (ch + 12)
                continue
            k = ease((now - card.born) / 0.35) * (1 - (ease((now - card.gone) / 0.3) if card.gone else 0))
            accent = KIND_COLOR.get(card.kind, CYAN)
            x1 = x + (1 - k) * 24 * direction
            landed = max(0.0, 1 - (now - card.born) / 0.8)  # the card glows briefly where the firefly landed
            self._round(x1, y, x1 + cw, y + ch, 14, blend(BG, SURFACE, k), blend(BG, FIREFLY, landed * 0.7))
            self.c.create_oval(x1 + 16, y + 18, x1 + 24, y + 26, fill=blend(BG, accent, k), width=0, tags="live")
            room = cw - 34 - (70 if card.kind == "timer" else 34)
            self._text(x1 + 34, y + 12, self.fit(card.title, 12, room, self.font), 12, blend(BG, TEXT, k),
                       font=self.font)
            if card.kind == "timer":
                left_s = card.ends - now
                self._text(x1 + cw - 16, y + 10, countdown(left_s), 16, blend(BG, AMBER, k), "ne", font=self.font)
                frac = 1 - left_s / card.total if card.total else 0
                self.c.create_line(x1 + 34, y + ch - 16, x1 + cw - 16, y + ch - 16, fill=blend(BG, LINE, k), width=3,
                                   capstyle="round", tags="live")
                self.c.create_line(x1 + 34, y + ch - 16, x1 + 34 + (cw - 50) * min(1, max(0.01, frac)), y + ch - 16,
                                   fill=blend(BG, AMBER, k), width=3, capstyle="round", tags="live")
            for i, line in enumerate(card.lines):
                linked = i < len(card.links)
                tag = f"link_{card.key}_{i}"
                self._text(x1 + 34, y + 38 + 21 * i, self.fit(line, 10, cw - 50), 10,
                           blend(BG, CYAN if linked else DIM, k),
                           tag=("live", tag) if linked else "live")
                if linked and tag not in self.bound:
                    self.bound.add(tag)
                    self.c.tag_bind(tag, "<Button-1>", lambda e, p=card.links[i]: self.open_link(p))
                    self.c.tag_bind(tag, "<Enter>", lambda e: self.c.configure(cursor="hand2"))
                    self.c.tag_bind(tag, "<Leave>", lambda e: self.c.configure(cursor=""))
            if card.side == "right" or card.key.startswith("task:"):
                tag = f"x_{card.key}"
                self._text(x1 + cw - 14, y + 10, "×", 13, blend(BG, FAINT, k), "ne", tag=("live", tag))
                if tag not in self.bound:
                    self.bound.add(tag)
                    self.c.tag_bind(tag, "<Button-1>", lambda e, key=card.key: self.close_card(key))
            y += (ch + 12) * k

    def _conversation(self, w, h, cx) -> None:
        """The latest lines of the conversation, under the input."""
        ov = self.ov
        top, bottom = int(h * 0.72), int(h * 0.865)
        width = int(w * 0.42)
        rows = self.feed_rows()
        if ov.pending_confirm:
            rows.append(("", DIM, "Press Enter to allow it, or Esc to say no.", AMBER))
        if not rows:
            self._text(cx, top + 4, f"Type here, or hold {ov.hotkey_label or 'the hotkey'} and talk.", 10, FAINT, "n")
            return
        for icon, icon_color, text, color in reversed(rows):  # newest at the bottom
            item = self._text(cx - width / 2 + 22, bottom, text, 11, color, "sw")
            self.c.itemconfigure(item, width=width - 22)
            box = self.c.bbox(item)
            if box[1] < top:
                self.c.delete(item)
                break
            if icon:
                self._text(cx - width / 2, box[1], icon, 11, icon_color)
            bottom = box[1] - 4


def run_standalone(cfg: dict) -> int:
    """`toby hud` while Toby is asleep: just the HUD, in this process."""
    root = tk.Tk()
    root.withdraw()
    Hud(root, cfg, on_close=root.destroy)
    root.mainloop()
    return 0
