"""Small rounded widgets for the bar. Plain tkinter only draws rectangles, so these
draw a rounded shape on a Canvas and put the text (or an Entry) on top.

The rounded-rectangle trick: a polygon with doubled corner points and smooth=True.
Tk turns it into curves, so the corners come out round.
"""

from __future__ import annotations

import tkinter as tk
import tkinter.font as tkfont

from . import theme, winapi


def round_rect(canvas: tk.Canvas, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, **kw)


KEYS = "TobyKeys"  # whatever has this in its bindtags is a button for the keyboard too; the bar binds the keys (overlay._bind)


def pressable(widget: tk.Widget, command, ring: bool = True) -> None:
    """Make this a button: click it, or Tab to it and press Enter or Space. ring: a line around it while it has the keyboard."""
    widget.press = command
    widget.bindtags((KEYS, *widget.bindtags()))
    widget.configure(takefocus=1, cursor="hand2")
    if ring:
        widget.configure(highlightthickness=1, highlightbackground=widget.master.cget("bg"), highlightcolor=theme.TITLE)
    widget.bind("<Button-1>", lambda e: command())


class Chip(tk.Canvas):
    """A rounded, clickable pill: a suggestion or a small button."""

    def __init__(self, parent, text: str, command, *, bg: str, fill: str, hover: str, fg: str,
                 font, height: int, padx: int, outline: str = ""):
        width = tkfont.Font(font=font).measure(text) + 2 * padx
        super().__init__(parent, width=width, height=height, bg=bg, highlightthickness=0)
        self.fill, self.hover = fill, hover
        self.shape = round_rect(self, 1, 1, width - 1, height - 1, height // 2,
                                fill=fill, outline=outline or fill)
        self.create_text(width / 2, height / 2, text=text, fill=fg, font=font)
        self.bind("<Enter>", lambda e: self.itemconfigure(self.shape, fill=self.hover))
        self.bind("<Leave>", lambda e: self.itemconfigure(self.shape, fill=self.fill))
        self.bind("<FocusIn>", lambda e: self.itemconfigure(self.shape, outline=theme.TITLE))
        self.bind("<FocusOut>", lambda e: self.itemconfigure(self.shape, outline=outline or fill))
        pressable(self, command, ring=False)


HOLE = "#010203"  # this color is see-through


def look_only(root: tk.Tk, **look) -> tk.Toplevel:
    """A see-through window over other apps, still hidden. Only to look at: clicks go through it, and it never
    takes the keyboard."""
    win = tk.Toplevel(root, bg=HOLE, **look)
    win.withdraw()
    win.overrideredirect(True)
    win.attributes("-topmost", True, "-transparentcolor", HOLE)
    win.update_idletasks()
    winapi.click_through(int(win.frame(), 16))
    return win


class Outline:
    """A frame around something in another app."""

    GAP, LINE = 4, 3

    def __init__(self, root: tk.Tk, color: str):
        self.root, self.color = root, color
        self.win: tk.Toplevel | None = None
        self.rect = None

    def show(self, rect: tuple[int, int, int, int] | None) -> None:
        """Around this part of the screen (left, top, right, bottom), or None: nowhere."""
        if rect == self.rect:
            return
        self.rect = rect
        if not rect:
            self.win.withdraw()
            return
        if not self.win:
            self.win = look_only(self.root, highlightthickness=self.LINE, highlightbackground=self.color,
                                 highlightcolor=self.color)
        left, top, right, bottom = rect
        edge = self.GAP + self.LINE
        # "+-5" is 5 pixels left of the main screen; "-5" would count from its right side
        self.win.geometry(f"{right - left + 2 * edge}x{bottom - top + 2 * edge}+{left - edge}+{top - edge}")
        self.win.deiconify()


class InputBox(tk.Canvas):
    """A rounded text field: an Entry sitting on a rounded background, with a
    placeholder and a small hint on the right. The outline lights up on focus."""

    def __init__(self, parent, *, bg: str, fill: str, outline: str, focus_outline: str, fg: str,
                 hint_fg: str, insert: str, font, hint_font, height: int, radius: int, padx: int,
                 hint: str = "", on_hint=None):
        super().__init__(parent, height=height, bg=bg, highlightthickness=0, cursor="xterm")
        self.on_hint = on_hint
        self.hint_color = hint_fg
        self.fill, self.outline, self.focus_outline = fill, outline, focus_outline
        self.radius, self.padx, self.hint, self.hint_font, self.hint_fg = radius, padx, hint, hint_font, hint_fg
        self.entry = tk.Entry(self, bg=fill, fg=fg, insertbackground=insert, relief="flat", bd=0,
                              font=font, highlightthickness=0, insertwidth=2)
        self.placeholder = tk.Label(self, text="", fg=hint_fg, bg=fill, font=font, cursor="xterm")
        self._focused = False
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.placeholder.bind("<Button-1>", lambda e: self.entry.focus_set())
        self.entry.bind("<FocusIn>", lambda e: self._set_focus(True), add="+")
        self.entry.bind("<FocusOut>", lambda e: self._set_focus(False), add="+")

    def _set_focus(self, on: bool) -> None:
        self._focused = on
        self.itemconfigure("shape", outline=self.focus_outline if on else self.outline)

    def _draw(self) -> None:
        w, h = self.winfo_width(), int(self["height"])
        if w < 20:
            return
        self.delete("all")
        round_rect(self, 1, 1, w - 1, h - 1, self.radius, fill=self.fill,
                   outline=self.focus_outline if self._focused else self.outline, width=1, tags="shape")
        hint_w = 0
        if self.hint:
            hint_w = tkfont.Font(font=self.hint_font).measure(self.hint) + self.padx
            self.create_text(w - self.padx, h / 2, text=self.hint, fill=self.hint_color, font=self.hint_font,
                             anchor="e", tags="hint")
            if self.on_hint:
                self.tag_bind("hint", "<Button-1>", lambda e: (self.on_hint(), "break")[1])
                self.tag_bind("hint", "<Enter>", lambda e: self.configure(cursor="hand2"))
                self.tag_bind("hint", "<Leave>", lambda e: self.configure(cursor="xterm"))
        self.create_window(self.padx, h / 2, window=self.entry, anchor="w",
                           width=max(40, w - 2 * self.padx - hint_w))
        self.show_placeholder(bool(self.placeholder.cget("text")) and not self.entry.get())

    def set_hint(self, text: str, color: str | None = None) -> None:
        """Change the icon on the right (e.g. mic → red mic while recording)."""
        self.hint, self.hint_color = text, color or self.hint_fg
        self._draw()

    def set_placeholder(self, text: str) -> None:
        self.placeholder.configure(text=text)
        self.show_placeholder(not self.entry.get())

    def show_placeholder(self, show: bool) -> None:
        if show:
            self.placeholder.place(in_=self.entry, x=0, rely=0.5, anchor="w")
        else:
            self.placeholder.place_forget()
