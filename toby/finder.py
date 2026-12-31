"""Ctrl+K on the main screen: one search for every page, setting and skill.

Type a word or two, move with the arrow keys, Enter opens the one that's lit, Esc closes. It only
shows you the place. It never runs a skill, changes a setting or answers a question.
"""

from __future__ import annotations

import tkinter as tk

from . import theme, tools

# The other words you might type for a page or a setting. Every row of /settings must be here (a test checks).
PAGES = {
    "overview": "home core", "skills": "tools abilities recipes setups", "approvals": "questions permissions ask auto off allow deny",
    "tasks": "queue running working done", "schedule": "timers calendar today", "usage": "tokens limits budget cost",
    "connections": "accounts gmail calendar drive docs sheets github notion slack outlook teams onedrive microsoft zoom sign in key", "log": "history undo export what did you do",
    "memory": "facts remember forget learned conversations", "config": "brain ollama smart unlimited auto offline voices kokoro phonon windows sample speed sound settings"}
SETTINGS = {
    "Your name": "call me", "Voice": "speak sound mute male female", "Mix in": "voice blend second",
    "Phonon": "voice download zoey easton",
    "Natural voice": "install kokoro offline", "Speed": "voice faster slower", "Quiet hours": "night silent",
    "Talk to Toby": "microphone hold key push", "Hands-free": "hey jarvis wake word listen", "Mic button": "microphone send", "After a question": "microphone opens listen answer conversation",
    "Dictate": "type speech write", "What's this?": "explain key window error screen", "Main screen": "hud bar dashboard", "Colors": "theme accent palette look",
    "After opening": "corner shrink mini",
    "Changes": "undo", "Messages": "ask allow before sending whatsapp countdown",
    "Allowed": "permissions remembered commands forget", "Pro mode": "coding agents claude", "Suggestions": "tips nudges never", "End-of-day chat": "evening talk",
    "Learning": "about you memory habits remember learn",
    "How he talks": "short long answers formal relaxed jokes humour tone personality",
    "Context": "file name in front ai knows it",
    "Left off": "continue windows session open yesterday restore",
    "In calls": "quiet meeting microphone disturb talk", "Fix offers": "memory disk full battery low close recycle bin dim",
    "Sounds": "beep tone ding chime notification quiet",
    "Morning": "briefing day weather calendar",
    "Starts talking": "chat first sometimes often chatty small talk", "No chats": "quiet hours", "Day wrap": "evening summary", "Rewind": "history record windows",
    "Page names": "rewind private", "Copied text": "clipboard history", "Screen shield": "share private hide",
    "Show me once": "record clicks teach", "Show me first": "outline before cursor pointer", "Watch me type": "slow letter by letter", "From phone": "handoff mail note", "Phone": "web app iphone android qr code connect", "ngrok": "phone download", "ngrok key": "phone token", "Web app": "phone address page", "Phone log": "what my phone did history", "New phone": "qr code connect scan iphone", "Promises": "reminder",
    "Private mode": "off record nothing sent kept microphone incognito", "Presenting": "share screen hide projector discord",
    "Meeting prep": "calendar card", "Hotkey": "keyboard shortcut ctrl space", "Brain": "model ai groq", "Daily tokens": "budget limit usage",
    "Groq key": "api password", "Updates": "new version install github"}
ROWS = 8


def everything(h) -> list[tuple[str, str, str, object]]:
    """(name, kind, more words, what opening it does)."""
    from .hud import PAGE_TITLES

    found = [(title.capitalize(), "PAGE", PAGES[page], lambda p=page: h.set_page(p)) for page, title in PAGE_TITLES]
    if h.ov:
        found += [(name, "SETTING", words, lambda n=name: open_setting(h, n)) for name, words in SETTINGS.items()]
    return found + [(name.replace("_", " ").capitalize(), "SKILL", tools.TOOLS[name]["schema"]["function"]["description"],
                     lambda n=name: _skill(h, n)) for name in tools.names(h.cfg)]


def search(items: list, typed: str) -> list:
    """The items that have every word you typed; a match in the name comes first."""
    words = typed.lower().split()
    hits = [i for i in items if all(w in f"{i[0]} {i[1]} {i[2]}".lower() for w in words)]
    return sorted(hits, key=lambda i: not all(w in i[0].lower() for w in words))


