"""Toby's HUD: a full-screen, live system dashboard with a spinning "reactor".

It is Toby's main screen: type or hold the hotkey and talk right here. Replies,
actions and Allow/Deny show under the reactor, and the reactor reacts to Toby's
mood (spins fast while thinking, pulses with your voice while listening).
The HUD doesn't run anything itself: it reads the bar's state every frame and hands
what you type to the bar, so brain, tools, voice and safety are shared.
Open: hotkey tap, /hud, the Dashboard chip, or `toby hud`. Esc hides it.

Two drawing layers keep it smooth on a plain tk Canvas:
  static  frame, titles, launch buttons: drawn once
  live    numbers, gauges, graphs, reactor: redrawn ~30 times a second

Every number on screen eases toward its real value (shown += (real - shown) * 0.12
per frame), so values count up when the HUD opens and glide when they change.
"""

from __future__ import annotations

import collections
import datetime as dt
import math
import os
import time
import tkinter as tk
import webbrowser
from tkinter import font as tkfont

import psutil

from . import __version__, bug, config, memory

BG, PANEL, LINE, FAINT = "#03101a", "#061925", "#0e3142", "#123a4c"
DIM, TEXT, CYAN, GLOW, AMBER, RED = "#4b8aa0", "#d4f1ff", "#5fd7ff", "#1d8fbf", "#f5b45b", "#ff6b6b"
FPS_MS = 33
HISTORY = 90  # samples kept for the graphs (one per second)
# How the reactor behaves in each of Toby's moods: (spin speed, arc color)
MOODS = {"idle": (1.0, GLOW), "thinking": (4.0, CYAN), "working": (2.6, CYAN), "talking": (1.6, CYAN),
         "listening": (0.8, CYAN), "happy": (1.6, "#5fd787"), "error": (0.6, RED), "sleeping": (0.2, FAINT)}
MOOD_LABEL = {"thinking": "THINKING", "working": "WORKING", "talking": "SPEAKING", "listening": "LISTENING",
              "happy": "DONE", "error": "PROBLEM", "sleeping": "GOING TO SLEEP"}
ICONS = {"terminal": "\uE756", "browser": "\uE774", "files": "\uE8B7", "monitor": "\uE9D2"}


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


def spaced(text: str) -> str:
    """Letter-spacing, which tk fonts can't do."""
    return " ".join(text)


def ease(k: float) -> float:
    return 1 - (1 - min(1.0, max(0.0, k))) ** 3


