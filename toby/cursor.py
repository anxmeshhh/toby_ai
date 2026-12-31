"""Toby's own little cursor: it glides to the button or box Toby is about to use, so you see where it works.
It's off until you turn on "Show me first" in Settings (driving.show_first).

It isn't a mouse. Your own mouse never moves, clicks go through the cursor, and it never takes the keyboard.
Each task that works on the screen has one, with its name and its own color (driving.pointers() says where).
There is one keyboard, so only one types at a time: the others line up under its cursor, marked "waiting". When the job is over the cursor stays a
moment, because the next step often follows soon, and then it fades.

The bar calls show() on the window's thread: 60 times a second while one glides, else 25.
"""

from __future__ import annotations

import textwrap
import time
import tkinter as tk
import tkinter.font as tkfont

from . import driving, theme, winapi
from .widgets import HOLE, look_only, round_rect

GLIDE = 0.35  # seconds from one spot to the next; shorter than driving.POINT, so it's there before Toby presses
APPEAR, FADE = 0.15, 0.4  # seconds
LINGER = 3.0  # seconds it stays after a job, for the next step
ARROW = [(0, 0), (0, 17), (4, 13), (7, 20), (10, 19), (7, 12), (13, 12)]


class Cursor:
    def __init__(self, root: tk.Tk, scale: float, font: str, spot: tuple[int, int], start=None):
        self.scale, self.font = scale * 1.2, tkfont.Font(root, (font, 9))
        self.win = look_only(root)
        self.canvas = tk.Canvas(self.win, bg=HOLE, highlightthickness=0)
        self.canvas.pack()
        self.born, self.gone = time.time(), 0.0  # gone: when its job was over
        self.start, self.spot = start or spot, spot  # it glides from start to spot
        self.left = self.born  # when it left start
        self.look: tuple | None = None
        self.drawn: tuple | None = None

    def draw(self, name: str, color: str, arrow: bool = True) -> None:
        if (name, color, arrow) == self.look:
            return
        self.look = name, color, arrow
        c, s = self.canvas, self.scale
        c.delete("all")
        if arrow:
            c.create_polygon([(1 + x * s, 1 + y * s) for x, y in ARROW], fill=color, outline=theme.BG, width=max(1, s))
        x, y, pad = round(12 * s), round(18 * s), round(6 * s)
        right, bottom = x + self.font.measure(name) + 2 * pad, y + self.font.metrics("linespace") + pad
        round_rect(c, x, y, right, bottom, pad, fill=color, outline=theme.BG)
        c.create_text((x + right) / 2, (y + bottom) / 2, text=name, fill=theme.BG, font=self.font)
        c.configure(width=right + 2, height=bottom + 2)
        self.row = bottom - y + pad // 2  # how far below it the next one in line goes

    def go(self, spot: tuple[int, int], now: float) -> None:
        if spot != self.spot:
            self.start, self.spot, self.left = self.where(now), spot, now

    def where(self, now: float) -> tuple[int, int]:
        """The tip: quick at first, slowing down as it gets there."""
        k = 1 if winapi.less_motion() else 1 - (1 - min(1.0, max(0.0, (now - self.left) / GLIDE))) ** 3
        return tuple(round(a + (b - a) * k) for a, b in zip(self.start, self.spot))

    def moving(self, now: float) -> bool:
        return self.start != self.spot and now - self.left < GLIDE and not winapi.less_motion()

    def solid(self, now: float) -> float:
        """1 = fully there, 0 = faded away."""
        fading = (now - self.gone - LINGER) / FADE if self.gone else 0.0
        if winapi.less_motion():
            return float(fading <= 0)
        return round(min(1.0, (now - self.born) / APPEAR, 1 - max(0.0, fading)), 2)

    def place(self, now: float) -> None:
        x, y = self.where(now)
        place = x - 1, y - 1, max(0.0, self.solid(now))
        if place != self.drawn:
            self.win.geometry(f"+{place[0]}+{place[1]}")  # "+-5" is 5 pixels left of the main screen
            self.win.attributes("-alpha", place[2])
            if not self.drawn:
                self.win.deiconify()
            self.drawn = place


def name(task, private: bool = False) -> str:
    """private: others can see your screen, so they get a number and not what you asked."""
    if private and task:
        return f"Task {task.id}"
    return textwrap.shorten(task.text, 32, placeholder="…") if task and task.text.strip() else "Toby"


class Cursors:
    def __init__(self, root: tk.Tk, scale: float, font: str):
        self.root, self.scale, self.font = root, scale, font
        self.all: dict = {}  # a task's id, or the job itself if there's no task: its cursor

    def show(self, private: bool = False) -> bool:
        """True while a cursor is still on its way: then call again sooner, for a smooth glide."""
        now, here = time.time(), set()
        for drive, spot, line in driving.pointers():
            key = drive.task.id if drive.task else drive
            here.add(key)
            cursor = self.all.get(key)
            if not cursor:
                # from where your mouse is, as a hand would come: it doesn't pop up at the button
                cursor = self.all[key] = Cursor(self.root, self.scale, self.font, spot, winapi.mouse_at())
            cursor.gone = 0.0
            state = " · your turn" if drive.handed else " · waiting" if line or drive.yours else ""
            cursor.draw(name(drive.task, private) + state, theme.task_color(drive.task.id if drive.task else 1), arrow=not line)
            cursor.go((spot[0], spot[1] + line * cursor.row), now)
        for key, cursor in list(self.all.items()):
            if key not in here:
                cursor.gone = cursor.gone or now
            if cursor.gone and cursor.solid(now) <= 0:
                cursor.win.destroy()
                del self.all[key]
            else:
                cursor.place(now)
        return any(c.moving(now) for c in self.all.values())