def open_setting(h, name: str) -> None:
    h.ov._show_settings(name)
    h.ov._appear()  # settings are in the bar: put it on top of the main screen
    h.ov._focus()


def _skill(h, name: str) -> None:
    h.sel_skill = name
    h.set_page("skills")


class Finder:
    """The search box over the main screen, drawn on its canvas."""

    def __init__(self, h):
        self.h, self.at = h, 0
        self.items = everything(h)
        self.entry = tk.Entry(h.c, bg=theme.PANEL, fg=theme.TEXT, insertbackground=theme.ACCENT, relief="flat",
                              font=(h.body, 15), highlightthickness=0, bd=0)
        # each one ends here ("break"): on the screen behind, Enter would mean yes to a waiting question
        for key, act in (("<Return>", self.open), ("<Escape>", self.close), ("<Down>", lambda: self.move(1)),
                         ("<Up>", lambda: self.move(-1)), ("<Control-k>", self.close), ("<Control-K>", self.close)):
            self.entry.bind(key, lambda e, act=act: (act(), "break")[1])
        self.entry.bind("<KeyRelease>", self._typed)
        self.entry.bind("<FocusOut>", lambda e: self.close(focus=False))
        self.typed = ""
        self.entry.focus_set()

    @property
    def hits(self) -> list:
        return search(self.items, self.entry.get())

    def _typed(self, _ev=None) -> None:
        if self.entry.get() != self.typed:
            self.typed, self.at = self.entry.get(), 0

    def move(self, by: int) -> None:
        self.at = (self.at + by) % max(1, len(self.hits))

    def open(self, n: int | None = None) -> None:
        self._typed()
        hits, n = self.hits, self.at if n is None else n
        if n < len(hits):
            self.close()
            hits[n][3]()

    def close(self, focus: bool = True) -> None:
        if self.h.finder is not self:
            return
        self.h.finder = None
        self.h.c.delete("finder")
        self.entry.destroy()
        if focus and self.h.entry:
            self.h.entry.focus_set()

    def draw(self, w: int, h: int) -> None:
        H, c, hits = self.h, self.h.c, self.hits
        x1, x2, y = w * 0.32, w * 0.68, h * 0.18
        first = max(0, self.at - ROWS + 1)
        shown = hits[first:first + ROWS]
        bottom = y + 62 + 34 * max(1, len(shown)) + 34
        c.create_rectangle(x1, y, x2, bottom, fill=theme.PANEL, outline=theme.ACCENT, tags="live")
        c.create_line(x1, y + 54, x2, y + 54, fill=theme.LINE, tags="live")
        if not c.find_withtag("finder"):  # the box you type in stays; the rest is drawn every frame
            c.create_window(x1 + 20, y + 27, window=self.entry, anchor="w", width=x2 - x1 - 40, tags="finder")
        if not hits:
            H._text(x1 + 20, y + 79, "Nothing found. Try a simpler word, like \u201cvoice\u201d or \u201cmail\u201d.", 10, theme.DIM, "w")
        for i, (name, kind, _, _) in enumerate(shown, first):
            ry, on, tag = y + 62 + 34 * (i - first), i == self.at, f"find_{i}"
            c.create_rectangle(x1 + 6, ry, x2 - 6, ry + 32, fill=theme.SURFACE if on else theme.PANEL, width=0, tags=("live", tag))
            if on:
                c.create_rectangle(x1 + 6, ry, x1 + 9, ry + 32, fill=theme.ACCENT, width=0, tags="live")
            H._text(x1 + 20, ry + 16, name, 11, theme.TITLE if on else theme.TEXT, "w", tag=("live", tag))
            H._text(x2 - 20, ry + 16, theme.spaced(kind), 7, theme.DIM, "e", font=H.font, tag=("live", tag))
            H._bind_once(tag, lambda i=i: H.finder and H.finder.open(i))
        H._text(x1 + 20, bottom - 16, f"{len(hits)} found   ↑ ↓ move   Enter opens   Esc closes", 9, theme.DIM, "w")