class Hud:
    def __init__(self, root: tk.Misc, cfg: dict, on_close=None, ov=None):
        self.cfg, self.on_close, self.ov = cfg, on_close, ov  # ov: the running bar (None when standalone)
        self.win = tk.Toplevel(root, bg=BG)
        self.win.attributes("-alpha", 0.0)  # invisible first, then fade in (no flash)
        self.win.title("Toby HUD")
        self.win.attributes("-fullscreen", True)
        self.win.bind("<Escape>", self._on_escape)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        families = set(tkfont.families(self.win))
        self.font = next((f for f in ("Bahnschrift", "Segoe UI") if f in families), "TkDefaultFont")
        self.light = next((f for f in ("Bahnschrift Light", "Segoe UI Light") if f in families), self.font)
        self.icons = next((f for f in ("Segoe Fluent Icons", "Segoe MDL2 Assets") if f in families), self.font)
        self.c = tk.Canvas(self.win, bg=BG, highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.alive, self.opened, self.closing = True, time.time(), 0.0
        self.phase, self.last_t = 0.0, time.time()
        self.frame_no, self.known = 0, []
        self.entry = None
        if ov is not None:
            self.entry = tk.Entry(self.c, bg=PANEL, fg=TEXT, insertbackground=CYAN, relief="flat",
                                  font=(self.font, 14), highlightthickness=0, bd=0)
            self.entry.bind("<Return>", self._on_enter)
        self.data = sample()
        self.cpu_hist = collections.deque([0.0] * HISTORY, maxlen=HISTORY)
        self.net_hist = collections.deque([0.0] * HISTORY, maxlen=HISTORY)
        self.shown: dict[str, float] = collections.defaultdict(float)
        self.size = (0, 0)
        self.focus()
        self._sample()
        self._frame()

    # ------------------------------------------------------------------ loop -------

    def _sample(self) -> None:
        if not self.alive:
            return
        self.data = sample(self.data)
        self.cpu_hist.append(self.data["cpu"])
        self.net_hist.append(self.data["down"])
        self.win.after(1000, self._sample)

    def _frame(self) -> None:
        if not self.alive:
            return
        w, h = self.c.winfo_width(), self.c.winfo_height()
        if w < 50:
            w, h = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        if (w, h) != self.size:
            self.size = (w, h)
            self.c.delete("all")
            self._static(w, h)
        t = time.time() - self.opened
        intro = ease(t / 1.1)
        self.phase += (time.time() - self.last_t) * MOODS.get(self.mood, MOODS["idle"])[0]
        self.last_t = time.time()
        if self.closing:
            alpha = 1 - (time.time() - self.closing) / 0.25
            if alpha <= 0:
                return self._destroy()
        else:
            alpha = min(1.0, t / 0.35)
        self.win.attributes("-alpha", max(0.0, alpha))
        for key in ("cpu", "mem", "disk", "bat", "down"):  # numbers glide toward the real value
            real = self.data[key] or 0
            self.shown[key] += (real - self.shown[key]) * (0.12 if intro >= 1 else 0.06)
        self.frame_no += 1
        self.c.delete("live")
        self._live(w, h, t, intro)
        self.win.after(FPS_MS, self._frame)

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
            self.ov._on_escape()  # deny / stop listening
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

    def close(self) -> None:
        if not self.closing:
            self.closing = time.time()

    def _destroy(self) -> None:
        self.alive = False
        self.win.destroy()
        if self.on_close:
            self.on_close()

    # ------------------------------------------------------------------ layout -----

    def _layout(self, w: int, h: int) -> dict:
        m = int(w * 0.035)
        pw, ph = int(w * 0.21), int(h * 0.19)
        top, gap = int(h * 0.22), int(h * 0.04)
        ys = [top + i * (ph + gap) for i in range(3)]
        return {"m": m, "pw": pw, "ph": ph, "ys": ys, "left": m, "right": w - m - pw,
                "cx": w // 2, "cy": int(h * 0.42), "R": int(min(w * 0.13, h * 0.2))}

    def _text(self, x, y, text, size, color=TEXT, anchor="nw", light=False, tag="live", font=None):
        return self.c.create_text(x, y, text=text, fill=color, anchor=anchor, tags=tag,
                                  font=(font or (self.light if light else self.font), size))

    def _static(self, w: int, h: int) -> None:
        L, S = self._layout(w, h), "static"
        m = L["m"]
        # header
        self._text(m, int(h * 0.04), "TOBY  /  DESKTOP", 9, DIM, tag=S)
        title = self._text(m, int(h * 0.065), spaced("T.O.B.Y."), 34, CYAN, light=True, tag=S)
        self._text(m + 2, int(h * 0.135), spaced("PERSONAL COMMAND SYSTEM"), 9, DIM, tag=S)
        px = max(2, h // 300)  # the live beetle next to the title; cells recolored each frame
        bx, by = self.c.bbox(title)[2] + 24, int(h * 0.06)
        self.cells = [[self.c.create_rectangle(bx + x * px, by + y * px, bx + x * px + px, by + y * px + px,
                                               fill=BG, width=0, tags=S) for x in range(bug.WIDTH)]
                      for y in range(bug.HEIGHT)]
        self.cell_colors = [[BG] * bug.WIDTH for _ in range(bug.HEIGHT)]
        # panels
        titles = (("COMPUTE", "MEMORY", "STORAGE"), ("POWER RESERVE", "NETWORK I/O", "SESSION"))
        for x, names in ((L["left"], titles[0]), (L["right"], titles[1])):
            for y, name in zip(L["ys"], names):
                self._panel(x, y, L["pw"], L["ph"], name)
        # reactor tick ring
        cx, cy, R = L["cx"], L["cy"], L["R"]
        for i in range(120):
            a = math.radians(i * 3)
            r1 = R * (1.08 if i % 10 else 1.04)
            self.c.create_line(cx + R * 1.12 * math.cos(a), cy + R * 1.12 * math.sin(a),
                               cx + r1 * math.cos(a), cy + r1 * math.sin(a),
                               fill=GLOW if i % 10 == 0 else FAINT, width=1, tags=S)
        self._text(cx, cy - R * 1.32, spaced("SYSTEM REACTOR"), 10, DIM, "s", tag=S)
        if self.entry:
            iw, ih, iy = int(w * 0.34), int(h * 0.05), int(h * 0.69)
            self.c.create_rectangle(cx - iw / 2, iy, cx + iw / 2, iy + ih, fill=PANEL, outline=GLOW, tags=S)
            self.c.create_text(cx - iw / 2 + 16, iy + ih / 2, text="›", fill=CYAN, font=(self.font, 16),
                               anchor="w", tags=S)
            self.c.create_window(cx - iw / 2 + 34, iy + ih / 2, window=self.entry, anchor="w",
                                 width=iw - 50, tags=S)
        else:
            self._text(cx, cy + R * 1.22, spaced("LOCAL TELEMETRY") + "   ·   " + spaced("ONLINE"), 9, DIM, "n",
                       tag=S)
        # launch buttons
        names = (("terminal", "TERMINAL", "Command line"), ("browser", "BROWSER", "Explore the web"),
                 ("files", "FILES", "Your workspace"), ("monitor", "MONITOR", "Task Manager"))
        span = int(w * 0.09)
        by = int(h * 0.9)
        for i, (key, label, sub) in enumerate(names):
            bx = cx + (i - 1.5) * span
            r = int(h * 0.026)
            tag = f"btn_{key}"
            self.c.create_oval(bx - r, by - r, bx + r, by + r, fill=PANEL, outline=LINE, width=1.5,
                               tags=(S, tag, tag + "_ring"))
            self._text(bx, by, ICONS[key], 15, CYAN, "center", tag=(S, tag), font=self.icons)
            self._text(bx, by + r + 10, spaced(label), 8, TEXT, "n", tag=(S, tag))
            self._text(bx, by + r + 26, sub, 7, DIM, "n", tag=(S, tag))
            self.c.tag_bind(tag, "<Enter>", lambda e, t=tag: (self.c.itemconfigure(t + "_ring", outline=CYAN),
                                                               self.c.configure(cursor="hand2")))
            self.c.tag_bind(tag, "<Leave>", lambda e, t=tag: (self.c.itemconfigure(t + "_ring", outline=LINE),
                                                               self.c.configure(cursor="")))
            self.c.tag_bind(tag, "<Button-1>", lambda e, k=key: self.launch(k))
        # footer
        self._text(m, h - m, f"TOBY  /  v{__version__}", 8, DIM, "sw", tag=S)
        self._text(w - m, h - m, "ESC TO HIDE   ·   TAP THE HOTKEY TO BRING ME BACK", 8, DIM, "se", tag=S)

    def _panel(self, x, y, w, h, title) -> None:
        S, k = "static", 10
        self.c.create_rectangle(x, y, x + w, y + h, fill=PANEL, outline="", tags=S)
        for (ax, ay, dx, dy) in ((x, y, 1, 1), (x + w, y, -1, 1), (x, y + h, 1, -1), (x + w, y + h, -1, -1)):
            self.c.create_line(ax, ay + dy * k, ax, ay, ax + dx * k, ay, fill=GLOW, width=1.5, tags=S)
        self.c.create_rectangle(x + 14, y + 17, x + 28, y + 19, fill=CYAN, width=0, tags=S)
        self._text(x + 36, y + 11, spaced(title), 8, CYAN, tag=S)
        self.c.create_line(x + 14, y + 32, x + w - 14, y + 32, fill=LINE, tags=S)

    # ------------------------------------------------------------------ live -------

    def _live(self, w: int, h: int, t: float, intro: float) -> None:
        L, d, s = self._layout(w, h), self.data, self.shown
        m, pw, ph, (y1, y2, y3) = L["m"], L["pw"], L["ph"], L["ys"]
        now = dt.datetime.now()
        # header: link status + clock
        linked = bool(config.api_key(self.cfg))
        blink = CYAN if int(t * 2) % 2 else GLOW
        self.c.create_oval(w / 2 - 70, int(h * 0.07) - 3, w / 2 - 64, int(h * 0.07) + 3, fill=blink, width=0,
                           tags="live")
        self._text(w / 2 - 56, int(h * 0.07), spaced("LIVE LINK") + "  /  " + ("GROQ" if linked else "LOCAL"),
                   9, DIM, "w")
        self._text(w - m, int(h * 0.05), now.strftime("%H:%M"), 34, TEXT, "ne", light=True)
        self._text(w - m, int(h * 0.125), now.strftime("%a %d %b %Y").upper(), 9, DIM, "ne")

        # left column
        L0 = L["left"]
        self._big(L0 + 16, y1 + 44, f"{s['cpu']:.1f}%", "CPU LOAD")
        self._spark(L0 + 16, y1 + ph - 22, pw - 32, ph * 0.32, self.cpu_hist, 100)
        self._text(L0 + 16, y1 + ph - 12, f"{psutil.cpu_count()} CORES  ·  PROCESSOR ACTIVITY", 7, DIM, "w")
        self._gauge_panel(L0, y2, pw, ph, s["mem"], f"{d['mem_used'] / 2**30:.1f} GiB",
                          f"OF {d['mem_total'] / 2**30:.1f} GiB IN USE", CYAN)
        self._gauge_panel(L0, y3, pw, ph, s["disk"], f"{d['disk_free'] / 1e9:.0f} GB", "FREE  ·  HOME DRIVE", CYAN)

        # right column
        R0 = L["right"]
        if d["bat"] is None:
            self._gauge_panel(R0, y1, pw, ph, 100, "AC POWER", "NO BATTERY", CYAN)
        else:
            low = d["bat"] < 20 and not d["plugged"]
            state = "CHARGING" if d["plugged"] and d["bat"] < 100 else "PLUGGED IN" if d["plugged"] else "ON BATTERY"
            self._gauge_panel(R0, y1, pw, ph, s["bat"], state, "BATTERY CAPACITY", RED if low else AMBER)
        value, unit = speed(s["down"])
        self._big(R0 + 16, y2 + 44, f"↓ {value}", unit)
        peak = max(max(self.net_hist), 50_000)
        self._spark(R0 + 16, y2 + ph - 22, pw - 32, ph * 0.32, self.net_hist, peak)
        up, up_unit = speed(d["up"])
        self._text(R0 + 16, y2 + ph - 12, f"UPLOAD  {up} {up_unit}", 7, DIM, "w")
        self._big(R0 + 16, y3 + 44, duration(d["uptime"]), "")
        self._text(R0 + 16, y3 + ph - 12, f"UPTIME  ·  {(config.user_name(self.cfg) or 'you').upper()}", 7, DIM, "w")
        if self.frame_no % 30 == 1:  # memory.json read about once a second
            self.known = memory.facts()
        if self.known:
            latest = self.known[-1]["fact"]
            self._text(R0 + 16, y3 + ph * 0.62, f"I REMEMBER {len(self.known)}  ·  {latest[:38]}"
                       + ("…" if len(latest) > 38 else ""), 7, CYAN, "w")

        self._reactor(L["cx"], L["cy"], L["R"], t, intro)
        rows = bug.frame(self.mood, t, self.level)
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                c = bug.PALETTE.get(ch, BG)
                if self.cell_colors[y][x] != c:
                    self.cell_colors[y][x] = c
                    self.c.itemconfigure(self.cells[y][x], fill=c)
        if self.ov:
            self._conversation(w, h, L["cx"], L["cy"] + L["R"] * 1.18)
        if intro < 1:  # boot scan line sweeping down the screen
            y = intro * h
            self.c.create_line(0, y, w, y, fill=GLOW, width=2, tags="live")
            self.c.create_line(0, y - 6, w, y - 6, fill=LINE, width=1, tags="live")

    def _big(self, x, y, value, unit) -> None:
        item = self._text(x, y, value, 24, TEXT, light=True)
        if unit:
            box = self.c.bbox(item)
            self._text(box[2] + 8, box[3] - 6, unit, 8, DIM, "sw")

    def _spark(self, x, y, w, h, values, top) -> None:
        pts = []
        for i, v in enumerate(values):
            pts += [x + w * i / (len(values) - 1), y - h * min(1.0, v / top)]
        self.c.create_polygon(x, y, *pts, x + w, y, fill="#082a3a", outline="", tags="live")
        self.c.create_line(*pts, fill=CYAN, width=1.5, tags="live")

    def _gauge_panel(self, x, y, w, h, pct, value, caption, color) -> None:
        r = min(h * 0.28, w * 0.15)
        gx, gy = x + 16 + r, y + 32 + (h - 32) / 2
        self._ring(gx, gy, r, pct / 100, color, 5)
        self._text(gx, gy, f"{pct:.0f}%", 11, TEXT, "center")
        self._text(gx + r + 18, gy - 4, value, 20, TEXT, "sw", light=True)
        self._text(gx + r + 18, gy + 6, caption, 7, DIM, "nw")

    def _ring(self, x, y, r, frac, color, width, start=90.0) -> None:
        self.c.create_oval(x - r, y - r, x + r, y + r, outline=FAINT, width=width, tags="live")
        if frac > 0.002:
            self.c.create_arc(x - r, y - r, x + r, y + r, start=start, extent=-359.9 * min(frac, 1.0),
                              style="arc", outline=color, width=width, tags="live")

    def _reactor(self, cx, cy, R, t, intro) -> None:
        s, d = self.shown, self.data
        box = lambda r: (cx - r, cy - r, cx + r, cy + r)  # noqa: E731
        color = MOODS.get(self.mood, MOODS["idle"])[1]
        ph = self.phase
        if self.level:  # listening: a ring that swells with your voice
            r = R * (0.62 + 0.3 * self.level)
            self.c.create_oval(*box(r), outline=CYAN, width=2 + 4 * self.level, tags="live")
        # outer spinning segments
        for i in range(3):
            self.c.create_arc(*box(R * 0.98), start=ph * 25 + i * 120, extent=55 * intro, style="arc",
                              outline=color, width=3, tags="live")
        # counter-rotating dashes
        for i in range(12):
            self.c.create_arc(*box(R * 0.86), start=-ph * 15 + i * 30, extent=14 * intro, style="arc",
                              outline=FAINT, width=6, tags="live")
        # CPU load arc with a soft glow underneath
        self._ring(cx, cy, R * 0.72, 0, CYAN, 10)
        frac = s["cpu"] / 100 * intro
        if frac > 0.002:
            for width, color in ((16, "#0b3d52"), (8, CYAN)):
                self.c.create_arc(*box(R * 0.72), start=90, extent=-359.9 * min(frac, 1), style="arc",
                                  outline=color, width=width, tags="live")
        # breathing pulse ring
        p = (t % 2.4) / 2.4
        shade = int(0x1d + (0x03 - 0x1d) * p), int(0x8f + (0x10 - 0x8f) * p), int(0xbf + (0x1a - 0xbf) * p)
        self.c.create_oval(*box(R * (0.5 + 0.12 * p)), outline="#%02x%02x%02x" % shade, width=2, tags="live")
        self.c.create_oval(*box(R * 0.5), outline=LINE, width=1, tags="live")
        # centre readout
        label = MOOD_LABEL.get(self.mood)
        self._text(cx, cy - R * 0.26, spaced(label) if label else spaced("COMPUTE ACTIVITY"), 7,
                   color if label else DIM, "center")
        self._text(cx, cy, f"{s['cpu']:.0f}", int(R * 0.22), TEXT, "center", light=True)
        self._text(cx, cy + R * 0.24, spaced("PROCESSOR LOAD"), 7, DIM, "center")
        bat = f"Battery {d['bat']:.0f}%" if d["bat"] is not None else "AC power"
        self._text(cx, cy - R * 1.24, f"Memory {s['mem']:.0f}%   ·   {bat}", 9, DIM, "s")

    def _conversation(self, w, h, cx, y) -> None:
        """Toby's status line, then the latest lines of the conversation under the input."""
        ov = self.ov
        status = ov.subtitle.cget("text")
        self._text(cx, y, status, 11, ov.subtitle.cget("fg"), "n")
        top, bottom = int(h * 0.75), int(h * 0.865)
        width = int(w * 0.42)
        rows = self.feed_rows()
        if ov.pending_confirm:
            rows.append(("", DIM, "Enter = allow   ·   Esc = deny", AMBER))
        if not rows:
            self._text(cx, top + 4, f"Type a command, or hold {ov.hotkey_label or 'the hotkey'} and talk",
                       9, DIM, "n")
            return
        for icon, icon_color, text, color in reversed(rows):  # newest at the bottom, older ones above
            item = self._text(cx - width / 2 + 22, bottom, text, 11, color, "sw")
            self.c.itemconfigure(item, width=width - 22)
            box = self.c.bbox(item)
            if box[1] < top:
                self.c.delete(item)
                break
            if icon:
                self._text(cx - width / 2, box[1], icon, 11, icon_color, "nw")
            bottom = box[1] - 4

    # ------------------------------------------------------------------ buttons ----

    def launch(self, key: str) -> None:
        try:
            if key == "terminal":
                try:
                    os.startfile("wt.exe")
                except OSError:
                    os.startfile("cmd.exe")
            elif key == "browser":
                webbrowser.open("https://www.google.com")
            elif key == "files":
                os.startfile(os.path.expanduser("~"))
            elif key == "monitor":
                os.startfile("taskmgr.exe")
        except OSError:
            return  # e.g. the user said no to Task Manager's admin prompt
        self.close()


def run_standalone(cfg: dict) -> int:
    """`toby hud` while Toby is asleep: just the HUD, in this process."""
    root = tk.Tk()
    root.withdraw()
    Hud(root, cfg, on_close=root.destroy)
    root.mainloop()
    return 0
