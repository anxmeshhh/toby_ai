"""Toby on your screen: a floating, always-on-top bar with the beetle and an input box.

    ┌──────────────────────────────────────────────────────────────┐
    │  [beetle]   Ask Toby anything…                    ctrl+space │
    │ ━━━━━━━━━━━━━━━━━━ (scanner while thinking) ━━━━━━━━━━━━━━━━━│
    │             › open spotify                                    │
    │             ✓ opening spotify                                 │
    │             Spotify's open.                                   │
    └──────────────────────────────────────────────────────────────┘

How it runs:
  - `toby start` launches this file as its own windowless process
    (`pythonw -m toby overlay`), so the terminal is free again.
  - tkinter is single-threaded: only the main thread may touch widgets. Requests run on
    a worker thread (the network is slow), and the worker never touches widgets: it
    puts messages on `self.inbox`, which the main thread drains every 30 ms.
  - A third thread listens for the global hotkey (Ctrl+Space) with the Windows
    RegisterHotKey API, and also just posts a message.
  - `toby stop` drops ~/.toby/stop.signal; the bar checks for it and goes to sleep.
"""

from __future__ import annotations

import ctypes
import functools
import gc
import itertools
import json
import logging
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes
from pathlib import Path

import qrcode

from . import (
    ahead,
    automations,
    away,
    buddy,
    bug,
    carry,
    chat,
    clips,
    config,
    cursor,
    details,
    dictate,
    door,
    driving,
    ears,
    history,
    journal,
    knowledge,
    kokoro,
    learn,
    leftoff,
    living,
    manner,
    memory,
    minutes,
    moments,
    moonshine,
    morning,
    ngrok,
    orchestrator,
    orpheus,
    phone_files,
    phones,
    phonon,
    private,
    reminders,
    rewind,
    second,
    semantic,
    shield,
    showme,
    sounds,
    survive,
    tasks,
    theme,
    tools,
    turn,
    wake,
    web,
    winapi,
    wrap,
)
from .connectors import vault
from .core import Assistant, friendly, greeting, normalize
from .theme import AMBER as WARN
from .theme import (
    BADGE_LINE,
    BAR_W,
    BODY,
    DIM,
    FAINT,
    HEAD,
    HOVER,
    LINE,
    NO_FILL,
    NO_HOVER,
    PAD,
    SURFACE,
    YES_FILL,
    YES_HOVER,
    blend,
)
from .theme import MINT as OK
from .theme import PANEL as BG
from .theme import RED as ERR
from .theme import TEXT as FG
from .voice import QUIET_END, QUIET_START, Voice, gentle, late
from .widgets import KEYS, Chip, InputBox, Outline, pressable

log = logging.getLogger("toby")

ICON_FONTS = ("Segoe Fluent Icons", "Segoe MDL2 Assets")  # Windows' own icon fonts
ICON_GEAR, ICON_SHIELD, ICON_ENTER, ICON_MIC = "\uE713", "\uEA18", "\uE751", "\uE720"

SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
EXIT_WORDS = {"exit", "quit", "bye toby", "goodbye toby", "go to sleep", "stop toby", "shutdown toby"}
RECALL_DOC_MIN = 0.7  # documents must be clearly related to pop up on their own
WAKE_WAIT = 6  # seconds Toby waits for you to go on after "Hey Jarvis", or to answer his question
ECHO = 300  # milliseconds after his last word, so the mic doesn't hear himself
COLLAPSE_AFTER = 40  # seconds of quiet before the bar goes back to its welcome state
WINDOW_FILE = config.HOME / "window.json"
READY_SUBTITLE = "What can I do for you?"
READ_FIRST = 0.5  # seconds a question is on screen before Enter can say yes to it

# Shown on the welcome screen: (label, what it runs). All work without the AI.
SUGGESTIONS = (
    ("Open YouTube", "open youtube"),
    ("Dashboard", "/hud"),
    ("5-minute timer", "set a 5 minute timer"),
    ("Settings", "/settings"),
)
# The input's placeholder rotates through these.
EXAMPLES = ("open spotify", "set a 10 minute timer", "how's my battery?", "search youtube for lofi",
            "find my resume", "open downloads", "lock my pc")

# Hotkey choices: label → (modifier flags, virtual key). Ctrl+Space clashes with
# VS Code's "show suggestions", so the others are there to pick in /settings.
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x4000
HOTKEYS = {
    "ctrl+space": (MOD_CONTROL, 0x20),
    "ctrl+alt+space": (MOD_CONTROL | MOD_ALT, 0x20),
    "ctrl+shift+space": (MOD_CONTROL | MOD_SHIFT, 0x20),
    "alt+space": (MOD_ALT, 0x20),
    "ctrl+alt+t": (MOD_CONTROL | MOD_ALT, 0x54),
}
EXPLAIN_KEY, EXPLAIN = "Ctrl+Alt+W", (MOD_CONTROL | MOD_ALT, 0x57)
WHATS_THIS = "What's this on my screen? Explain it simply. If it's an error, say how to fix it."
WM_HOTKEY, WM_REREGISTER = 0x0312, 0x8001  # 0x8001 = WM_APP + 1, our own "hotkey changed" message

user32 = ctypes.windll.user32
user32.GetAsyncKeyState.restype = ctypes.c_short  # high bit set = key is down



def lifts(t: str) -> bool:
    """Whether these words (normalized) take a protection away at this PC, or say that you did your part here."""
    t = t.replace("’", "'")
    if private.asked(t) is False or shield.asked(t) is False:
        return True
    if chat.ON_RECORD.fullmatch(t) or rewind.ON.fullmatch(t) or rewind.INCLUDE.fullmatch(t) or moments.TALK.fullmatch(t):
        return True
    m = orchestrator.VERB.fullmatch(t)
    return driving.waits_for_you() and bool(driving.GO_ON.fullmatch(t) or orchestrator.FIRST.fullmatch(t)  # that wakes it up too
                                            or m and orchestrator.KINDS.get(m[1], m[1]) == "resume")


def find_related(text: str, inbox) -> None:
    """Worker thread: memories and documents related to a request, for the HUD's recall cards."""
    found = []
    try:
        for it in memory.related(text, k=2, only=memory.boxes(text)):
            if it.get("kind") == "chat" and it["text"].lower().startswith(f"you said: {text.lower()}"):
                continue  # the same request again isn't a memory worth showing
            found.append(("chat" if it.get("kind") == "chat" else "fact", it["text"], ""))
        for score, it in knowledge.search(text, "documents", k=2):
            if score >= RECALL_DOC_MIN:
                found.append(("document", it["text"], it["path"]))
    except Exception:
        log.exception("recall failed")
    if found:
        inbox.put(("related", found[:3]))


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def on_a_monitor(x: int, y: int) -> bool:
    """Is this screen point on any connected monitor?"""
    return bool(user32.MonitorFromPoint(_POINT(x, y), 0))  # 0 = MONITOR_DEFAULTTONULL


def _moved(at: str, minutes: int) -> str:
    """"18:00" moved by some minutes, never past midnight."""
    hour, minute = map(int, at.split(":"))
    now = max(30, min(23 * 60 + 30, hour * 60 + minute + minutes))
    return f"{now // 60:02}:{now % 60:02}"


class Overlay:
    # ================================================================ build ===========

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.inbox: queue.Queue = queue.Queue()
        self.voice: Voice | None = None
        self.hello_due = False  # the greeting waits for the voice to load
        self.sample_due = False  # and so does "Play sample"
        self.voice_news = ()  # (the voice that spoke last, one that broke, why the online one is silent), as shown
        self.voice_installing = False
        self.muted = False
        self.busy = False
        self.visible = True
        self.quitting = False
        self.pending_confirm = None  # (event, box, row) while asking allow/deny
        self.confirm_entry: dict | None = None  # the question that was put on the screen last
        self.confirm_hidden = False  # it doesn't say what it's about, because others may see the screen
        self.settings_buttons: list[tk.Label] = []
        self.confirm_since = 0.0  # when that question came up
        self.enter_down, self.enter_at = False, 0.0  # Enter is held; when it was last pressed
        self.actions: dict[int, dict] = {}
        self.action_ids = itertools.count(1)
        self.turn_ok = True
        self.activity = 0  # bumps on every interaction; used for auto-collapse
        self.history: list[str] = []
        self.history_pos = 0
        self.settings_open = False
        self.nudge_row: tk.Frame | None = None  # the Not now / Never buttons in the feed
        self._voices: list[str] | None = None
        self.recorder = ears.Recorder()
        self.results: list[tuple[str, dict, str]] = []  # finished tool calls, read by the HUD
        self.result_times: list[float] = []  # when each of those finished
        self.confirm_waiting: list[dict] = []  # Allow/Deny questions not answered yet (first one is on screen)
        self.decisions: list[dict] = config.decisions()  # answered ones
        self.related: list[list[tuple[str, str, str]]] = []  # recall results per request, read by the HUD
        self.runner = tasks.Runner(lambda text: self.assistant.handle(text), lambda t: self._post("task_done", t),
                                   again=lambda text: self.assistant.go_on(text), ahead=True)
        inbox, runner, waiting = self.inbox, self.runner, self.confirm_waiting
        # for your phone; closed until _apply_phone()
        self.door = door.Door(lambda *message: inbox.put(message), lambda: list(runner.tasks), runner.cancel, lambda: list(waiting),
                              lambda wav: ears.transcribe(cfg, wav), cfg)
        self.phone_ask: tuple[str, str] | None = None  # (phone, its id for that) while the bar does or answers what a phone asked
        self.quiet_reply = False  # this answer is for your phone, so he doesn't say it aloud
        self.phone_getting = False  # ngrok is on its way
        self.phone_code: tk.Canvas | None = None  # the QR code on the screen
        self.phone_question: tuple | None = None  # (answer, its buttons) while a new phone waits for your yes
        self.confirm_lock = threading.Lock()  # Allow/Deny prompts from different tasks take turns
        self.driving: tuple | None = None  # what the "Toby is driving" row shows: (the job or recording, why it's your turn)
        self.shown_steps: showme.Recording | None = None  # what you're showing Toby, or just showed it
        self.driving_opened = False  # the bar came up only for that
        self.dictating = False  # you're talking to another app: Toby neither speaks nor listens for its name
        self.dictation_opened = False  # the bar came up only to show that Toby is listening
        self.talk_source = ""  # "hold" (hotkey held), "click" (mic button), "wake" ("Hey Jarvis") or "answer" (Toby asked)
        self.answer_due = False  # Toby is asking something aloud: then the mic opens
        self.told = float("-inf")  # when a timer, a reminder or something unasked was last put on the bar
        self.wake: wake.Listener | None = None
        self.hotkey_vk = 0x20
        self.hotkey_label = "ctrl+space"
        self.explain_taken = False  # another app has the "What's this?" key
        self.bug_state, self.bug_since, self.bug_token = "sleeping", time.time(), 0
        self.still = False  # Windows' animation effects are off
        self.typing: dict | None = None
        self.thinking_since: float | None = None

        try:  # crisp text on high-DPI screens
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
        self.root = root = tk.Tk()
        root.withdraw()
        theme.use_palette(cfg.get("hud_palette", "cyan"), cfg.get("hud_accent", ""))
        theme.load_fonts()
        families = set(tkfont.families(root))
        self.head = next((f for f in HEAD if f in families), "TkDefaultFont")
        self.font = next((f for f in BODY if f in families), "TkDefaultFont")
        root.title("Toby")
        self.outline = Outline(root, theme.ACCENT)  # around what Toby is about to use
        driving.show_first = bool(cfg.get("show_first"))
        driving.watch_typing = bool(cfg.get("watch_typing", True))
        root.overrideredirect(True)  # no title bar, no taskbar button
        root.attributes("-topmost", True)
        root.attributes("-alpha", 0.0)
        root.configure(bg=LINE)
        root.report_callback_exception = lambda *exc: log.error("tk error", exc_info=exc)
        self.scale = root.winfo_fpixels("1i") / 96
        self.cursors = cursor.Cursors(root, self.scale, self.font)  # where Toby works on your screen
        self.width = round(BAR_W * self.scale)
        self.px = max(2, round(3 * self.scale))  # one beetle pixel

        self.shell = tk.Frame(root, bg=BG)
        self.shell.pack(fill="both", expand=True, padx=1, pady=1)
        self.icon_font = next((f for f in ICON_FONTS if f in families), self.font)
        P = self._s(PAD)

        # -- header: beetle · greeting + live status · settings gear --------------------
        header = tk.Frame(self.shell, bg=BG)
        header.pack(fill="x", padx=P, pady=(P, 0))
        self.header = header
        self.bug_canvas = tk.Canvas(header, width=bug.WIDTH * self.px, height=bug.HEIGHT * self.px,
                                    bg=BG, highlightthickness=0, cursor="fleur")
        self.bug_canvas.pack(side="left")
        self.cells = [[self.bug_canvas.create_rectangle(x * self.px, y * self.px, (x + 1) * self.px,
                                                        (y + 1) * self.px, fill=BG, width=0)
                       for x in range(bug.WIDTH)] for y in range(bug.HEIGHT)]
        self.cell_colors = [[BG] * bug.WIDTH for _ in range(bug.HEIGHT)]

        # packed before the title, so a long greeting never pushes them out: the settings, private mode, what's on now
        self.gear = tk.Label(header, text=ICON_GEAR, fg=FAINT, bg=BG, font=(self.icon_font, 12))
        self.gear.pack(side="right", anchor="n", pady=(self._s(4), 0))
        self.gear.bind("<Enter>", lambda e: self.gear.configure(fg=FG))
        self.gear.bind("<Leave>", lambda e: self.gear.configure(fg=FAINT))
        pressable(self.gear, self._show_settings)
        self.signs = {}
        for name, press in (("private", lambda: self.set_private(not private.on())),
                            ("presenting", lambda: self.set_presenting(False)), ("mic", self._close_mic)):
            self.signs[name] = tk.Label(header, bg=BG, font=(self.font, 9))
            pressable(self.signs[name], press)
        self.mic_sign: bool | None = None

        titles = tk.Frame(header, bg=BG)
        titles.pack(side="left", padx=(self._s(12), 0))
        self.title = tk.Label(titles, text="Toby", fg=FG, bg=BG, font=(self.head, 14), anchor="w")
        self.title.pack(anchor="w")
        self.subtitle = tk.Label(titles, text="Waking up…", fg=DIM, bg=BG, font=(self.font, 10), anchor="w")
        self.subtitle.pack(anchor="w")

        self.drive_row = tk.Frame(self.shell, bg=BG)  # only there while Toby types or clicks

        # -- input field ---------------------------------------------------------------
        self.input = InputBox(self.shell, bg=BG, fill=SURFACE, outline=LINE, focus_outline=BADGE_LINE, fg=FG,
                              hint_fg=FAINT, insert=theme.ACCENT, font=(self.font, 13), hint_font=(self.icon_font, 10),
                              height=self._s(44), radius=self._s(10), padx=self._s(14),
                              hint=ICON_MIC if cfg.get("voice_input", True) else ICON_ENTER,
                              on_hint=self._mic_clicked)
        self.input.pack(fill="x", padx=P, pady=(self._s(14), 0))
        self.entry = self.input.entry
        self.placeholder = self.input.placeholder
        self.example_i = 0
        self.input.set_placeholder(f"Try “{EXAMPLES[0]}”")

        self.scan = tk.Canvas(self.shell, height=max(2, round(2 * self.scale)), bg=BG, highlightthickness=0)
        self.scan.pack(fill="x", padx=P + self._s(10), pady=(self._s(3), 0))

        # -- suggestions (welcome screen) and the feed (while working) --------------------
        self.chips = tk.Frame(self.shell, bg=BG)
        for label, command in SUGGESTIONS:
            Chip(self.chips, label, lambda c=command: self._run_suggestion(c), bg=BG, fill=SURFACE,
                 hover=HOVER, fg=DIM, font=(self.font, 10), height=self._s(28),
                 padx=self._s(12)).pack(side="left", padx=(0, self._s(8)))
        self.chips.pack(fill="x", padx=P, pady=(self._s(8), 0))

        self.feed_pad = P + self._s(4)
        self.feed = tk.Frame(self.shell, bg=BG)
        self.feed.pack(fill="x", padx=(self.feed_pad, P))
        self.wrap = self.width - self.feed_pad - P - self._s(8)

        # -- trust footer: what's connected, and that Toby asks first ---------------------
        tk.Frame(self.shell, bg=LINE, height=1).pack(fill="x", pady=(self._s(14), 0))
        footer = tk.Frame(self.shell, bg=BG)
        footer.pack(fill="x", padx=P, pady=self._s(9))
        self.footer = footer
        self.brain_status = self._status_item(footer, "●", FAINT, "Checking AI…")
        self.voice_status = self._status_item(footer, "●", FAINT, "Voice")
        self.wake_status = self._status_item(footer, "●", theme.ACCENT, "")
        self.wake_status["text"].master.pack_forget()  # only there while the mic is open
        self._status_item(footer, ICON_SHIELD, FAINT, "Asks before risky actions", icon_font=self.icon_font)
        self.hint = tk.Label(footer, text=self.hotkey_label, fg=FAINT, bg=BG, font=(self.font, 9))
        self.hint.pack(side="right")

        self.menu = tk.Menu(root, tearoff=0, bg=SURFACE, fg=FG, activebackground=HOVER,
                            activeforeground=FG, bd=0)
        self.menu.add_command(label="Mute voice", command=self._toggle_mute)
        self.menu.add_command(label="Settings", command=self._show_settings)
        self.menu.add_command(label="Clear conversation", command=self._clear)
        self.menu.add_command(label="Go private", command=lambda: self.set_private(not private.on()))
        self.menu.add_command(label="I'm presenting", command=lambda: self.set_presenting(not self.cfg.get("presenting")))
        self.menu.add_command(label="Hide  (esc)", command=self.hide)
        self.menu.add_separator()
        self.menu.add_command(label="Put Toby to sleep", command=lambda: self.quit("from the menu"))

        self._bind()
        self._show_signs()
        self._place()

    def _status_item(self, parent, icon: str, color: str, text: str, icon_font=None) -> dict:
        frame = tk.Frame(parent, bg=BG)
        frame.pack(side="left", padx=(0, self._s(16)))
        i = tk.Label(frame, text=icon, fg=color, bg=BG, font=(icon_font or self.font, 8 if icon == "●" else 9))
        i.pack(side="left", padx=(0, self._s(5)))
        t = tk.Label(frame, text=text, fg=DIM, bg=BG, font=(self.font, 9))
        t.pack(side="left")
        return {"icon": i, "text": t}

    def _set_status(self, item: dict, color: str, text: str) -> None:
        item["icon"].configure(fg=color)
        item["text"].configure(text=text)

    def _s(self, n: float) -> int:
        return round(n * self.scale)

    def _bind(self) -> None:
        e = self.entry
        e.bind("<Return>", self._on_enter)
        e.bind("<KeyRelease-Return>", self._enter_up)
        e.bind("<Escape>", self._on_escape)
        e.bind("<Up>", lambda ev: self._recall(-1))
        e.bind("<Down>", lambda ev: self._recall(1))
        e.bind("<KeyRelease>", lambda ev: self._sync_placeholder())
        root = self.root  # Tab goes from the box to every button, link and sign, and round again
        for key in ("<Return>", "<space>"):
            root.bind_class(KEYS, key, self._press)
            root.bind_class(KEYS, f"<KeyRelease-{key[1:]}", self._enter_up)
        root.bind_class(KEYS, "<Destroy>", self._button_gone)
        root.bind("<Escape>", self._on_escape)  # also with the keyboard on a button
        for key in ("<App>", "<Shift-F10>"):
            root.bind(key, lambda ev: self.menu.tk_popup(self.bug_canvas.winfo_rootx(), self.bug_canvas.winfo_rooty()))
        for w in (e, self.placeholder, self.input, self.feed, self.hint):
            w.bind("<Button-1>", self._focus, add="+")
        for w in (self.bug_canvas, self.shell, self.header, self.title, self.subtitle, self.footer, self.hint):
            w.bind("<ButtonPress-1>", self._drag_start)
            w.bind("<B1-Motion>", self._drag_move)
            w.bind("<ButtonRelease-1>", self._drag_end)
        self.bug_canvas.bind("<Button-3>", lambda ev: self.menu.tk_popup(ev.x_root, ev.y_root))
        self.bug_canvas.bind("<Double-Button-1>", lambda ev: self._set_bug("happy", 1.0))

    # ================================================================ window ==========

    def _place(self) -> None:
        """Top-center of the main screen, or wherever you last dragged it, as long as
        that spot is still on a connected monitor (screens get unplugged)."""
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.x, self.y = (sw - self.width) // 2, int(sh * 0.14)
        try:
            saved = json.loads(WINDOW_FILE.read_text())
            x, y = int(saved["x"]), int(saved["y"])
            if on_a_monitor(x + 60, y + 20) and on_a_monitor(x + self.width - 60, y + 20):
                self.x, self.y = x, y
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self._resize()

    def _resize(self) -> None:
        self.root.update_idletasks()
        h = self.shell.winfo_reqheight() + 2
        self.root.geometry(f"{self.width}x{h}+{self.x}+{self.y}")

    def _style_window(self) -> None:
        """Windows 11: rounded corners and a native accent border, via DWM."""
        try:
            hwnd = user32.GetParent(self.root.winfo_id())
            dwm = ctypes.windll.dwmapi
            corner = ctypes.c_int(2)  # DWMWCP_ROUND
            border = ctypes.c_uint(int(LINE[5:] + LINE[3:5] + LINE[1:3], 16))  # COLORREF is 0x00BBGGRR
            ok1 = dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner), 4) == 0
            ok2 = dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border), 4) == 0
            if ok1 and ok2:
                self.shell.pack_configure(padx=0, pady=0)
                self._resize()
        except (AttributeError, OSError):
            pass

    def _fade(self, target: float, then=None) -> None:
        cur = target if winapi.less_motion() else float(self.root.attributes("-alpha"))
        step = 0.16 if target > cur else -0.2
        nxt = min(target, cur + step) if step > 0 else max(target, cur + step)
        self.root.attributes("-alpha", nxt)
        if abs(nxt - target) > 0.01:
            self.root.after(14, self._fade, target, then)
        elif then:
            then()

    def hud_open(self) -> bool:
        h = getattr(self, "hud", None)
        return bool(h and h.alive and not h.closing)

    def show(self, focus: bool = True) -> None:
        if self.hud_open():  # the HUD is the main screen: bring it forward instead of the bar
            self.hud.win.lift()
            if not self.hud.mini:
                self.hud.focus()
            return
        self._appear()
        if focus:
            self._focus()

    def _come_by(self) -> bool:
        """Toby comes by himself: to ask, to tell or to listen. Returns whether he may have the keyboard: never while
        you're in another app, where your next Enter would be a yes. His big screen doesn't cover that app either."""
        elsewhere = bool(winapi.window(winapi.front()))
        if not self.visible:
            if elsewhere and self.hud_open() and not self.hud.mini:
                self.hud.toggle_mini()
            else:
                self.show(focus=not elsewhere)
        return not elsewhere

    def _appear(self) -> None:
        self.visible = True
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self._fade(0.97)

    def _focus(self, _ev=None) -> None:
        """Make the bar the active window so typing goes into it.
        Windows doesn't always activate a borderless window on click, and refuses
        SetForegroundWindow from background apps, so briefly attach to the input queue
        of the window that has focus (the standard workaround), then take it."""
        if self.hud_open() and self.hud.mini:  # the mini buddy leaves the keyboard to the app you're in
            return
        try:
            hwnd = user32.GetParent(self.root.winfo_id())
            fg = user32.GetForegroundWindow()
            if fg != hwnd:
                me = ctypes.windll.kernel32.GetCurrentThreadId()
                other = user32.GetWindowThreadProcessId(fg, None)
                attached = other and other != me and user32.AttachThreadInput(other, me, True)
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
                if attached:
                    user32.AttachThreadInput(other, me, False)
        except OSError:
            pass
        self.root.focus_force()
        self.entry.focus_set()

    def hide(self) -> None:
        self.visible = False
        self._fade(0.0, self.root.withdraw)

    def toggle(self) -> None:
        if self.cfg.get("main_screen", "hud") == "hud":
            self.hud.close() if self.hud_open() else self.open_hud()
        else:
            self.hide() if self.visible else self.show()

    def _drag_start(self, ev) -> None:
        self._drag = (ev.x_root - self.x, ev.y_root - self.y)
        self._focus()

    def _drag_move(self, ev) -> None:
        self.x, self.y = ev.x_root - self._drag[0], ev.y_root - self._drag[1]
        self.root.geometry(f"+{self.x}+{self.y}")

    def _drag_end(self, _ev) -> None:
        try:
            WINDOW_FILE.write_text(json.dumps({"x": self.x, "y": self.y}))
        except OSError:
            pass

    # ================================================================ beetle ==========

    def _set_bug(self, state: str, hold: float | None = None, then: str = "idle") -> None:
        """Change the beetle's mood; with `hold`, switch to `then` after that many seconds."""
        self.bug_token += 1
        if state != self.bug_state:
            self.bug_state, self.bug_since = state, time.time()
        if hold:
            token = self.bug_token
            self.root.after(int(hold * 1000), lambda: token == self.bug_token and self._set_bug(then))

    def recolor(self) -> None:
        """You picked another color: what is always on screen follows at once, new lines by themselves."""
        self.outline.color = theme.ACCENT
        if self.outline.win:
            self.outline.win.configure(highlightbackground=theme.ACCENT, highlightcolor=theme.ACCENT)
        self.entry.configure(insertbackground=theme.ACCENT)

    def _draw_bug(self) -> None:
        level = self.recorder.level if self.recorder.recording else 0.0
        rows = bug.still(self.bug_state, level) if self.still else bug.frame(self.bug_state, time.time() - self.bug_since, level)
        for y, row in enumerate(rows):
            colors = self.cell_colors[y]
            for x, ch in enumerate(row):
                c = bug.PALETTE.get(ch, BG)
                if colors[x] != c:
                    colors[x] = c
                    self.bug_canvas.itemconfigure(self.cells[y][x], fill=c)

    def _draw_scanner(self) -> None:
        self.scan.delete("all")
        if self.recorder.recording:  # live level meter, growing from the middle
            w, h = self.scan.winfo_width(), int(self.scan["height"])
            half = max(2, self.recorder.level * w / 2)
            self.scan.create_rectangle(w / 2 - half, 0, w / 2 + half, h, fill=theme.ACCENT, width=0)
            return
        if self.thinking_since is None:
            return
        w = self.scan.winfo_width()
        h = int(self.scan["height"])
        if self.still:
            self.scan.create_rectangle(0, 0, w, h, fill=blend(BG, theme.ACCENT, 0.7), width=0)
            return
        t = time.time() - self.thinking_since
        seg = w // 5
        span = w + seg
        pos = (t * 0.9 % 2) * span
        pos = pos if pos < span else 2 * span - pos  # bounce back and forth
        x = pos - seg
        for i, color in enumerate(blend(BG, theme.ACCENT, k) for k in (0.2, 0.4, 0.7, 1, 0.7, 0.4, 0.2)):
            part = seg / 7
            self.scan.create_rectangle(x + i * part, 0, x + (i + 1) * part, h, fill=color, width=0)

    def _tick(self) -> None:
        """~25 fps (60 while Toby's cursor glides): beetle, scanner, spinners."""
        if self.visible:
            self.still = winapi.less_motion()
            self._draw_bug()
            self._draw_scanner()
            frame = "…" if self.still else SPIN[int(time.time() * 12) % len(SPIN)]
            for a in self.actions.values():
                if a["running"]:
                    a["icon"].configure(text=frame)
        if self.recorder.recording and self.recorder.seconds >= ears.MAX_SECONDS:
            self._on_talk_stop()
        self._show_driving()
        if self.mic_sign != (self.recorder.recording or self.dictating or bool(minutes.current())):
            self._show_signs()
        gliding = self.cursors.show(shield.on(self.cfg))
        self.root.after(16 if gliding else 40, self._tick)

    def _show_driving(self) -> None:
        """Who has your keyboard, or that your clicks are noted, with a STOP button. The bar comes up for it,
        without taking the keyboard."""
        at_work = driving.now()
        self.outline.show(at_work.aim if at_work else None)
        job, rec = driving.shown(), showme.recording()
        if self.shown_steps and not rec:
            done, self.shown_steps = self.shown_steps, None
            buddy.notify(showme.summary(done), "show_me", asked=True, urgent=True, quiet=True)
        self.shown_steps = rec
        notes = minutes.current()
        drive, yours = job or rec or notes, job.yours if job else ""
        step = yours or job.step or job.what if job else showme.progress(rec) if rec else minutes.progress(notes) if notes else ""
        sign = (drive, yours) if drive else None
        if sign == self.driving:
            if drive and self.drive_step.cget("text") != step:
                self.drive_step.configure(text=step)
            return
        self.driving = sign
        for child in self.drive_row.winfo_children():
            child.destroy()
        if drive:
            handed = bool(job and job.handed)
            chip = {"bg": BG, "font": (self.font, 10), "height": self._s(28), "padx": self._s(14)}
            Chip(self.drive_row, "STOP  esc" if job and not handed else "STOP", driving.stop if job else showme.stop if rec else minutes.stop,
                 fill=NO_FILL, hover=NO_HOVER, fg=ERR, **chip).pack(side="right")
            if handed:
                Chip(self.drive_row, "GO ON", driving.go_on, fill=YES_FILL, hover=YES_HOVER, fg=OK, **chip).pack(
                    side="right", padx=(0, self._s(8)))
            who, color = ("Recording steps", ERR) if rec and not job else ("Taking notes, microphone on", ERR) if not job else ("You're driving", WARN) if handed else ("Toby waits", WARN) if yours else ("Toby is driving", theme.ACCENT)
            tk.Label(self.drive_row, text=f"●  {who}", fg=color, bg=BG, font=(self.head, 10)).pack(side="left")
            self.drive_step = tk.Label(self.drive_row, text=step, fg=DIM, bg=BG, font=(self.font, 10), anchor="w")
            self.drive_step.pack(side="left", padx=(self._s(8), 0))
            self.drive_row.pack(fill="x", padx=self._s(PAD), pady=(self._s(12), 0), after=self.header)
            if not self.visible and not self.driving_opened and not (self.hud_open() and self.hud.mini):  # the app covers a full-screen HUD
                self.driving_opened = True
                self._appear()
        else:
            self.drive_row.pack_forget()
            if self.driving_opened and not self.pending_confirm:
                self.hide()
            self.driving_opened = False
        self._resize()

    def show_me(self) -> None:
        """The SHOW ME button: note your clicks from now on, and get out of their way."""
        self.shown_steps = showme.start(self.cfg)
        if self.hud_open() and not self.hud.mini:
            self.hud.toggle_mini()

    # ================================================================ feed ============

    def _row(self) -> tk.Frame:
        row = tk.Frame(self.feed, bg=BG)
        row.pack(fill="x", anchor="w", pady=(0, self._s(3)))
        return row

    def _line(self, text: str, color: str = FG, icon: str = "", icon_color: str = DIM,
              size: int = 11, italic: bool = False, icon_font: str | None = None) -> tk.Label:
        row = self._row()
        if icon:
            tk.Label(row, text=icon, fg=icon_color, bg=BG, font=(icon_font or self.font, size - 1 if icon_font else size,
                     "normal" if icon_font else "bold"), width=2, anchor="w").pack(side="left", anchor="n")
        lbl = tk.Label(row, text=text, fg=color, bg=BG, font=(self.font, size, "italic" if italic else "normal"),
                       justify="left", anchor="w", wraplength=self.wrap - (self._s(22) if icon else 0))
        lbl.pack(side="left", fill="x", anchor="w")
        self._resize()
        return lbl

    def _feed_clear(self) -> None:
        for child in self.feed.winfo_children():
            child.destroy()
        self.actions.clear()
        self.typing = None
        self.settings_open = False
        self.feed.pack_configure(pady=0)
        self._resize()

    def _feed_open(self) -> None:
        """Switch from the welcome screen (suggestions) to showing results."""
        self.chips.pack_forget()
        self.feed.pack_configure(pady=(self._s(10), 0))

    def _welcome(self) -> None:
        """The resting state: greeting, 'What can I do for you?', suggestions."""
        self._feed_clear()
        self.chips.pack(fill="x", padx=self._s(PAD), pady=(self._s(8), 0), before=self.feed)
        self.title.configure(text=greeting(self.cfg).split(".")[0])
        self._status(READY_SUBTITLE)
        self._resize()

    def _status(self, text: str, color: str = DIM) -> None:
        """The line under the greeting: what Toby is doing right now."""
        self.subtitle.configure(text=text, fg=color)

    def _rotate_example(self) -> None:
        if not self.entry.get() and not self.quitting and not self.recorder.recording:
            self.example_i = (self.example_i + 1) % (len(EXAMPLES) + 1)
            if self.example_i == len(EXAMPLES):
                if self.cfg.get("voice_input", True) and self.hotkey_label:
                    self.input.set_placeholder(f"Or hold {self.hotkey_label} and just talk")
                else:
                    self.example_i = 0
            if self.example_i < len(EXAMPLES):
                self.input.set_placeholder(f"Try “{EXAMPLES[self.example_i]}”")
        self.root.after(3500, self._rotate_example)

    def _run_suggestion(self, command: str) -> None:
        self.activity += 1
        if command.startswith("/"):
            self._slash(command)
        else:
            self.history.append(command)
            self.history_pos = len(self.history)
            self._submit(command)
        self._focus()

    def _say(self, text: str, color: str = FG, speak: bool = True, sorry: bool = False, moment: bool = False, called: bool = False) -> bool:
        """Type a reply out letter by letter and speak it. Returns whether he says it aloud."""
        self._feed_open()
        lbl = self._line("", color=color, size=12)
        self.typing = {"label": lbl, "text": text, "i": 0, "step": len(text) if winapi.less_motion() else max(1, len(text) // 70)}
        aloud = speak and self.speak(text, sorry=sorry, moment=moment, called=called)
        self._type_step()
        return aloud

    def _type_step(self) -> None:
        t = self.typing
        if not t:
            return
        t["i"] = min(len(t["text"]), t["i"] + t["step"])
        done = t["i"] >= len(t["text"])
        t["label"].configure(text=t["text"][: t["i"]] + ("" if done else " ▍"))
        if done:
            self.typing = None
            self._resize()
        else:
            if t["i"] % 20 < t["step"]:
                self._resize()  # grow as lines wrap
            self.root.after(16, self._type_step)

    def _schedule_collapse(self) -> None:
        mark = self.activity
        self.root.after(COLLAPSE_AFTER * 1000,
                        lambda: mark == self.activity and not self.busy and not self.pending_confirm
                        and not self.settings_open and self._welcome())

    # ================================================================ input ===========

    def _sync_placeholder(self) -> None:
        self.input.show_placeholder(not self.entry.get())

    def _recall(self, step: int) -> str:
        if self.history:
            self.history_pos = max(0, min(len(self.history), self.history_pos + step))
            text = self.history[self.history_pos] if self.history_pos < len(self.history) else ""
            self.entry.delete(0, "end")
            self.entry.insert(0, text)
            self._sync_placeholder()
        return "break"

    def _on_escape(self, _ev=None) -> str:
        hushed = self.hush()
        if self.recorder.recording:
            self._cancel_talk()
        elif self.pending_confirm:
            self._answer_confirm(False)
        elif hushed:
            pass  # the first Esc only silences Toby
        elif self.settings_open:
            self._welcome()
        else:
            self.hide()
        return "break"

    def _press(self, ev) -> str:
        """Enter or Space on a button. By the same rules as an Enter that says yes: a held key presses once, and never a
        question that only just came up."""
        if self.fresh_enter(ev):
            ev.widget.press()
        return "break"

    def _button_gone(self, ev) -> None:
        """The button with the keyboard is gone: what you type next goes into the box again."""
        if self.entry.winfo_exists() and self.root.focus_lastfor() in (ev.widget, self.root):  # not while all of it closes
            self.entry.focus_set()

    def _enter_up(self, _ev=None) -> None:
        self.enter_down = False

    def fresh_enter(self, ev=None) -> bool:
        """Whether this Enter can be a yes: pressed for this question, not still held or tapped twice for what came before."""
        now = time.monotonic()
        held = self.enter_down and now - self.enter_at < 1.1  # Windows repeats a held key within a second; a release can get lost
        if ev is not None:
            self.enter_down, self.enter_at = True, now
        return not held and now - self.confirm_since >= READ_FIRST

    def _on_enter(self, _ev=None) -> str:
        text, fresh = self.entry.get().strip(), self.fresh_enter(_ev)
        if self.pending_confirm and not text:  # typed words ("cancel task 1") are never an Allow
            if fresh:
                self._answer_confirm(True)
            return "break"
        if not text:
            return "break"
        self.entry.delete(0, "end")
        self._sync_placeholder()
        self.history.append(text)
        self.history_pos = len(self.history)
        self.activity += 1

        if text.lower().strip(".! ") in EXIT_WORDS or text.lower() in ("/quit", "/exit", "/sleep"):
            self.quit("you said goodbye")
        elif text.startswith("/"):
            self._slash(text)
        else:
            self._submit(text)
        return "break"

    def _slash(self, text: str) -> None:
        self._feed_clear()
        self._feed_open()
        cmd = text.split()[0].lower()
        if cmd == "/help":
            for c, what in (("/mute  /unmute", "voice off or on"), ("/clear", "forget the conversation"),
                            ("/usage", "AI tokens used today"), ("/status", "battery, CPU, memory"),
                            ("/settings", "name, voice, model, token budget"),
                            ("/hud", "full-screen live dashboard"),
                            ("/private", "private mode on or off: no mic, no internet, nothing kept"),
                            ("/present", "cover private things while others see your screen, on or off"),
                            (EXPLAIN_KEY, "\"what's this?\" about the window you're in"),
                            ("/hide  or  esc", f"hide the bar ({self.hotkey_label} brings it back)"),
                            ("/quit", "put Toby to sleep"), ("drag the beetle", "move the bar"),
                            ("right-click the beetle", "menu")):
                self._line(f"{c}  ·  {what}", DIM, icon="›", icon_color=theme.ACCENT)
        elif cmd in ("/mute", "/unmute"):
            self.muted = cmd == "/mute"
            self._after_mute()
        elif cmd == "/clear":
            self._clear()
        elif cmd == "/usage":
            u = config.usage_today()
            self._line(f"{u['tokens']:,} tokens in {u['calls']} AI calls today · budget "
                       f"{self.cfg['daily_token_budget']:,}", DIM, icon="◷", icon_color=theme.ACCENT)
        elif cmd == "/status":
            self._line(tools.system_summary(), DIM, icon="◆", icon_color=theme.ACCENT)
        elif cmd == "/private":
            self.set_private(not private.on())
        elif cmd == "/present":
            self.set_presenting(not self.cfg.get("presenting"))
        elif cmd == "/hide":
            self.hide()
        elif cmd == "/settings":
            self._show_settings()
            if self.hud_open():  # they're in the bar, so put it on top of the HUD
                self._appear()
                self._focus()
            return
        elif cmd == "/hud":
            self._welcome()
            self.open_hud()
            return
        else:
            self._line(f"Unknown command {cmd} · try /help", DIM, icon="!", icon_color=WARN)
        self._schedule_collapse()

    # ================================================================ settings ========

    MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b")
    BUDGET_STEP, BUDGET_MIN, BUDGET_MAX = 25_000, 25_000, 190_000

    def _show_settings(self, look_for: str = "") -> None:
        """A small settings panel in the feed. Every change is saved and applied at once;
        the panel is simply redrawn after each change. look_for: the row to light up."""
        buttons, place = [], None  # place: where the button you're on is, so it still has the keyboard afterwards
        if self.settings_open and (on := self.root.focus_lastfor()) in self.settings_buttons:
            place = self.settings_buttons.index(on)
        self._feed_clear()
        self._feed_open()
        self.settings_open = True
        cfg = self.cfg

        def row(label: str) -> tk.Frame:
            r = self._row()
            lit = label and label == look_for
            tk.Label(r, text=label, fg=theme.TITLE if lit else DIM, bg=HOVER if lit else BG, font=(self.font, 11), width=11,
                     anchor="w").pack(side="left")
            return r

        def button(parent, text, command, fg=FG):
            b = tk.Label(parent, text=text, fg=fg, bg=SURFACE, font=(self.font, 10), padx=self._s(8) - 1,
                         pady=self._s(1) - 1)  # 1: the ring around the one that has the keyboard
            b.pack(side="left", padx=(0, self._s(6)))
            pressable(b, command)
            buttons.append(b)
            return b

        def value(parent, text, fg=FG):
            tk.Label(parent, text=text, fg=fg, bg=BG, font=(self.font, 11)).pack(side="left", padx=(0, self._s(6)))

        def note(text):  # a line of its own, as long as it needs to be
            tk.Label(self._row(), text=text, fg=FAINT, bg=BG, font=(self.font, 10), justify="left", anchor="w",
                     wraplength=self.wrap).pack(side="left")

        r = row("Your name")
        name = tk.Entry(r, bg=SURFACE, fg=FG, insertbackground=theme.ACCENT, relief="flat", bd=0,
                        font=(self.font, 11), width=18, highlightthickness=0)
        name.insert(0, cfg.get("user_name") or config.user_name(cfg))
        name.pack(side="left", ipady=self._s(2), ipadx=self._s(4))
        name.bind("<Return>", lambda e: (self._set_name(name.get()), "break")[1])
        name.bind("<FocusOut>", lambda e: self._set_name(name.get(), redraw=False))
        self.settings_name = name

        r = row("Voice")
        button(r, "on" if cfg["voice"] else "off", self._toggle_voice, OK if cfg["voice"] else DIM)
        if cfg["voice"]:
            if len(self._engines()) > 1:
                button(r, cfg["voice_engine"], self._toggle_engine)
            if choices := self._choices():
                key, _, kind = choices
                button(r, kind(cfg[key]), self._toggle_kind)
            button(r, "‹", lambda: self._cycle_voice(-1))
            value(r, self._voice_label())
            button(r, "›", lambda: self._cycle_voice(1))
            button(r, "Play sample", self._hear_it)
            if kokoro.chosen(cfg):
                _, second, percent = kokoro.mix(cfg["natural_voice"])
                r = row("Mix in")
                button(r, "‹", lambda: self._cycle_mix(-1))
                value(r, kokoro.VOICES.get(second, second) or "nothing")
                button(r, "›", lambda: self._cycle_mix(1))
                if second:
                    button(r, "–", lambda: self._change_mix(-10))
                    value(r, f"{percent}%")
                    button(r, "+", lambda: self._change_mix(10))
                else:
                    value(r, "blend in a second voice to make your own", FAINT)
            if cfg["voice_engine"] == "phonon" and not phonon.ready():
                r = row("Phonon")
                if self.voice_installing:
                    value(r, "getting it…", FAINT)
                else:
                    button(r, "Get it", lambda: (self._install_voice(), self._show_settings()))
                    value(r, f"{phonon.SIZE}, once · free, works offline", FAINT)
                note("An extra voice on this PC. Until it's here, my usual voice speaks.")
            elif not kokoro.available():
                r = row("Natural voice")
                if self.voice_installing:
                    value(r, "installing…", FAINT)
                else:
                    button(r, "Install it", lambda: (self._install_voice(), self._show_settings()))
                    value(r, "not on this PC yet · free, works offline, about 209 MB", FAINT)
            r = row("Speed")
            button(r, "–", lambda: self._change_rate(-1))
            value(r, f"{cfg['voice_rate']:+d}")
            button(r, "+", lambda: self._change_rate(1))
            r = row("Quiet hours")
            at = cfg["quiet_hours"]
            button(r, "on" if at else "off", lambda: self._set_quiet("" if at else QUIET_START), OK if at else DIM)
            if at:
                button(r, "–", lambda: self._set_quiet(_moved(at, -30)))
                value(r, at)
                button(r, "+", lambda: self._set_quiet(_moved(at, 30)))
            value(r, f"until {QUIET_END}: a quieter, slower voice", FAINT)

        r = row("Talk to Toby")
        on = self.cfg.get("voice_input", True)
        button(r, "on" if on else "off", self._toggle_voice_input, OK if on else DIM)
        if on:
            used = config.usage_today().get("audio_seconds", 0) / 60
            offline = cfg["stt_offline"]
            button(r, "on this PC" if offline else "with Groq", self._toggle_offline_ears)
            value(r, f"hold {self.hotkey_label or 'the hotkey'} · " + (
                "English only, nothing is sent" if offline else
                f"{used:.0f} of {self.cfg.get('daily_audio_minutes', 30)} min today"), FAINT)
            r = row("Hands-free")
            handsfree = cfg["wake_word"]
            button(r, "on" if handsfree else "off", self._toggle_wake, OK if handsfree else DIM)
            value(r, f"say “{wake.phrase()}” · " + ("the mic stays open, the sound stays on this PC until then"
                                                    if handsfree else "keeps the mic open"), FAINT)
            r = row("Mic button")
            itself = cfg["end_of_turn"]
            button(r, "sends by itself" if itself else "click to send", self._toggle_end_of_turn)
            value(r, "when you've finished your sentence" if itself else "click the mic again when you're done", FAINT)
            r = row("After a question")
            opens = cfg["listen_after"]
            button(r, "on" if opens else "off", self._toggle_listen_after, OK if opens else DIM)
            value(r, f"the mic opens for {WAKE_WAIT} seconds, so you can just answer" if opens else
                  "the mic stays closed until you open it", FAINT)

        r = row("Dictate")
        dictating = cfg.get("dictation")
        button(r, "On" if dictating else "Off", self._toggle_dictation, OK if dictating else DIM)
        value(r, f"hold {dictate.LABEL}, talk, and it's typed at your cursor", FAINT)

        r = row("What's this?")
        explains = cfg.get("explain_key", True)
        button(r, "On" if explains else "Off", self._toggle_explain, OK if explains else DIM)
        value(r, f"another app uses {EXPLAIN_KEY}, so the key doesn't work now" if explains and self.explain_taken else
              f"{EXPLAIN_KEY} explains the window you're in, like an error", FAINT)

        r = row("Main screen")
        main = self.cfg.get("main_screen", "hud")
        button(r, "HUD" if main == "hud" else "Bar", self._toggle_main_screen)
        value(r, "full-screen dashboard" if main == "hud" else "small floating bar", FAINT)

        r = row("Colors")
        for name in (*theme.PALETTES, "custom"):
            color = theme.PALETTES[name][0] if name in theme.PALETTES else cfg.get("hud_accent") or FG
            button(r, ("● " if name == cfg.get("hud_palette", "cyan") else "") + name,
                   self._pick_color if name == "custom" else lambda n=name: self._set_color(n), color)

        r = row("After opening")
        after = self.cfg.get("hud_after_open", "corner")
        button(r, after.title(), self._cycle_after_open)
        value(r, {"corner": "Toby shrinks to a corner box", "full": "Toby stays full screen",
                  "hide": "Toby hides"}.get(after, ""), FAINT)

        r = row("Changes")
        auto = self.cfg.get("write_actions") == "auto"
        button(r, "Auto" if auto else "Ask", self._toggle_write_actions)
        value(r, "Toby just does it; sending, deleting and paying still ask" if auto else
              "Toby asks before every change, like closing an app", FAINT)

        r = row("Messages")
        at_once = tools.may_send_yours(cfg)
        value(r, "Toby asks before each one" + (", except to:" if at_once else ""), FAINT)
        for p in tools.at_once(cfg) if at_once else ():  # a row each: names can be long
            button(row(""), f"{p['to'][:30]}, {p['app']}  ✕", lambda p=p: self._ask_before_messages(p))
        note("Those go out after 3 seconds to press STOP. ✕ asks again." if at_once else
             "To skip that for one person, say \"send my messages to Mom on WhatsApp at once\".")

        r = row("Allowed")
        many = len(cfg.get("allowed", []))
        if many:
            button(r, "Forget", self._forget_allowed)
        value(r, f"{many} command{'s' if many > 1 else ''} you said yes to, for good" if many else
              "nothing yet; after one yes, Toby runs that command again without asking", FAINT)

        r = row("Pro mode")
        pro = cfg.get("pro_mode")
        button(r, "on" if pro else "off", self._toggle_pro, OK if pro else DIM)
        value(r, "for developers: Toby can start teams of coding agents", FAINT)

        r = row("Suggestions")
        budget, never = cfg.get("nudge_budget", 3), cfg.get("nudge_never", [])
        button(r, "–", lambda: self._change_nudges(-1))
        value(r, str(budget))
        button(r, "+", lambda: self._change_nudges(1))
        value(r, f"a day at most · {buddy.nudges_today()} so far today" if budget else
              "no tips and no offers", FAINT)
        for kind in never:
            r = row("Never" if kind == never[0] else "")
            value(r, kind.replace("_", " "))
            button(r, "Allow again", lambda k=kind: self._allow_nudge(k))

        r = row("End-of-day chat")
        on = bool(cfg.get("day_chat"))
        button(r, "on" if on else "off", self._toggle_day_chat, OK if on else DIM)
        value(r, "after the day wrap: how did it go, and what's first tomorrow?", FAINT)

        r = row("Learning")
        on = cfg.get("learn", True)
        button(r, "On" if on else "Off", self._toggle_learn, OK if on else DIM)
        value(r, "Toby notes what is worth knowing about you, and asks first about private things" if on else
              "Toby only remembers what you tell him to", FAINT)

        r = row("How he talks")
        for key, before in (("answers", "answers"), ("tone", "tone"), ("humor", "jokes")):
            value(r, before, FAINT)
            button(r, manner.chosen(cfg, key), lambda k=key: self._change_manner(k))

        r = row("Starts talking")
        level = cfg["starts_talking"]
        button(r, level.title(), self._cycle_chat, DIM if level == "off" else OK)
        value(r, self.starts_talking(), FAINT)
        if level != "off":
            r = row("No chats")
            for key in ("chat_quiet_from", "chat_quiet_to"):
                button(r, "–", lambda k=key: self._move_quiet(k, -30))
                value(r, cfg.get(key, ""))
                button(r, "+", lambda k=key: self._move_quiet(k, 30))
                value(r, "to" if key == "chat_quiet_from" else "Toby won't start one then", FAINT)

        r = row("Sounds")
        on = cfg.get("sounds", True)
        button(r, "On" if on else "Off", self._toggle_sounds, OK if on else DIM)
        value(r, "small ones: heard you, need your OK, job done; never in calls or films", FAINT)

        r = row("In calls")
        on = cfg.get("quiet_in_calls", True)
        button(r, "quiet" if on else "talks", self._toggle_calls, OK if on else DIM)
        value(r, "nothing aloud while an app uses the mic; say \"you can talk\" to end it", FAINT)

        r = row("Morning")
        at = cfg.get("morning", "")
        button(r, "on" if at else "off", lambda: self._set_morning("" if at else morning.DEFAULT), OK if at else DIM)
        if at:
            button(r, "–", lambda: self._set_morning(_moved(at, -30)))
            value(r, at)
            button(r, "+", lambda: self._set_morning(_moved(at, 30)))
        value(r, "your day in a few sentences" + ("" if at else "; \"good morning\" works anyway"), FAINT)

        r = row("Day wrap")
        at = cfg.get("day_wrap", "")
        button(r, "on" if at else "off", lambda: self._set_wrap("" if at else wrap.DEFAULT), OK if at else DIM)
        if at:
            button(r, "–", lambda: self._move_wrap(-30))
            value(r, at)
            button(r, "+", lambda: self._move_wrap(30))
        else:
            value(r, "three lines at the end of the day: done, still open, tomorrow", FAINT)

        r = row("Context")
        seen = cfg.get("context", False)
        button(r, "on" if seen else "off", lambda: self._set_context(not seen), OK if seen else DIM)
        value(r, "the AI knows the name of the file you're in", FAINT)

        r = row("Left off")
        on = cfg.get("left_off", False)
        button(r, "on" if on else "off", lambda: self._set_left_off(not on), OK if on else DIM)
        value(r, "keeps what is open, for \"continue where I left off\"" if not on else "off also deletes what was kept", FAINT)

        r = row("Rewind")
        on = cfg.get("rewind", False)
        button(r, "on" if on else "off", lambda: self._set_rewind(not on), OK if on else DIM)
        button(r, "Wipe now", self._wipe_rewind)
        value(r, "keeps window names for 7 days, encrypted" if on else "remembers which windows you were in", FAINT)
        if on:
            pages = cfg.get("rewind_pages", False)
            r = row("Page names")
            button(r, "on" if pages else "off", self._toggle_pages, OK if pages else DIM)
            value(r, "Chrome and Edge pages too, maybe also private ones" if pages else
                  "Chrome and Edge pages aren't kept", WARN if pages else FAINT)

        r = row("Copied text")
        keeping = cfg.get("clipboard_history")
        button(r, "On" if keeping else "Off", self._toggle_clips, OK if keeping else DIM)
        if keeping:
            button(r, "Clear now", self._clear_clips)
        value(r, "kept here for 7 days, encrypted; off wipes it" if keeping else
              "remember what you copy, so you can ask for it later", FAINT)

        r = row("Private mode")
        is_private = private.on()
        button(r, "On" if is_private else "Off", lambda: self.set_private(not is_private, redraw=True), WARN if is_private else DIM)
        value(r, "until you end it here; other programs go on as they were" if is_private else
              "no microphone, nothing leaves this PC, nothing is kept", FAINT)

        r = row("Presenting")
        presenting = cfg.get("presenting")
        button(r, "On" if presenting else "Off", lambda: self.set_presenting(not presenting, redraw=True), WARN if presenting else DIM)
        value(r, "private things are covered, and Toby is silent, until you end it" if presenting else
              "for what the shield can't see: a projector, Discord, Firefox", FAINT)

        r = row("Screen shield")
        shielded = self.cfg.get("screen_shield", True)
        button(r, "On" if shielded else "Off", self._toggle_shield)
        value(r, "for Meet and Teams, not Discord" if shielded else
              "Toby hides nothing while you share", FAINT)

        r = row("Show me once")
        teach = cfg.get("show_me", False)
        button(r, "On" if teach else "Off", self._toggle_show_me, OK if teach else DIM)
        value(r, "SHOW ME on the Skills page notes the buttons you click, never what you type" if teach else
              "do a job once, and Toby notes the buttons, to repeat it later", FAINT)

        r = row("Show me first")
        shows = cfg.get("show_first")
        button(r, "On" if shows else "Off", self._toggle_show_first, OK if shows else DIM)
        value(r, "Toby's cursor and an outline show what it uses next, so you can stop it" if shows else
              "no cursor, no outline; it only pauses before it sends. Esc stops it", FAINT)

        r = row("Watch me type")
        slowly = cfg.get("watch_typing", True)
        button(r, "On" if slowly else "Off", self._toggle_watch_typing, OK if slowly else DIM)
        value(r, "messages are typed letter by letter, so you can follow" if slowly else
              "messages are typed as fast as the app allows", FAINT)

        for key, (_, _, label, about) in ahead.HELPERS.items():
            r = row(label)
            button(r, "On" if cfg.get(key) else "Off", lambda k=key: self._toggle_helper(k))
            value(r, about, FAINT)
        self._phone_settings(row, button, value)
        if cfg.get("handoff"):
            r = row("")
            value(r, "with a subject that starts with", FAINT)
            tag = tk.Entry(r, bg=SURFACE, fg=FG, insertbackground=theme.ACCENT, relief="flat", bd=0,
                           font=(self.font, 11), width=10, highlightthickness=0)
            tag.insert(0, cfg.get("handoff_tag", ""))
            tag.pack(side="left", ipady=self._s(2), ipadx=self._s(4))
            tag.bind("<Return>", lambda e: (self._set_tag(tag.get()), "break")[1])
            tag.bind("<FocusOut>", lambda e: self._set_tag(tag.get(), redraw=False))

        r = row("Hotkey")
        button(r, "‹", lambda: self._cycle_hotkey(-1))
        value(r, self.cfg.get("hotkey", "ctrl+space"))
        button(r, "›", lambda: self._cycle_hotkey(1))
        if self.cfg.get("hotkey", "ctrl+space") == "ctrl+space":
            value(r, "clashes with VS Code suggestions", FAINT)

        r = row("Brain")
        button(r, "‹", lambda: self._cycle_model(-1))
        value(r, cfg["model"])
        button(r, "›", lambda: self._cycle_model(1))

        r = row("Daily tokens")
        button(r, "–", lambda: self._change_budget(-1))
        value(r, f"{cfg['daily_token_budget'] // 1000}K")
        button(r, "+", lambda: self._change_budget(1))
        used = config.usage_today()["tokens"]
        value(r, f"used {used // 1000}K today", DIM)

        r = row("Groq key")
        if config.api_key(cfg):
            value(r, "set ✓", OK)
        else:
            value(r, "missing · run  toby setup  in a terminal", WARN)

        self._line("Changes save right away · esc closes", DIM, size=9)
        self._resize()
        self.settings_buttons = buttons
        if place is not None:
            buttons[min(place, len(buttons) - 1)].focus_set()

    # ---- your phone (door.py) ----

    def _phone_settings(self, row, button, value) -> None:
        r = row("Phone")
        on = self.cfg.get("phone")
        button(r, "On" if on else "Off", self._toggle_phone, OK if on else DIM)
        road, has_key = self.door.road, bool(vault.get(ngrok.KEY))
        value(r, "talk to Toby from your phone, with his web app" if not on else road.problem if road.problem else
              "your phone can reach this PC" if road.address else "one step to go" if not (ngrok.ready() and has_key) else "getting ready…",
              WARN if on and road.problem else FAINT)
        if not on:
            return
        if not ngrok.ready():
            r = row("ngrok")
            if self.phone_getting:
                value(r, "getting it…", FAINT)
            else:
                button(r, "Get it", self._get_ngrok)
                value(r, f"{ngrok.SIZE} from ngrok's own site · it brings your phone here, and can't read what is sent", FAINT)
        r = row("ngrok key")
        entry = tk.Entry(r, bg=SURFACE, fg=FG, insertbackground=theme.ACCENT, relief="flat", bd=0, font=(self.font, 11), width=18,
                         highlightthickness=0, show="•")
        entry.pack(side="left", padx=(0, self._s(6)), ipady=self._s(2), ipadx=self._s(4))
        entry.bind("<Return>", lambda e: (self._save_ngrok_key(entry.get()), "break")[1])
        button(r, "Save", lambda: self._save_ngrok_key(entry.get()))
        button(r, "Where is it?", lambda: self._open_page("https://dashboard.ngrok.com/get-started/your-authtoken"))
        value(r, "set ✓" if has_key else "free, with an account at ngrok", OK if has_key else FAINT)

        r = row("Web app")
        page = tk.Entry(r, bg=SURFACE, fg=FG, insertbackground=theme.ACCENT, relief="flat", bd=0, font=(self.font, 11), width=28,
                        highlightthickness=0)
        page.insert(0, self.cfg.get("phone_page", ""))
        page.pack(side="left", padx=(0, self._s(6)), ipady=self._s(2), ipadx=self._s(4))
        page.bind("<Return>", lambda e: (self._set_phone_page(page.get()), "break")[1])
        button(r, "Save", lambda: self._set_phone_page(page.get()))
        value(r, "" if self.cfg.get("phone_page") else "the address you published it at", FAINT)
        r = row("New phone")
        if road.address and self.cfg.get("phone_page"):
            button(r, "Show the code", self._invite_phone)
            value(r, "scan it with your phone; then you say yes here", FAINT)
        else:
            value(r, "first the steps above", FAINT)

        for phone, p in phones.known().items():
            r = row("Phone")
            here = self.door.here(phone)
            value(r, p["name"])
            value(r, "here now" if here else f"last here {time.strftime('%d %b %H:%M', time.localtime(p['last']))}" if p["last"] else "not here yet",
                  OK if here else FAINT)
            button(r, "Remove", lambda i=phone: self._remove_phone(i), ERR)
            for n, (what, words) in enumerate(phones.MAY.items()):
                r = row("") if n % 3 == 0 else r  # rows of their own, so all of it fits
                has = what in p["may"]
                button(r, words + (" ✓" if has else ""), lambda i=phone, w=what, on=not has: self._allow_phone(i, w, on), OK if has else DIM)
        if phones.did():
            button(row("Phone log"), "Show", self._show_phone_log)

    def _allow_phone(self, phone: str, what: str, on: bool) -> None:
        self.door.allow(phone, what, on)
        self._on_phone_road()

    def _remove_phone(self, phone: str) -> None:
        name = phones.known().get(phone, {}).get("name", "")
        try:
            self.door.remove(phone)
        except tools.ToolError as exc:  # it's out all the same
            log.warning("the key of a removed phone is still there: %s", exc)
        except OSError as exc:
            buddy.notify(f"I couldn't remove {name}: {friendly(exc)}. Switch Phone off until it works.", "phone", asked=True)
        self._on_phone_road()

    def _show_phone_log(self) -> None:
        """When each phone did something. What was in it isn't kept."""
        self._feed_clear()
        self._feed_open()
        for d in phones.did()[-20:]:
            self._line(f"{time.strftime('%d %b %H:%M', time.localtime(d['when']))}  {d['phone']} {d['what']}", DIM, size=10)
        self._schedule_collapse()

    def _set_phone_page(self, address: str) -> None:
        address = address.strip().rstrip("/")
        address = address if "://" in address or not address else f"https://{address}"
        if address and not re.fullmatch(r"https://[\w.-]+\.[a-z]{2,}(?:/[\w./-]*)?", address, re.A | re.I):
            buddy.notify("That's no web address I can use. It must start with https://.", "phone", asked=True)
            return
        self.cfg["phone_page"] = address
        self._save_settings()

    def _invite_phone(self) -> None:
        """The QR code. Whoever scans it can ask to come in, so it's not for a shared screen."""
        if shield.on(self.cfg):
            buddy.notify("I don't show the code while you share your screen.", "phone", asked=True)
            return
        if time.monotonic() < self.door.shut:
            buddy.notify("Somebody tried wrong keys, so no new phone gets in now. Try again in ten minutes.", "phone", asked=True)
            return
        self._feed_clear()
        self._feed_open()
        self._line("Scan this with your phone's camera. It works once, for 5 minutes.", FG, icon="◆", icon_color=theme.ACCENT)
        code = qrcode.QRCode(border=4, error_correction=qrcode.constants.ERROR_CORRECT_L)
        code.add_data(self.door.invite(self.cfg["phone_page"] + "/"))
        dots = code.get_matrix()
        dot = max(3, self._s(4))
        picture = tk.Canvas(self.feed, width=dot * len(dots), height=dot * len(dots), bg="#ffffff", highlightthickness=0)
        for y, line in enumerate(dots):
            for x, dark in enumerate(line):
                if dark:
                    picture.create_rectangle(x * dot, y * dot, (x + 1) * dot, (y + 1) * dot, fill="#060d12", width=0)
        picture.pack(anchor="w", padx=(self._s(22), 0), pady=self._s(6))
        self.phone_code = picture
        self.activity += 1
        self.root.after(door.INVITE_SECONDS * 1000, lambda: self._drop_code(picture))
        self._resize()

    def _drop_code(self, picture: tk.Canvas | None = None) -> None:
        """It's used or too old."""
        if self.phone_code and picture in (None, self.phone_code):
            if self.phone_code.winfo_exists():
                self.phone_code.destroy()
                self._resize()
            self.phone_code = None
            if picture:
                self.door.uninvite()

    def _on_phone_new(self, name: str, check: str, answer) -> None:
        """A phone scanned the code. Only a button here lets it in."""
        self._drop_code()
        if self.quitting:
            answer(None)
            return
        self._come_by()
        self._feed_open()
        self._line(f"“{name}” wants to connect to Toby. Does it show {check}?", FG, icon="?", icon_color=WARN)
        self._line("If your phone shows another number, or none, press No: then it's somebody else's. If it's the same: what may it do?", DIM, size=10)
        self._line("You can change this later in /settings, under Phone.", DIM, size=9)
        self._phone_buttons(answer, ("No", None), ("Only see jobs", ["jobs"]), ("Also ask for things", ["jobs", "ask"]),
                            ("Also send and get files", ["jobs", "ask", "files"]))
        self.speak("A phone wants to connect.")

    def _on_phone_file(self, phone: str, name: str, size: str, answer) -> None:
        """The first file from this phone. Your yes counts for the next ones too."""
        if self.quitting:
            answer(False)
            return
        self._come_by()
        self._feed_open()
        self._line(f"“{phone}” wants to send you {name} ({size}). May it?", FG, icon="?", icon_color=WARN)
        self._line(f"It goes to Downloads, in the folder “{phone_files.FOLDER}”. Nothing opens by itself, and programs are refused. "
                   "I ask this only once for this phone.", DIM, size=10)
        self._phone_buttons(answer, ("No", False), ("Yes", True))
        self.speak("Your phone wants to send a file.")

    def _phone_buttons(self, answer, *choices: tuple) -> None:
        if self.phone_question:  # one at a time: the newest
            before = self.phone_question[0]
            before(None)
            self._close_phone_question(before)
        row = tk.Frame(self.feed, bg=BG)
        row.pack(fill="x", anchor="w", padx=(self._s(22), 0), pady=(self._s(2), self._s(4)))
        for label, allowed in choices:
            Chip(row, label, lambda a=allowed: (answer(a), self._close_phone_question(answer)), bg=BG, fill=SURFACE, hover=HOVER, fg=FG,
                 font=(self.font, 10), height=self._s(28), padx=self._s(12)).pack(side="left", padx=(0, self._s(8)))
        self.phone_question = (answer, row)
        self.activity += 1
        self._resize()

    def _close_phone_question(self, answer) -> None:
        if self.phone_question and self.phone_question[0] is answer:
            if self.phone_question[1].winfo_exists():
                self.phone_question[1].destroy()
                self._resize()
            self.phone_question = None

    def _on_phone_gone(self, answer) -> None:
        """Answered, or it left, or it took too long."""
        self._close_phone_question(answer)

    def _get_ngrok(self) -> None:
        """You pressed Get it: that's your yes to the download."""
        self.phone_getting, inbox = True, self.inbox

        def get() -> None:
            try:
                ngrok.get()
                inbox.put(("phone_got", ""))
            except Exception as exc:
                log.info("couldn't get ngrok: %s", type(exc).__name__)
                inbox.put(("phone_got", friendly(exc)))
        threading.Thread(target=get, daemon=True, name="toby-get-ngrok").start()
        self._on_phone_road()

    def _on_phone_got(self, problem: str) -> None:
        self.phone_getting = False
        if problem:
            buddy.notify(f"I couldn't get ngrok: {problem}.", "phone", asked=True)
        self._apply_phone()
        self._on_phone_road()

    def _save_ngrok_key(self, key: str) -> None:
        try:
            ngrok.save_key(key)
        except tools.ToolError as exc:
            buddy.notify(f"I didn't save that: {exc}.", "phone", asked=True)
            return
        self._apply_phone()
        self._on_phone_road()

    def _on_phone_road(self) -> None:
        if self.settings_open:
            self._show_settings("Phone")

    def _toggle_phone(self) -> None:
        self.cfg["phone"] = not self.cfg.get("phone")
        self._save_settings()
        self._apply_phone()

    def _apply_phone(self) -> None:
        cfg, way = self.cfg, self.door
        # the setting is read when it runs: after On, Off, On the last word counts
        threading.Thread(target=lambda: way.open() if cfg.get("phone") else way.close(), daemon=True, name="toby-phone").start()

    def _save_settings(self, redraw: bool = True) -> None:
        config.save(self.cfg)
        self.activity += 1
        if redraw and self.settings_open:
            self._show_settings()

    def _set_name(self, name: str, redraw: bool = True) -> None:
        name = name.strip()
        if name != self.cfg.get("user_name", ""):
            self.cfg["user_name"] = name
            self._save_settings(redraw)

    def _voice_names(self) -> list[str]:
        """Installed Windows voices, e.g. ['Microsoft David Desktop', 'Microsoft Zira Desktop']."""
        if self._voices is None:
            try:
                import comtypes.client

                tokens = comtypes.client.CreateObject("SAPI.SpVoice").GetVoices()
                self._voices = [tokens.Item(i).GetDescription().split(" - ")[0] for i in range(tokens.Count)]
            except Exception:
                log.exception("couldn't list voices")
                self._voices = []
        return self._voices

    def _hear_it(self) -> None:
        """Say a line in the chosen voice, as soon as that voice is there."""
        self.sample_due = self.voice is None
        self.hush()
        own = kokoro.chosen(self.cfg) and kokoro.mix(self.cfg["natural_voice"])[1]
        me = kokoro.label(self.cfg).replace(" (British)", "").replace(" + ", " with ") if own else "how I sound"
        self.speak(f"Hi there. This is {me}.", moment=True, called=True)

    def _engines(self) -> list[str]:
        return [*(["natural"] if kokoro.available() else []), "phonon", "windows"]

    def _install_voice(self) -> str:
        """You said yes to the natural voice (or to Phonon, if that's your choice): get it in the background, then
        switch to it."""
        if not self.voice_installing:
            self.voice_installing = True
            if self.cfg["voice_engine"] == "windows":
                self.cfg["voice_engine"] = "natural"
            self._save_settings(redraw=False)
            threading.Thread(target=self._get_voice, daemon=True, name="toby-voice-install").start()
        return "Okay, I'm getting it. I'll switch when it's ready."

    def _get_voice(self) -> None:
        extra = self.cfg["voice_engine"] == "phonon" and not phonon.ready()
        try:
            if extra:
                phonon.get(lambda percent: self._post("voice_progress", percent))
            else:
                kokoro.install()
        except OSError as exc:
            log.warning("couldn't install the natural voice: %s", exc)
            self._post("voice_kept")
            buddy.notify("I couldn't get the Phonon voice. Try again later in /settings." if extra else
                         "I couldn't install my natural voice. In the toby_ai folder, run: pip install -e .",
                         "voice", asked=True)
        else:
            self._start_voice()
        finally:
            self.voice_installing = False

    def _choices(self) -> tuple | None:
        """(setting, voices, function that says female or male) of the engine you chose; None for Windows."""
        if kokoro.chosen(self.cfg):
            return "natural_voice", kokoro.VOICES, kokoro.kind
        if self.cfg["voice_engine"] == "phonon":
            return "phonon_voice", phonon.VOICES, phonon.kind
        return ("groq_voice", orpheus.VOICES, orpheus.kind) if self.cfg["voice_engine"] == "groq" else None

    def pick_voice(self, engine: str, voice: str) -> None:
        """The CONFIG page: use this voice from now on, and hear it. One that isn't on this PC yet is fetched first."""
        key = {"natural": "natural_voice", "phonon": "phonon_voice"}.get(engine, "voice_name")
        here = kokoro.available() if engine == "natural" else engine == "windows" or phonon.ready()
        if (self.cfg["voice"], self.cfg["voice_engine"], kokoro.mix(self.cfg[key])[0]) != (True, engine, voice):
            self.cfg.update({"voice": True, "voice_engine": engine, key: voice})
            self._save_settings()
            if here:
                self._apply_voice()
        if here:
            self._hear_it()
        else:
            self._install_voice()
            self.sample_due = True  # you hear it when it's there

    def _toggle_engine(self) -> None:
        engines, now = self._engines(), self.cfg["voice_engine"]
        self.cfg["voice_engine"] = engines[(engines.index(now) + 1) % len(engines) if now in engines else 0]
        self._apply_voice()
        self._save_settings()

    def _toggle_kind(self) -> None:
        key, voices, kind = self._choices()
        self.cfg[key] = kokoro.mixed(next(v for v in voices if kind(v) != kind(self.cfg[key])),
                                     *kokoro.mix(self.cfg[key])[1:])
        self._apply_voice()
        self._save_settings()

    def _voice_label(self) -> str:
        now = self.voice.label.replace("Microsoft ", "").replace(" Desktop", "") if self.voice else ""
        return kokoro.label(self.cfg) or now or "Windows default"

    def _apply_voice(self) -> None:
        old, self.voice, self.door.voice = self.voice, None, None
        if old:
            old.close()
        if self.cfg["voice"]:
            threading.Thread(target=self._start_voice, daemon=True, name="toby-voice-init").start()
        self._update_voice_status()

    def _toggle_voice(self) -> None:
        self.cfg["voice"] = not self.cfg["voice"]
        self._apply_voice()
        self._save_settings()

    def _cycle_voice(self, step: int) -> None:
        if choices := self._choices():
            key, voices, kind = choices
            now, *added = kokoro.mix(self.cfg[key])
            same = [v for v in voices if kind(v) == kind(now)]
            self.cfg[key] = kokoro.mixed(same[(same.index(now) + step if now in same else 0) % len(same)], *added)
            self._apply_voice()
            self._save_settings()
            return
        names = self._voice_names()
        if not names:
            return
        current = self.cfg["voice_name"] or (self.voice.label if self.voice else names[0])
        i = next((n for n, v in enumerate(names) if current.lower() in v.lower()), 0)
        self.cfg["voice_name"] = names[(i + step) % len(names)]
        self._apply_voice()
        self._save_settings()

    def _cycle_mix(self, step: int) -> None:
        """The next voice to blend in; one of the choices is none."""
        first, second, percent = kokoro.mix(self.cfg["natural_voice"])
        others = ["", *(v for v in kokoro.VOICES if v != first)]
        second = others[(others.index(second) + step if second in others else 0) % len(others)]
        self.cfg["natural_voice"] = kokoro.mixed(first, second, percent or 30)
        self._apply_voice()
        self._save_settings()

    def _change_mix(self, step: int) -> None:
        first, second, percent = kokoro.mix(self.cfg["natural_voice"])
        self.cfg["natural_voice"] = kokoro.mixed(first, second, max(10, min(90, percent + step)))
        self._apply_voice()
        self._save_settings()

    def _change_rate(self, step: int) -> None:
        self.cfg["voice_rate"] = max(-10, min(10, int(self.cfg["voice_rate"]) + step))
        self._apply_voice()
        self._save_settings()

    def _toggle_main_screen(self) -> None:
        self.cfg["main_screen"] = "bar" if self.cfg.get("main_screen", "hud") == "hud" else "hud"
        self._save_settings()

    def _set_color(self, name: str, custom: str = "") -> None:
        """Personal colors: one of the palettes, or any color you pick."""
        theme.use_palette(name, custom)
        self.cfg["hud_palette"] = name
        if custom:
            self.cfg["hud_accent"] = custom
        self.recolor()
        if self.hud_open():
            self.hud.recolor()
        self._save_settings()

    def _pick_color(self) -> None:
        from tkinter import colorchooser

        _, chosen = colorchooser.askcolor(color=theme.ACCENT, parent=self.root, title="Pick Toby's color")
        if chosen:
            self._set_color("custom", chosen)

    def _cycle_after_open(self) -> None:
        order = ["corner", "full", "hide"]
        now = self.cfg.get("hud_after_open", "corner")
        self.cfg["hud_after_open"] = order[(order.index(now) + 1) % 3 if now in order else 0]
        self._save_settings()

    def _change_nudges(self, step: int) -> None:
        self.cfg["nudge_budget"] = max(0, min(10, self.cfg.get("nudge_budget", 3) + step))
        self._save_settings()

    def _toggle_day_chat(self) -> None:
        self.cfg["day_chat"] = not self.cfg.get("day_chat")
        if self.cfg["day_chat"] and not self.cfg.get("day_wrap"):  # it comes after the wrap, so it needs one
            wrap.set_time(self.cfg, wrap.DEFAULT)
        self._save_settings()

    def _toggle_learn(self) -> None:
        self.cfg["learn"] = not self.cfg.get("learn", True)
        self._save_settings()

    def _change_manner(self, key: str) -> None:
        self.cfg[key] = manner.following(self.cfg, key)
        self._save_settings()

    def _cycle_chat(self) -> None:
        levels = list(chat.LEVELS)
        now = self.cfg["starts_talking"]
        self.cfg["starts_talking"] = levels[(levels.index(now) + 1) % len(levels) if now in levels else 0]
        self._save_settings()

    def starts_talking(self) -> str:
        """What the setting means, for /settings and the CONFIG page."""
        most = chat.LEVELS.get(self.cfg["starts_talking"], (0,))[0]
        return (f"Toby starts a chat up to {most} times a day, at quiet moments" if most else
                "Toby never starts a chat; \"let's chat\" still works")

    def _move_quiet(self, key: str, minutes: int) -> None:
        hour, minute = map(int, self.cfg[key].split(":"))
        now = (hour * 60 + minute + minutes) % (24 * 60)
        self.cfg[key] = f"{now // 60:02}:{now % 60:02}"
        self._save_settings()

    def _allow_nudge(self, kind: str) -> None:
        self.cfg["nudge_never"] = [k for k in self.cfg.get("nudge_never", []) if k != kind]
        self._save_settings()

    def _set_rewind(self, on: bool) -> None:
        self._line(rewind.turn(on, self.cfg), DIM, icon="◆", icon_color=theme.ACCENT)
        if self.settings_open:
            self._show_settings()

    def _wipe_rewind(self) -> None:
        self._line(rewind.wipe(), DIM, icon="◆", icon_color=theme.ACCENT)

    def _toggle_pages(self) -> None:
        self.cfg["rewind_pages"] = not self.cfg.get("rewind_pages", False)
        self._save_settings()

    def _set_context(self, on: bool) -> None:
        self.cfg["context"] = on
        self._save_settings()

    def _set_left_off(self, on: bool) -> None:
        leftoff.switch(self.cfg, on)
        self._save_settings()

    def _toggle_sounds(self) -> None:
        self.cfg["sounds"] = not self.cfg.get("sounds", True)
        self._save_settings()
        self.sound("done")  # so you hear what they are like

    def _toggle_calls(self) -> None:
        self.cfg["quiet_in_calls"] = not self.cfg.get("quiet_in_calls", True)
        self._save_settings()

    def _set_morning(self, at: str) -> None:
        morning.set_time(self.cfg, at)
        self._save_settings()

    def _set_wrap(self, at: str) -> None:
        wrap.set_time(self.cfg, at)
        self._save_settings()

    def _move_wrap(self, minutes: int) -> None:
        self._set_wrap(_moved(self.cfg["day_wrap"], minutes))

    def _set_quiet(self, at: str) -> None:
        self.cfg["quiet_hours"] = at
        self._save_settings()

    def _toggle_write_actions(self) -> None:
        self.cfg["write_actions"] = "ask" if self.cfg.get("write_actions") == "auto" else "auto"
        self._save_settings()

    def _ask_before_messages(self, person: dict) -> None:
        self.cfg["send_at_once"] = [p for p in tools.at_once(self.cfg) if p != person]
        self._save_settings()

    def _tell_messages_ask(self) -> None:
        """Once after the update, if your messages went out by themselves until now."""
        if self.cfg.get("told_messages_ask"):
            return
        before = self.cfg.get("write_actions") == "auto" and not self.cfg.get("ask_messages") and \
            "message_contact" not in (self.cfg.get("permissions") or {})
        self.cfg["told_messages_ask"] = True
        config.save(self.cfg)
        if before and buddy.actions():  # a new user has nothing to get used to
            buddy.notify("New: I ask before each message now, also in your own words. To skip that for one person, say "
                         "\"send my messages to Mom on WhatsApp at once\".", "messages", asked=True, quiet=True)

    def _forget_allowed(self) -> None:
        self.cfg["allowed"] = []
        self._save_settings()

    def _toggle_pro(self) -> None:
        self.cfg["pro_mode"] = not self.cfg.get("pro_mode")
        if self.hud_open():
            self.hud.size = (0, 0)  # redraw: the Tasks page has an extra panel
        self._save_settings()

    def _toggle_shield(self) -> None:
        self.cfg["screen_shield"] = not self.cfg.get("screen_shield", True)
        self._save_settings()

    def _toggle_show_me(self) -> None:
        self.cfg["show_me"] = not self.cfg.get("show_me", False)
        showme.stop()
        self._save_settings()

    def _toggle_show_first(self) -> None:
        self.cfg["show_first"] = driving.show_first = not self.cfg.get("show_first")
        self._save_settings()

    def _toggle_watch_typing(self) -> None:
        self.cfg["watch_typing"] = driving.watch_typing = not self.cfg.get("watch_typing", True)
        self._save_settings()

    def _toggle_helper(self, key: str) -> None:
        self.cfg[key] = 0 if self.cfg.get(key) else time.time()
        self._save_settings()

    def _set_tag(self, tag: str, redraw: bool = True) -> None:
        tag = tag.strip()
        if not any(c.isalnum() for c in tag):  # it needs a word to search for
            tag = config.DEFAULTS["handoff_tag"]
        if tag != self.cfg.get("handoff_tag"):
            self.cfg["handoff_tag"] = tag
            self._save_settings(redraw)

    def _toggle_clips(self) -> None:
        clips.turn(not self.cfg.get("clipboard_history"), self.cfg)
        self._save_settings()

    def _clear_clips(self) -> None:
        clips.wipe()
        self._line("Cleared. I've forgotten what you copied.", DIM, icon="◆", icon_color=theme.ACCENT)

    def _toggle_dictation(self) -> None:
        self.cfg["dictation"] = not self.cfg.get("dictation")
        self._apply_dictation()
        self._save_settings()

    def _apply_dictation(self) -> None:
        inbox = self.inbox  # not self: the key's thread must never hold a window
        if self.cfg.get("dictation") and not private.on():
            dictate.start(self.cfg, lambda state, text: inbox.put(("dictation", state, text)))
        else:
            dictate.stop()

    def _toggle_voice_input(self, redraw: bool = True) -> None:
        self.cfg["voice_input"] = not self.cfg.get("voice_input", True)
        self.input.set_hint(ICON_MIC if self.cfg["voice_input"] else ICON_ENTER)
        self._apply_wake()
        self._save_settings(redraw)

    def _toggle_offline_ears(self) -> None:
        self.cfg["stt_offline"] = not self.cfg["stt_offline"]
        if self.cfg["stt_offline"] and not moonshine.ready():
            threading.Thread(target=moonshine.fetch, daemon=True, name="toby-moonshine").start()
        self._save_settings()

    def _toggle_wake(self) -> None:
        self.cfg["wake_word"] = not self.cfg["wake_word"]
        self._apply_wake()
        self._save_settings()

    def _apply_wake(self) -> None:
        """Open or close the hands-free mic, as the settings say."""
        if self.wake:
            self.wake.close()
            self.wake = None
        if self.cfg["wake_word"] and self.cfg.get("voice_input", True) and not private.on():
            self._show_wake(WARN, f"Getting ready for “{wake.phrase()}”")
            threading.Thread(target=self._start_wake, daemon=True, name="toby-wake-init").start()
        else:
            self.wake_status["text"].master.pack_forget()

    def _show_wake(self, color: str, text: str) -> None:
        self._set_status(self.wake_status, color, text)
        self.wake_status["text"].master.pack(side="left", padx=(0, self._s(16)))

    def _start_wake(self) -> None:
        """Worker thread: the models (16 MB, once), then the mic."""
        try:
            if not wake.ready():
                kokoro.download(files=wake.FILES)
            if not turn.ready():
                turn.fetch()
            listener = wake.Listener(lambda: self._post("wake"),
                                     deaf=lambda: self.recorder.recording or self.dictating or bool(self.voice and self.voice.talking()))
        except Exception:
            log.exception("couldn't listen for the wake phrase")
            self._post("wake_failed")
        else:
            self._post("wake_ready", listener)

    def _on_wake_ready(self, listener) -> None:
        if self.wake or self.quitting or private.on() or not (self.cfg["wake_word"] and self.cfg.get("voice_input", True)):
            listener.close()  # you changed your mind meanwhile
            return
        self.wake = listener
        self._show_wake(theme.ACCENT, f"Listening for “{wake.phrase()}”")
        self._resize()

    def _on_wake_failed(self) -> None:
        if self.cfg["wake_word"] and not private.on() and not self.wake:
            self._show_wake(WARN, f"Can't listen for “{wake.phrase()}”")

    def _toggle_end_of_turn(self) -> None:
        self.cfg["end_of_turn"] = not self.cfg["end_of_turn"]
        self._save_settings()

    def _toggle_listen_after(self) -> None:
        self.cfg["listen_after"] = not self.cfg["listen_after"]
        self._save_settings()

    def _tell_listening(self) -> None:
        """The mic used to open by itself after a question. Now that's yours to switch on: said once, to who had it on."""
        if "answer_aloud" in self.cfg:
            was_on = self.cfg.pop("answer_aloud")
            config.save(self.cfg)
            if was_on:
                buddy.notify("When I ask you something, I don't open the microphone by myself any more. If you liked that, "
                             "turn on \"After a question\" in /settings.", "microphone", asked=True, quiet=True)

    def _cycle_hotkey(self, step: int) -> None:
        keys = list(HOTKEYS)
        current = self.cfg.get("hotkey", "ctrl+space")
        i = keys.index(current) if current in keys else 0
        self.cfg["hotkey"] = keys[(i + step) % len(keys)]
        self._ask_for_hotkeys()
        self._save_settings()

    def _cycle_model(self, step: int) -> None:
        models = list(self.MODELS)
        if self.cfg["model"] not in models:
            models.insert(0, self.cfg["model"])
        self.cfg["model"] = models[(models.index(self.cfg["model"]) + step) % len(models)]
        self.assistant.brain.model = self.cfg["model"]
        self._save_settings()

    def _change_budget(self, step: int) -> None:
        b = self.cfg["daily_token_budget"] + step * self.BUDGET_STEP
        self.cfg["daily_token_budget"] = max(self.BUDGET_MIN, min(self.BUDGET_MAX, b))
        self._save_settings()

    def _toggle_mute(self) -> None:
        self.muted = not self.muted
        self._feed_clear()
        self._feed_open()
        self._after_mute()

    def _after_mute(self) -> None:
        self.door.muted = self.muted
        if self.muted and self.voice:
            self.voice.stop()
        self.menu.entryconfigure(0, label="Unmute voice" if self.muted else "Mute voice")
        self._update_voice_status()
        self._line("Voice muted." if self.muted else "Voice on.", DIM, icon="◆", icon_color=theme.ACCENT)
        self._schedule_collapse()

    def _clear(self) -> None:
        self.assistant.brain.reset()
        self._feed_clear()
        self._feed_open()
        self._line("Conversation cleared.", DIM, icon="◆", icon_color=theme.ACCENT)
        self._schedule_collapse()

    # ---- private mode and presenting (private.py, shield.py) ----

    def _show_signs(self) -> None:
        """Next to the settings, always: private mode's switch, and whatever is on now."""
        self.mic_sign = self.recorder.recording or self.dictating or bool(minutes.current())
        here, presenting = private.on(), bool(self.cfg.get("presenting"))
        for sign, text, color in (("private", "● Private · end" if here else "Go private", WARN if here else FAINT),
                                  ("presenting", "● Presenting · end" if presenting else "", WARN),
                                  ("mic", "● Mic on" if self.mic_sign else "", ERR)):
            label = self.signs[sign]
            label.configure(text=text, fg=color)
            if text:
                label.pack(side="right", anchor="n", padx=(0, self._s(10)), pady=(self._s(4), 0), before=self.bug_canvas)
            else:
                label.pack_forget()
        self.menu.entryconfigure(3, label="End private mode" if here else "Go private")
        self.menu.entryconfigure(4, label="Stop presenting" if presenting else "I'm presenting")

    def _close_mic(self) -> None:
        if self.recorder.recording:
            self._cancel_talk()

    def set_private(self, on: bool, redraw: bool = False) -> None:
        """The switch. Only a click or typed words at this PC may call it with False."""
        if on == private.on():
            self._tell("You're private already." if on else "You're not in private mode.")
            return
        self._go_private() if on else self._leave_private()
        if redraw:
            self._show_settings("Private mode")

    def _go_private(self) -> None:
        going, saved = private.go()  # first: from here on nothing goes out and nothing is kept
        self.door.look()  # your phone's line closes now, not in a second
        self.recorder.stop()  # what was heard is thrown away
        self.input.set_hint(ICON_MIC)
        self._apply_wake()
        self._apply_dictation()
        if self.voice:
            self.voice.stop()
        self.answer_due = self.dictating = False
        driving.stop()
        for task in self.runner.active():
            self.runner.cancel(task.id)
        chat.close()
        buddy.replied()
        showme.drop()
        threading.Thread(target=self._check_ai, daemon=True, name="toby-brain-check").start()
        self._forget_talk()
        self._tell("You're private. The microphone is off, nothing leaves this PC and I keep nothing. "
                   "It stays like this until you end it here.", *(
            [f"On its way when you said it: {', '.join(going)}. I cut that off, but what was sent already may have arrived."] if going else []),
            *([] if saved else ["I couldn't write it down, so if I restart, you have to do this again."]),
            "What I was doing is cancelled. Rules, watches and reminders wait. Your browser, Claude Code and other programs "
            "go on as they were.")

    def _leave_private(self) -> None:
        try:
            private.leave()
        except OSError:
            log.exception("couldn't end private mode")
            self._tell("I couldn't save that, so you're still private. Try again in a moment.")
            return
        for task in self.runner.active():
            if task.private:
                self.runner.cancel(task.id)
        self.runner.tasks[:] = [t for t in self.runner.tasks if not t.private or t.active]
        self._forget_talk()
        self._apply_wake()
        self._apply_dictation()
        threading.Thread(target=self._check_ai, daemon=True, name="toby-brain-check").start()
        self._tell("Private mode is over. I kept nothing of it.")

    def _forget_talk(self) -> None:
        self._answer_confirm(False)  # what it was about is cancelled
        carry.forget_all()
        self.assistant.brain.reset()
        self.assistant.last_request = ""
        self._feed_clear()
        self._show_signs()

    def set_presenting(self, on: bool, redraw: bool = False) -> None:
        self.cfg["presenting"] = on
        self._save_settings(redraw=False)
        self._show_signs()
        if on and self.voice:
            self.voice.stop()
        if on and self.pending_confirm:  # ask again, without what it's about
            done, box, _ = self.pending_confirm
            self._feed_clear()
            self._on_confirm(self.confirm_question, done, box, next((e for e in self.confirm_waiting if e.get("shown")), None))
        if redraw:
            self._show_settings("Presenting")
            return
        self._tell("I cover private things and stay silent until you say you're done presenting. I can't tell when that is: by "
                   "myself I only notice Meet and Teams, not Discord, a projector or a camera. Your other windows aren't covered."
                   if on else "Okay, everything is back.")

    def _tell(self, text: str, *more: str) -> None:
        if self.phone_ask:
            self.door.answer(*self.phone_ask, text)
        if not self.pending_confirm:
            self._feed_clear()
        self._feed_open()
        self._line(text, FG, size=12)
        for line in more:
            self._line(line, DIM, size=10)
        self.busy = bool(self.runner.active())
        self.thinking_since = None
        self._status(READY_SUBTITLE)
        self._set_bug("idle")
        self.activity += 1
        self._schedule_collapse()

    def _submit(self, text: str, spoken: bool = False, afar: bool = False) -> None:
        said = normalize(text)
        if afar and lifts(said):
            self._on_reply("I only do that when you say it here at the PC, because it takes a protection away or it's your turn there.", True)
            return
        sees = not self.phone_ask or phones.may(self.phone_ask[0], "private")  # the answer to a note by mail stays here
        if afar and not sees and orchestrator.TODAY.fullmatch(said.replace("’", "'")):  # that's the log, in words
            self._on_reply(phones.HIDDEN, True)
            return
        if (switch := private.asked(said)) is not None:
            self.set_private(switch)
            return
        if (switch := shield.asked(said)) is not None:
            self.set_presenting(switch)
            return
        if not self.runner.active():  # a fresh start; with tasks running, keep their lines
            self.turn_ok = True
            self._feed_clear()
        self.busy = True
        self._feed_open()
        if spoken:
            self._line(f"“{text}”", FG, icon=ICON_MIC, icon_color=theme.ACCENT, icon_font=self.icon_font)
        else:
            self._line(text, DIM, icon="›", icon_color=theme.ACCENT)
        self.answer_due = False
        if self.voice:
            self.voice.stop()
        if driving.go_on(text):
            self._on_reply("Okay. I'll look at the screen again and go on.", True, called=spoken)
            return
        kept_out = chat.off_record() or private.on()
        kind, steered = orchestrator.route(text, self.runner)
        if kept_out and self.history[-1:] == [text]:  # not in what the up arrow brings back
            self.history.pop()
            self.history_pos = len(self.history)
        if kind == "private":  # it starts or ends: what was said isn't left on the screen
            self._feed_clear()
        if kind.startswith("undo") and steered is None:
            self._undo(kind[5:])
            return
        if steered is not None:  # about a task that's already going: answered here, no new task
            self._on_reply(steered, True, called=spoken)
            return
        self._set_bug("thinking")
        if chat.off_record() or private.on():
            self.runner.submit(chat.HIDDEN, spoken, secret=text, afar=afar, sees=sees)
            self._status("Thinking…")
            return
        self.runner.submit(text, spoken, afar=afar, sees=sees)
        # the thread gets only the inbox, never self: Tk dies if a background thread drops the last reference to a window
        threading.Thread(target=find_related, args=(text, self.inbox), daemon=True, name="toby-recall").start()
        n = len(self.runner.active())
        self._status("Thinking…" if n == 1 else f"Working on {n} things…")

    # ============================================ events (called from worker thread) ==

    def _collect(self) -> None:
        gc.collect()
        self.root.after(10_000, self._collect)

    def _post(self, *msg) -> None:
        self.inbox.put(msg)

    def thinking(self, on: bool) -> None:
        self._post("thinking", on)

    def waiting(self, seconds: float, why: str) -> None:
        self._post("line", f"{why} in {seconds:.0f}s…", WARN, "◷")

    def result(self, name: str, args: dict, result: str) -> None:
        if private.quiet():  # the HUD would keep it
            return
        self._post("result", name, args, result)

    def _on_result(self, name: str, args: dict, result: str) -> None:
        self.results.append((name, args, result))
        self.result_times.append(time.time())
        for title, url in web.links(result) if name == "web_answer" else ():
            link = self._line(title, theme.ACCENT, icon="↗", icon_color=theme.ACCENT, size=10)
            pressable(link, lambda u=url: self._open_page(u))
        prompt = result.partition("\n\n")[2] if name == "claude_prompt" and not result.startswith("error") else ""
        if prompt:  # all of it: "send it" is your OK for exactly this
            self._line(prompt.replace(" Rules: ", "\nRules: ").replace(" Check: ", "\nCheck: "), theme.ACCENT, icon="✎", icon_color=theme.ACCENT, size=10)
        shown = "" if name != "notes" or result.startswith("error") else args["text"] if args.get("action") == "draft" else \
            "Show it in your notes" if result.startswith(tools.YOUR_DRAFT) else ""
        if shown:
            draft = self._line(shown, theme.ACCENT, icon="✎", icon_color=theme.ACCENT, size=10)
            pressable(draft, lambda: subprocess.Popen(["explorer", "/select,", str(config.NOTES_FILE)]))

    def _open_page(self, url: str) -> None:
        try:
            private.browse(url)
        except private.Private as exc:
            self._line(str(exc), WARN, icon="!", icon_color=WARN)

    def in_full(self) -> bool:
        """Whether you see whole texts now. The HUD's cards cut them, so there a question shows it all."""
        return not self.hud_open() and not tasks.from_afar()

    def notice(self, text: str) -> None:
        self._post("line", text, DIM, "↻")

    def action_start(self, desc: str) -> int:
        if private.quiet():  # its steps stay in the list of tasks for a while
            desc = "doing what you asked"
        aid = next(self.action_ids)
        task = tasks.current()
        if task:
            task.steps.append([desc, None])
        self._post("action_start", aid, desc)
        return aid

    def action_end(self, aid: int, ok: bool, note: str) -> None:
        if private.quiet() and not note.startswith(private.SORRY):
            note = ""
        task = tasks.current()
        if task and task.steps:
            task.steps[-1][1:] = [ok, note]
        self._post("action_end", aid, ok, note)

    def step_undo(self, aid: int, action_id: str) -> None:
        self._post("step_undo", aid, action_id)

    def confirm(self, question: str) -> bool:
        task = tasks.current()
        tool, args = (task.asking if task and task.asking else ("", {}))

        def steered() -> bool:  # cancelled or redirected: the question no longer stands
            return bool(task and (task.cancelled.is_set() or task.inbox))

        entry = {"asked": time.time(), "question": question, "tool": tool, "args": args,
                 "task": task.text if task else "", "shown": False, "of": task}
        self.confirm_waiting.append(entry)
        try:
            with self.confirm_lock:  # one question on screen at a time
                if task:
                    task.status = "waiting"
                entry["shown"] = True
                done, box = threading.Event(), {"ok": entry.get("early", False)}
                if "early" not in entry and not steered():  # answered from the queue before its turn: no need to ask
                    self._post("confirm", question, done, box, entry)
                    while not done.wait(0.05):
                        if steered():
                            self._post("withdraw", done)
                            done.wait()
                if task:
                    task.status = "running"
                    task.asking = None
        finally:
            self.confirm_waiting.remove(entry)
        entry.update(answered=time.time(), ok=box["ok"])
        del entry["shown"], entry["of"]
        if private.quiet():
            return box["ok"]
        entry["args"] = {k: str(v)[:200] for k, v in args.items()}
        self.decisions.append(entry)
        config.add_decision(entry)
        return box["ok"]

    def notify(self, msg: str) -> None:
        self._post("notify", msg)

    # ============================================ main-thread message handling ========

    def _drain(self) -> None:
        try:
            while True:
                kind, *args = self.inbox.get_nowait()
                getattr(self, f"_on_{kind}")(*args)
        except queue.Empty:
            pass
        except Exception:
            log.exception("ui message failed")
        if not self.quitting or self.inbox.qsize():
            self.root.after(30, self._drain)

    def _on_thinking(self, on: bool) -> None:
        self.thinking_since = time.time() if on else None
        if on:
            self._set_bug("thinking")

    def _on_line(self, text: str, color: str, icon: str) -> None:
        self._line(text, color, icon=icon, icon_color=color)

    def _on_action_start(self, aid: int, desc: str) -> None:
        self._feed_open()
        row = self._row()
        icon = tk.Label(row, text=SPIN[0], fg=theme.ACCENT, bg=BG, font=(self.font, 11, "bold"), width=2, anchor="w")
        icon.pack(side="left")
        text = tk.Label(row, text=desc + "…", fg=DIM, bg=BG, font=(self.font, 11), anchor="w", justify="left",
                        wraplength=self.wrap - self._s(22))  # why it failed must be readable in full
        text.pack(side="left")
        self.actions[aid] = {"icon": icon, "text": text, "desc": desc, "running": True}
        self._set_bug("working")
        self._status(desc[:1].upper() + desc[1:] + "…")
        self._resize()
        self.door.look()

    def _on_action_end(self, aid: int, ok: bool, note: str) -> None:
        a = self.actions.get(aid)
        if not a:
            return
        a["running"] = False
        a["icon"].configure(text="✓" if ok else "✖", fg=OK if ok else ERR)
        a["text"].configure(text=a["desc"] + (f"  ·  {note}" if note else ""), fg=FG if ok else DIM)
        self._resize()
        self.turn_ok = self.turn_ok and ok
        if not any(x["running"] for x in self.actions.values()):
            self._set_bug("thinking" if self.thinking_since else "idle")

    def _on_step_undo(self, aid: int, action_id: str) -> None:
        """UNDO behind a step in another app, or that there's no way back. action_id: '' = none."""
        a = self.actions.get(aid)
        if not a:
            return
        link = tk.Label(a["text"].master, text="UNDO" if action_id else "can't undo", fg=theme.ACCENT if action_id else FAINT,
                        bg=BG, font=(self.font, 9))
        a["text"].configure(wraplength=self.wrap - self._s(22 + 80))  # room for it
        link.pack(side="left", padx=(self._s(10), 0))
        if action_id:
            pressable(link, lambda: self._undo_step(link, action_id))
        self._resize()

    def _undo_step(self, link: tk.Label, action_id: str) -> None:
        link.destroy()  # once is enough
        self._undo(action_id)

    def _on_confirm(self, question: str, done: threading.Event, box: dict, entry: dict | None = None, show: bool = False) -> None:
        """show: you pressed Show it, though others may see the screen."""
        self.confirm_since = time.monotonic()
        hidden = self.confirm_hidden = shield.watched(self.cfg) and not show
        keys = self._come_by()
        self._feed_open()
        self._line("I need your OK. It isn't shown, because others may see your screen." if hidden else question, FG, icon="?", icon_color=WARN)
        if not hidden:
            self._details(entry or {})
        buttons = tk.Frame(self.feed, bg=BG)
        buttons.pack(fill="x", anchor="w", padx=(self._s(22), 0), pady=(self._s(2), self._s(4)))
        choices = [("Allow  ⏎" if keys else "Allow", OK, YES_FILL, YES_HOVER, lambda: self._answer_confirm(True)),
                   ("Deny  esc" if keys else "Deny", ERR, NO_FILL, NO_HOVER, lambda: self._answer_confirm(False))]
        if details.may_ok_rest(entry):
            choices.insert(1, ("Allow for this task", OK, SURFACE, HOVER, lambda: self.allow_rest(entry)))
        if hidden:  # never a yes to what you can't read
            choices = [("Show it", FG, SURFACE, HOVER, lambda: (buttons.destroy(), self._on_confirm(question, done, box, entry, True))),
                       choices[-1]]
        for label, fg, fill, hover, answer in choices:
            Chip(buttons, label, answer, bg=BG, fill=fill, hover=hover, fg=fg,
                 font=(self.font, 10), height=self._s(28), padx=self._s(14)).pack(side="left", padx=(0, self._s(8)))
        self.pending_confirm = (done, box, buttons)
        self.confirm_entry = entry
        self.confirm_question = question  # shown by the HUD's Approve/Deny
        self._set_bug("idle")
        self._status("Waiting for your OK", WARN)
        self.sound("ask")
        self.speak("I need your go-ahead for that.")
        self.door.look()
        self._resize()
        if keys:
            self._focus()

    def _details(self, entry: dict) -> None:
        """The card under the question: exactly what will happen, complete."""
        rows = details.of(entry)
        if not rows:
            return
        card = tk.Frame(self.feed, bg=SURFACE)
        card.pack(fill="x", anchor="w", padx=(self._s(22), 0), pady=(self._s(2), self._s(4)))
        card.columnconfigure(1, weight=1)
        for n, (label, value) in enumerate(rows):
            tk.Label(card, text=label, fg=DIM, bg=SURFACE, font=(self.font, 9), anchor="nw").grid(
                row=n, column=0, sticky="nw", padx=self._s(8), pady=self._s(2))
            text = tk.Text(card, wrap="word", bg=SURFACE, fg=WARN if label == "Amount" else FG, font=(self.font, 10), bd=0,
                           highlightthickness=0, width=1, height=1, cursor="arrow")
            text.insert("1.0", value)
            text.grid(row=n, column=1, sticky="ew", padx=(0, self._s(8)), pady=self._s(2))
            self.root.update_idletasks()  # the width is needed to know how many lines it takes
            lines = text.count("1.0", "end", "displaylines")
            lines = lines[0] if isinstance(lines, tuple) else lines or 1
            text.configure(height=min(lines, 10), state="disabled")
            if lines > 10:
                tk.Label(card, text=f"{lines} lines: scroll here to read all of it", fg=DIM, bg=SURFACE, font=(self.font, 9)).grid(
                    row=n, column=0, sticky="sw", padx=self._s(8))

    def allow_rest(self, entry: dict) -> None:
        """Yes to this step, and to more like it in the same task."""
        if entry.get("shown") and details.may_ok_rest(entry):
            details.ok_rest(entry["of"], entry["tool"])
            self._answer_confirm(True)

    def _on_withdraw(self, done: threading.Event) -> None:
        if self.pending_confirm and self.pending_confirm[0] is done:
            self._answer_confirm(False)

    def answer_entry(self, entry: dict, ok: bool) -> None:
        """Approve or deny any request in the queue, not only the one on screen."""
        if entry.get("shown"):
            self._answer_confirm(ok)
        elif entry in self.confirm_waiting:
            entry["early"] = ok

    def _answer_confirm(self, ok: bool) -> None:
        if not self.pending_confirm or ok and self.confirm_hidden and shield.watched(self.cfg):
            return
        done, box, buttons = self.pending_confirm
        self.pending_confirm = None
        for child in buttons.winfo_children():
            child.destroy()
        tk.Label(buttons, text="Allowed" if ok else "Declined", fg=OK if ok else DIM, bg=BG,
                 font=(self.font, 10, "italic")).pack(side="left")
        box["ok"] = ok
        done.set()
        self._set_bug("thinking" if ok else "idle")
        self._status("Thinking…" if ok else READY_SUBTITLE)

    def _on_related(self, found: list) -> None:
        self.related.append(found)

    def _on_task_done(self, task: tasks.Task) -> None:
        self.door.look()
        asker = self.door.finished(task)
        try:
            history.remember(task)
        except OSError:  # a full disk mustn't cost you the answer
            log.warning("couldn't save the task history", exc_info=True)
        if task.status == "cancelled" or task.work or not task.reply:  # no reply: you left the chat meanwhile
            self.busy = bool(self.runner.active())
            if task.status == "cancelled":
                if not private.on() and not task.private:
                    self._line(f"Cancelled: {task.text}", DIM, icon="–", icon_color=DIM)
            elif not task.ok:  # a rule ran: you didn't ask just now, so only a problem is worth saying
                buddy.notify(task.reply, "automation", asked=True)
            self._schedule_collapse()
            if not self.busy:
                self._status(READY_SUBTITLE)
                self._set_bug("idle")
            return
        self.quiet_reply = bool(asker)
        aloud = self._on_reply(task.secret or buddy.finished(task), task.ok, self._is_moment(task), called=task.spoken)
        if not aloud and time.time() - task.started - task.waited >= buddy.LONG_TASK:
            self.sound("done" if task.ok else "wrong")
        self.quiet_reply = False
        task.secret = ""
        self._offer_tip(task)
        self._buddy_break()
        if task.steps and task.ok and not task.private:  # after a failure, a chat is the last thing you need
            chat.job_done(task.text, time.time() - task.started - task.waited, self.cfg)
        chat.offer()

    def _is_moment(self, task: tasks.Task) -> bool:
        """Whether Orpheus may say this answer: a chat, or the end of a big job with nothing private in it."""
        if task.secret or not task.ok:
            return False
        big = time.time() - task.started - task.waited >= buddy.LONG_TASK
        return chat.said_it(task.reply) or big and bool(task.skills) and task.skills <= orpheus.NOT_PRIVATE

    def _on_automation(self, rule: dict) -> None:
        """A rule's trigger happened: its steps become a task, unless the last run is still going."""
        text, run_tool = f"Rule: {automations.when(rule)}", self.assistant.run_tool
        if not any(t.text == text for t in self.runner.active()):
            self.runner.submit(text, work=lambda _: automations.perform(rule, run_tool))

    def _offer_tip(self, task: tasks.Task) -> None:
        """You did something the long way: mention the trick (buddy.tip keeps it to one a day)."""
        others = self.runner.active()
        name, _, result = self.results[-1] if self.results else ("", {}, "")
        typed = [t for t in self.runner.tasks if not t.spoken]
        if others:
            buddy.tip("steer", "By the way, you can steer me while I work: ask \"what are you working on?\", "
                               f"or say \"cancel task {others[0].id}\".")
        elif name == "find_files" and result.startswith("no files") and self.result_times[-1] > task.started \
                and semantic.available() and len(semantic.index("documents")):
            buddy.tip("search", "Can't remember a file's name? Tell me what it's about, like "
                                "\"find my notes about taxes\".")
        elif name.startswith("calendar_") and self.result_times[-1] > task.started and not self.cfg.get("meeting_prep"):
            buddy.tip("meeting_prep", "I can show you a quiet card before each meeting: who's coming, your last mails "
                                      "with them and related files. Turn on Meeting prep in /settings.")
        elif not self.cfg.get("day_wrap") and time.localtime().tm_hour >= 16 and len(buddy.done_today()) >= 3:
            buddy.tip("wrap", "Want three lines at the end of each day: what got done, what's still open, and "
                              "tomorrow's first thing? Say \"wrap up my day at 6 pm\".")
        elif buddy.just_changed():
            buddy.tip("undo", "By the way, if I ever get something wrong, just say \"undo that\".")
        elif len(typed) >= 5 and self.cfg.get("voice_input", True) and self.hotkey_label \
                and not config.usage_today().get("audio_seconds"):
            buddy.tip("voice", f"By the way, you can hold {self.hotkey_label} and just talk to me.")

    def _on_reply(self, reply: str, ok: bool, moment: bool = False, called: bool = False) -> bool:
        if self.phone_ask:
            self.door.answer(*self.phone_ask, reply)
        still = len(self.runner.active())
        self.busy = bool(still)
        self.thinking_since = None
        self._status(READY_SUBTITLE if not still else f"Still working on {still} more…")
        self._set_bug("talking")
        aloud = self._say(reply, color=FG if ok else WARN, sorry=not ok, moment=moment, called=called)
        talk_time = min(4.0, 0.6 + len(reply) / 45)
        if not ok:
            self.root.after(int(talk_time * 1000), lambda: self._set_bug("error", 1.6))
        elif still:
            self.root.after(int(talk_time * 1000), lambda: self.busy and self._set_bug("working"))
        elif self.actions and self.turn_ok:
            self.root.after(int(talk_time * 1000), lambda: self._set_bug("happy", 1.2))
        else:
            self._set_bug("talking", talk_time)
        self.activity += 1
        self._schedule_collapse()
        return aloud

    def _on_notify(self, msg: str, timer: buddy.Message | None = None) -> None:
        timer = timer or buddy.Message(msg, "timer", True)
        if shield.on(self.cfg):  # a timer's name can be private: it follows once this is over
            buddy.hold(timer)
            msg = f"Time's up. I'll say what for when {shield.OVER[shield.why(self.cfg) or 'sharing']}."
        else:
            timer.drawn = time.monotonic()
        self._come_by()
        if time.monotonic() - self.told > 10:  # else it would wipe away what you haven't read yet
            self._feed_clear()
        self.told = time.monotonic()
        self._feed_open()
        self._line(msg, FG, icon="◆", icon_color=WARN, size=12)
        if not self.speak(msg, called=True):
            self.sound("ring")
        self._set_bug("happy", 2.0)
        self.activity += 1
        self._schedule_collapse()

    def _on_buddy(self, message: buddy.Message) -> None:
        """Something Toby says unasked: added below what's there, never taking the keyboard."""
        if message.kind == "timer":
            return self._on_notify(message.text, message)
        if message.ready and shield.on(self.cfg):  # a reminder that was on its way just as you went private
            return buddy.hold(message)
        if not self.visible and not self.hud_open():
            self.show(focus=False)
        self._feed_open()
        self._line(message.text, FG, icon="◆", icon_color=theme.ACCENT)
        self.told = message.drawn = time.monotonic()
        if message.asked:
            if not message.quiet:
                self.speak(message.text, moment=message.kind in ("day chat", "focus"))
        else:
            if buddy.own(message.kind):  # he starts a conversation, so you hear him
                self.speak(message.text)
            row = tk.Frame(self.feed, bg=BG)
            row.pack(fill="x", anchor="w", padx=(self._s(22), 0), pady=(self._s(2), self._s(4)))
            answers = [(message.no, lambda: self._answer_nudge(message, False))] if message.no else []
            answers.append(("Never", lambda: self._answer_nudge(message, True)))
            if message.button:
                answers.insert(0, (message.button[0], lambda: self._accept_nudge(message)))
            for label, press in answers:
                Chip(row, label, press, bg=BG, fill=SURFACE,
                     hover=HOVER, fg=DIM, font=(self.font, 10), height=self._s(26),
                     padx=self._s(12)).pack(side="left", padx=(0, self._s(8)))
            self.nudge_row = row
            self._resize()
        self.activity += 1
        self._schedule_collapse()

    def _on_handoff(self, text: str) -> None:
        """A note you sent from your phone: the same as typing it here."""
        if self.quitting or private.on():  # it came in just as you went private; and a note may never end that
            return
        if not self.visible and not self.hud_open():
            self.show(focus=False)
        self._submit(text, afar=True)

    def _on_phone_ask(self, phone: str, ask: str, text: str, at: float, spoken: bool = False) -> None:
        """You typed or said it on your phone: the same as here, but what it needs a yes for always asks."""
        if self.quitting or not self.door.still(phone, at):
            return
        if not self.visible and not self.hud_open():
            self.show(focus=False)
        before = {t.id: len(t.changes) for t in list(self.runner.tasks)}
        self.phone_ask = phone, ask
        try:
            self._submit(text, spoken, afar=True)
        finally:
            self.phone_ask = None
        now = list(self.runner.tasks)
        for t in now:
            if len(t.changes) > before.get(t.id, 0):
                t.afar, t.sees = True, phones.may(phone, "private")  # changed from the phone, so from here on it's like one from there
                journal.changed(t)
        self.door.began(phone, ask, [t for t in now if t.id not in before and t.afar])
        self.door.look()

    def _on_phone_answer(self, phone: str, q: str, yes: bool) -> None:
        """Yes or No on your phone. It counts for that very question, once; what you said here first stays."""
        entry = self.door.question(phone, q)
        if entry and not entry.get("shown"):  # another one is on the screen now
            entry.setdefault("early", yes)
        elif entry and self.confirm_entry is not entry:  # it's just coming on the screen: right after that
            self._post("phone_answer", phone, q, yes)
            return
        elif entry and self.pending_confirm:
            self._answer_confirm(yes)
        else:
            return
        self.door.decided(phone, yes)
        self.door.look()

    def _on_phone_permission(self, phone: str, skill: str, to: str) -> None:
        """Your phone may only make him ask more. Asking less is for you, here."""
        if self.quitting or self.door.refuses_line(phone) or not phones.may(phone, "ask"):
            return
        if skill not in tools.names(self.cfg) or to not in tools.stricter(skill, self.cfg):
            if skill not in tools.names(self.cfg) or to != tools.permission(skill, self.cfg):  # it's like that already: just show it
                self.door.refuse(phone, "That makes me ask less, so only you can do it at the PC, under Permissions.")
        else:
            tools.set_permission(skill, to, self.cfg)
            config.save(self.cfg)
            self.door.did(phone, f"set {skill.replace('_', ' ')} to {to}")
        self.door.page(phone, "Permissions")

    def _on_phone_mute(self, phone: str) -> None:
        """No voice at the PC. It comes back only here."""
        if self.quitting or self.door.refuses_line(phone) or not phones.may(phone, "ask"):
            return
        if not self.muted:
            self.muted = True
            self._feed_open()  # not cleared: a question may be on it
            self._after_mute()
            self.door.did(phone, "muted him at the PC")
        self.door.page(phone, "Voice and brain")

    def _on_back(self, backs: list[survive.Back]) -> None:
        """Tasks from before a crash or a restart: say where you two were, and go on."""
        if self.quitting or not backs or private.on():  # you went private meanwhile: it waits for the next start
            return
        buddy.notify(survive.words(backs), "where we were", asked=True, quiet=True)
        for back in backs:
            if not back.ends:
                self.busy = True
                self.runner.submit(back.text, back=back)

    def _undo(self, action_id: str = "") -> None:
        """Undo that change, or the last one, on a worker thread: it may need the network."""
        inbox, action_id, asker = self.inbox, action_id or buddy.last_change(), self.phone_ask
        threading.Thread(target=lambda: inbox.put(("undone", action_id, *buddy.undo(action_id), asker)), daemon=True,
                         name="toby-undo").start()

    def _on_undone(self, action_id: str, said: str, ok: bool, asker: tuple[str, str] | None = None) -> None:
        if said.startswith("Undone: "):
            orchestrator.undone(action_id, said.removeprefix("Undone: ").rstrip("."), self.runner)
        self.phone_ask = asker
        try:
            self._on_reply(said, ok)
        finally:
            self.phone_ask = None

    def _answer_nudge(self, message: buddy.Message, never: bool) -> None:
        buddy.answer(message, never)
        if buddy.own(message.kind):
            chat.close()
        self._close_nudge("Okay, never again. You can change that in /settings." if never else
                          "Okay, I won't." if message.talk else "Okay, not today.")

    def _accept_nudge(self, message: buddy.Message) -> None:
        try:
            said = buddy.accept(message)
        except OSError:
            log.exception("couldn't do what was offered")
            said = "That didn't work. Run  toby logs  to see why."
        if said:
            self._close_nudge(said)

    def _close_nudge(self, said: str) -> None:
        self.answer_due = False
        if self.recorder.recording and self.talk_source == "answer":  # you answered with a button
            self._cancel_talk()
        if self.nudge_row and self.nudge_row.winfo_exists():
            for child in self.nudge_row.winfo_children():
                child.destroy()
            tk.Label(self.nudge_row, text=said, fg=DIM, bg=BG, font=(self.font, 10, "italic")).pack(side="left")
        self.activity += 1
        self._schedule_collapse()

    def _pump_buddy(self) -> None:
        if not self.quitting:
            if self.voice and shield.silent(self.cfg):  # sharing may have started mid-sentence
                self.answer_due = False
                self.voice.stop()
            self._voice_news()
            self._buddy_break(False)
            try:
                self.door.look()
                rewind.tick(self.cfg)
                second.tick()
                if private.on():
                    self.root.after(1000, self._pump_buddy)
                    return
                chat.tick(self.cfg, bool(self.runner.active() or self.recorder.recording or self.dictating
                                         or self.voice and self.voice.talking()))
                minutes.tick()
                learn.tick(self.cfg, bool(self.runner.active()))
                living.tick(self.cfg)
                away.tick(self.runner, self.cfg)
                if morning.due(self.cfg):
                    threading.Thread(target=morning.deliver, args=(self.cfg,), daemon=True, name="toby-morning").start()
                if wrap.due(self.cfg):
                    threading.Thread(target=wrap.deliver, args=(self.cfg, wrap.still_open(self.runner)), daemon=True,
                                     name="toby-wrap").start()
            except Exception:  # e.g. the disk is full: try again next second
                log.exception("rewind or the day wrap failed")
            self.root.after(1000, self._pump_buddy)

    def _buddy_break(self, natural_break: bool = True) -> None:
        try:
            buddy.pump(natural_break)
        except Exception:  # a Windows call failed: the message stays held for the next try
            log.exception("couldn't deliver held messages")

    def _on_toggle(self) -> None:
        self.toggle()

    def _on_voice_ready(self, voice: Voice) -> None:
        # Settings may have changed while this voice was starting: keep only the newest.
        if not self.cfg["voice"] or voice.wanted != self._wanted_voice():
            voice.close()
            return
        if self.voice:
            self.voice.close()
        self.voice = self.door.voice = voice
        self._update_voice_status()
        if self.hello_due and not self.activity:  # not once you've started on something
            self.speak(greeting(self.cfg), moment=True)
        self.hello_due = False
        if self.sample_due:
            self._hear_it()
        if self.cfg["voice_engine"] in ("natural", "groq") and not kokoro.available() and not self.voice_installing:
            what = "This is a Windows voice: my natural one" if self.cfg["voice_engine"] == "natural" else \
                "My backup voice, for when Orpheus can't speak,"
            if not buddy.notify(f"{what} isn't installed on this PC. It's free, and works offline. Shall I get it?",
                                "voice", button=("Install it", self._install_voice)):
                self._line(f"{what} isn't installed. To get it: /settings, Install it.", DIM)
        if self.cfg["voice_engine"] == "groq" and orpheus.too_old():
            buddy.notify(orpheus.WHY["old"], "voice", asked=True, quiet=True)

    def _on_voice_broken(self) -> None:
        self._update_voice_status()
        problem = "My natural voice doesn't work right now, so you hear the Windows one."
        if not buddy.notify(problem, "problem", urgent=True, quiet=True, button=("Fix it", self._fix_voice)):
            self._line(f"{problem} To see why, run: toby doctor", WARN)

    def _fix_voice(self) -> str:
        """You said yes: get the voice's files again, as a broken one is the usual cause."""
        try:
            kokoro.throw_away()
        except OSError:
            return "Its files are still in use. Restart me, then say yes again."
        threading.Thread(target=self._start_voice, daemon=True, name="toby-voice-init").start()
        return "Okay, I'm getting it again. Until then you hear the Windows voice."

    def _on_voice_kept(self) -> None:
        self._update_voice_status()

    def _on_voice_failed(self) -> None:
        self._set_status(self.voice_status, WARN, "Voice unavailable")

    def _on_voice_progress(self, percent: int) -> None:
        if self.cfg["voice"]:
            self._set_status(self.voice_status, OK, f"Getting my natural voice, {percent}%")

    def _voice_news(self) -> None:
        """Show which voice speaks now, and say once why one doesn't: broken, used up for today, or its terms."""
        if not self.voice or (news := (self.voice.now, self.voice.broken, self.voice.why)) == self.voice_news:
            return
        if news[1] and (not self.voice_news or not self.voice_news[1]):
            buddy.notify(f"The {news[1]} voice stopped working, so a Windows voice speaks. Run  toby logs  to see why.",
                         "voice", asked=True, quiet=True)
        if news[2] == "limit" and config.once_today("orpheus limit"):
            buddy.notify(f"The Orpheus voice has reached its free limit for today, so {news[0]} speaks now.", "voice",
                         asked=True, quiet=True)
        if news[2] == "terms" and config.once_today("orpheus terms"):
            buddy.notify("To hear the Orpheus voice, accept its terms once, in the Groq account and organisation your key "
                         f"belongs to: {orpheus.TERMS}", "voice", asked=True, quiet=True)
        self.voice_news = news
        self._update_voice_status()

    def _update_voice_status(self) -> None:
        if not self.cfg["voice"]:
            self._set_status(self.voice_status, FAINT, "Voice off")
        elif self.muted:
            self._set_status(self.voice_status, WARN, "Muted")
        elif self.voice:
            ours = self.voice.now in ("Kokoro", "Orpheus", "Phonon")
            stand_in = self.cfg["voice_engine"] != "windows" and not ours
            stuck = self.cfg["voice_engine"] == "natural" and not kokoro.available()
            self._set_status(self.voice_status, OK, "Voice on (natural voice not installed)" if stuck else
                             "Voice on (Windows voice for now)" if stand_in else
                             f"Voice on · {self.voice.now}" if ours else "Voice on")
        else:
            self._set_status(self.voice_status, FAINT, "Voice starting…")

    def _check_ai(self) -> str:
        from .brain import check_connection

        status, detail = check_connection(self.cfg)
        self._post("brain_status", status, detail)
        return detail

    def _check_brain(self) -> None:
        """Background: can the AI be reached with this key, and is there a microphone? Costs no tokens, opens no mic."""
        from . import doctor

        try:
            self.assistant.brain.warm_up()
            detail = self._check_ai()
            for name in config.damaged:
                buddy.notify(f"One of my files was damaged, so I began a new one. The old one is still in my folder, as {name}.",
                             "problem", asked=True, quiet=True)
            for problem, where in doctor.to_fix(self.cfg, detail):
                buddy.notify(problem, "problem", urgent=True, quiet=True, button=("Fix it", functools.partial(self._fix, where)))
        except Exception:
            log.exception("the check at the start failed")

    def _fix(self, where: str) -> str:
        if where == "setup":
            subprocess.Popen([str(Path(sys.executable).with_name("python.exe")), "-m", "toby", "setup"],
                             creationflags=subprocess.CREATE_NEW_CONSOLE)
            return "My setup is open in a new window. It asks for the key, and says where to get a free one."
        tools.launch("uri", where)
        return "That's the page in Windows' settings. Once it's right there, just talk to me again."

    def _on_brain_status(self, status: str, detail: str) -> None:
        if private.on():
            self._set_status(self.brain_status, WARN, "Private · only the AI on this PC" if "this PC" in detail else
                             "Private · simple commands only")
        elif status == "ok":
            self._set_status(self.brain_status, OK, "AI connected")
        elif "no API key" in detail:
            self._set_status(self.brain_status, WARN, "No AI key · simple commands only")
        elif "offline" in detail:
            self._set_status(self.brain_status, WARN, "Offline · simple commands only")
        elif status == "fail":
            self._set_status(self.brain_status, ERR, "AI key rejected · run toby setup")
        else:
            self._set_status(self.brain_status, WARN, detail)
        self._resize()

    def _on_hotkey(self, label: str, got_wanted: bool = True) -> None:
        self.hotkey_label = label
        self.hint.configure(text=label or "no hotkey")
        if not got_wanted:
            wanted = self.cfg.get("hotkey", "ctrl+space")
            self._feed_open()
            self._line(f"{wanted} is taken by another app, so I'm using {label or 'no hotkey'}. "
                       f"Change it in /settings.", DIM, icon="!", icon_color=WARN)
            self._schedule_collapse()
        if self.settings_open:
            self._show_settings()

    # ================================================================ talking =========

    def _mic_clicked(self) -> None:
        if self.recorder.recording:
            self._on_talk_stop()
        else:
            self._on_talk_start("click")

    def _on_talk_start(self, source: str) -> None:
        if not self.cfg.get("voice_input", True) or self.quitting or self.recorder.recording:
            return
        self._come_by()
        if self.pending_confirm:
            self._feed_open()
            self._line("Answer the question above first.", DIM, italic=True)
            return
        self.answer_due = False
        if self.voice:
            self.voice.stop()
        if source != "answer":  # his question stays on the screen
            self._feed_clear()
        self._feed_open()
        try:
            self.recorder.start(*[self.wake] if source == "wake" else [])
        except ears.EarsError as exc:
            self._line(str(exc), WARN, icon="!", icon_color=WARN)
            self._set_bug("error", 1.6)
            self._schedule_collapse()
            return
        self.talk_source = source
        hands_free = source in ("wake", "answer")
        by_itself = source == "click" and self.cfg["end_of_turn"]  # while you hold the key, letting go is the end
        if by_itself and not turn.ready():
            by_itself = False
            threading.Thread(target=turn.fetch, daemon=True, name="toby-turn-model").start()
        by_itself = by_itself or hands_free
        if by_itself:
            skip = len(self.recorder.so_far()) if source == "wake" else 0  # "Hey Jarvis" itself is not the sentence
            threading.Thread(target=self._wait_for_end, args=(self.recorder.started, skip, hands_free), daemon=True,
                             name="toby-turn").start()
        self.activity += 1
        self._set_bug("listening")
        self._status("Listening… release to send" if source == "hold" else "Listening… just answer" if source == "answer" else "Listening… I'll send it when you're done"
                     if by_itself else "Listening… click the mic to send", theme.ACCENT)
        self.input.set_placeholder("")
        self.input.set_hint(ICON_MIC, ERR)
        self._resize()

    def _on_wake(self) -> None:
        """You said "Hey Jarvis". Not while you share your screen: it may have been someone in the meeting."""
        if self.wake and not shield.silent(self.cfg):
            self._on_talk_start("wake")

    def _wait_for_end(self, started: float, skip: int = 0, may_give_up: bool = False) -> None:
        """Worker thread: listens along until you've finished your sentence. may_give_up: close the mic if you say nothing."""
        try:
            while self.recorder.recording and self.recorder.started == started:
                sound = self.recorder.so_far()[skip:]
                if turn.finished(sound):
                    self._post("talk_finished", started)
                    return
                if may_give_up and len(sound) > WAKE_WAIT * 2 * ears.RATE and turn.quiet(sound) is None:
                    self._post("talk_nothing", started)
                    return
                time.sleep(0.2)
        except Exception:
            log.exception("couldn't tell when you finished")  # clicking the mic still ends it

    def _on_talk_finished(self, started: float) -> None:
        if self.recorder.started == started:  # not a newer recording
            self._on_talk_stop()

    def _on_talk_nothing(self, started: float) -> None:
        if self.recorder.started == started:
            self._cancel_talk()

    def _cancel_talk(self) -> None:
        self.recorder.stop()
        self.input.set_hint(ICON_MIC)
        if self.talk_source == "answer":  # no answer is fine: his question stays on the screen
            self._listening_over()
            return
        self._welcome()
        self._set_bug("idle")

    def _listening_over(self) -> None:
        self._status(READY_SUBTITLE if not self.busy else "Working on it…")
        self._set_bug("working" if self.busy else "idle")
        self._schedule_collapse()

    def _question_asked(self) -> None:
        """Every moment while he asks something aloud: when he's done, the mic opens, so you can just answer."""
        if not self.answer_due or self.quitting:
            return
        if self.voice and self.voice.talking():
            self.root.after(150, self._question_asked)
        else:
            self.root.after(ECHO, self._listen_for_answer)

    def _listen_for_answer(self) -> None:
        if not self.answer_due:  # you did something else meanwhile
            return
        self.answer_due = False
        typing = self.entry.get() or self.hud_open() and self.hud.entry and self.hud.entry.get()
        if not (typing or self.pending_confirm or self.dictating or self.muted or shield.silent(self.cfg) or winapi.mic_in_use()):
            self._on_talk_start("answer")

    def _on_talk_stop(self) -> None:
        if not self.recorder.recording:
            return
        wav = self.recorder.stop()
        self.input.set_hint(ICON_MIC)
        self.input.set_placeholder(f"Try “{EXAMPLES[self.example_i % len(EXAMPLES)]}”")
        if ears.wav_seconds(wav) < ears.MIN_SECONDS:
            self._status(READY_SUBTITLE)
            self._set_bug("idle")
            self._line("Too short. Hold the key while you talk, then let go." if self.talk_source == "hold"
                       else "Too short. Click the mic, talk, then click it again.", DIM, icon="!", icon_color=WARN)
            self._schedule_collapse()
            return
        self.sound("heard")
        self.busy = True
        self.thinking_since = time.time()
        self._set_bug("thinking")
        self._status("Transcribing…")
        threading.Thread(target=self._transcribe, args=(wav,), daemon=True, name="toby-ears").start()

    def _transcribe(self, wav: bytes) -> None:
        """Worker thread: speech → text. Never touches widgets."""
        try:
            self._post("heard", ears.transcribe(self.cfg, wav))
        except ears.EarsError as exc:
            self._post("heard_error", str(exc))
        except Exception:
            log.exception("transcription failed")
            self._post("heard_error", "Something broke while listening. Run  toby logs  to see why.")

    def _on_heard(self, text: str) -> None:
        self.busy = bool(self.runner.active())
        self.thinking_since = None
        if private.on():  # you said it just before
            return
        if self.talk_source == "wake":
            text = wake.without_phrase(text)
        if not text and self.talk_source == "answer":  # a cough, or the radio
            self._listening_over()
            return
        if not text:
            self._status(READY_SUBTITLE)
            self._set_bug("idle")
            self._line("I didn't catch that. Try again?", DIM, icon="!", icon_color=WARN)
            self._schedule_collapse()
            return
        self.history.append(text)
        self.history_pos = len(self.history)
        self._submit(text, spoken=True)

    def _on_heard_error(self, message: str) -> None:
        self.busy = bool(self.runner.active())
        self.thinking_since = None
        self._status(READY_SUBTITLE)
        self._line(message, WARN, icon="!", icon_color=WARN)
        self._set_bug("error", 1.6)
        self.speak(message, sorry=True, called=True)
        self._schedule_collapse()

    def _on_dictation(self, state: str, text: str) -> None:
        """How a dictation into another app is going. Never takes the keyboard."""
        self.dictating = state == "listening"
        if state == "pressed":
            self.hush()
            return
        if state == "listening":
            self.dictation_opened = not self.visible and not self.hud_open()
            if self.dictation_opened:
                self.show(focus=False)
            self._status("Dictating… let go to type it", theme.ACCENT)
        elif state == "writing":
            self._status("Writing it down…")
        else:
            self._status(READY_SUBTITLE if not self.busy else "Working on it…")
            if state == "problem":
                if not self.visible and not self.hud_open():
                    self.show(focus=False)
                self._feed_open()
                self._line(text, WARN, icon="!", icon_color=WARN)
            elif self.dictation_opened:
                self.hide()
        self.activity += 1
        self._schedule_collapse()

    # ================================================================ voice ===========

    def speak(self, text: str, sorry: bool = False, moment: bool = False, called: bool = False) -> bool:
        """`sorry`: something went wrong, so say it gently. `moment`: worth the online voice, and nothing private in it.
        `called`: you wait for it with your ears, see moments.silent(). Returns whether he says it."""
        if self.recorder.recording or self.dictating:  # never talk over you; the text is on screen
            return False
        if self.quiet_reply or self.phone_ask:  # you're at your phone: read it there, not aloud in your room
            return False
        if self.voice and not self.muted and not shield.silent(self.cfg) and not moments.silent(self.cfg, called):
            quiet = late(self.cfg)
            self.voice.say(gentle(text) if sorry else text, slower=sorry + 2 * quiet, volume=60 if quiet else 100,
                           moment=moment)
            waiting, self.answer_due = self.answer_due, self.cfg["listen_after"] and text.rstrip(" \"'”’").endswith("?")
            if self.answer_due and not waiting:
                self._question_asked()
            return True
        return False

    def sound(self, name: str) -> None:
        """A small sound (sounds.py), if he may make one now."""
        if not (self.muted or self.recorder.recording or self.dictating or self.quiet_reply or self.phone_ask):
            sounds.play(name, self.cfg)

    def hush(self) -> bool:
        """Stop talking at once (any thread). True if Toby was talking."""
        voice, self.answer_due = self.voice, False
        talking = bool(voice and voice.talking())
        if talking:
            voice.stop()
        return talking

    def _wanted_voice(self) -> tuple:
        return tuple(self.cfg[k] for k in ("voice_engine", "natural_voice", "groq_voice", "phonon_voice", "voice_name", "voice_rate"))

    def _start_voice(self) -> None:
        if not self.cfg["voice"]:
            return
        wanted = engine, natural, expressive, extra, name, rate = self._wanted_voice()  # read before the slow start-up

        def start(*args, **options) -> bool:
            v = Voice(True, *args, **options)
            v.wanted = wanted
            if v.ok:
                self._post("voice_ready", v)
            else:
                log.warning("voice unavailable: %s", v.error)
            return v.ok

        use_natural = engine != "windows" and kokoro.available()  # Orpheus needs it too, as its backup

        def best() -> bool:
            expressive_one = functools.partial(orpheus.Orpheus, cfg=dict(self.cfg))
            if engine == "groq" and start(expressive, rate, engine=expressive_one):
                return True
            if engine == "phonon" and phonon.ready() and start(extra, rate, engine=phonon.Phonon):
                return True
            if not use_natural or not kokoro.downloaded():
                return False
            if not start(natural, rate, engine=kokoro.Natural):
                self._post("voice_broken")
                return False
            return True

        if not best() and not start(name, rate):  # the Windows voice, also while the natural one is on its way
            self._post("voice_failed")
        if use_natural and not kokoro.complete():
            try:
                kokoro.download(lambda percent: self._post("voice_progress", percent))
            except OSError as exc:
                log.warning("couldn't get the natural voice: %s", exc)
                self._post("voice_kept")
            else:
                best()

    # ================================================================ hotkey ==========

    def _hotkey_pressed(self) -> None:
        """(Hotkey thread.) Tap = show/hide. Hold = talk until released.
        RegisterHotKey only reports the key going down, so we watch the key ourselves
        (GetAsyncKeyState) to tell a tap from a hold and to notice the release.
        Either way Toby stops talking the moment the key goes down; then a tap does nothing more.
        While Toby is typing or clicking, the key only stops that."""
        hushed = self.hush()
        if driving.stop(by_key=True):
            return
        winapi.note_front()  # before Toby comes to the front: "make this polite" means the app you're in
        if not self.cfg.get("voice_input", True):
            if not hushed:
                self._post("toggle")
            return
        vk = self.hotkey_vk
        held = ears.wait_for_release(lambda: bool(user32.GetAsyncKeyState(vk) & 0x8000),
                                     on_hold=lambda: self._post("talk_start", "hold"))
        if held or not hushed:
            self._post("talk_stop" if held else "toggle")

    def _explain_pressed(self) -> None:
        """(Hotkey thread.) "What's this?" about the window you're in. While Toby is typing or clicking, it only stops that."""
        self.hush()
        if not driving.stop(by_key=True):
            winapi.note_front()
            self._post("explain")

    def _on_explain(self) -> None:
        if self.recorder.recording or not winapi.window(winapi.last_window):  # you're talking to him, or no app is open
            return
        self.show()  # the box is ready for your next question; the small bar, so you still see what it's about
        self._submit(WHATS_THIS)

    def _toggle_explain(self) -> None:
        self.cfg["explain_key"] = not self.cfg.get("explain_key", True)
        self._save_settings()
        self._ask_for_hotkeys()

    def _ask_for_hotkeys(self) -> None:
        tid = getattr(self, "hotkey_thread_id", None)
        if tid:
            user32.PostThreadMessageW(tid, WM_REREGISTER, 0, 0)

    def _register_hotkey(self) -> None:
        """(Hotkey thread only.) Register the chosen hotkey; if another app already owns
        it, fall back to the first free choice and say so."""
        user32.UnregisterHotKey(None, 2)
        mods, vk = EXPLAIN
        self.explain_taken = bool(self.cfg.get("explain_key", True)) and not user32.RegisterHotKey(None, 2, mods | MOD_NOREPEAT, vk)
        if self.explain_taken:
            log.warning("another app uses %s", EXPLAIN_KEY)
        user32.UnregisterHotKey(None, 1)
        wanted = self.cfg.get("hotkey", "ctrl+space")
        order = [wanted] + [k for k in HOTKEYS if k != wanted]
        for label in order:
            mods, vk = HOTKEYS.get(label, HOTKEYS["ctrl+space"])
            if user32.RegisterHotKey(None, 1, mods | MOD_NOREPEAT, vk):
                self.hotkey_vk = vk
                self._post("hotkey", label, label == wanted)
                return
        log.warning("no global hotkey available")
        self._post("hotkey", "", False)

    def _hotkey_thread(self) -> None:
        """Listen for a system-wide hotkey. RegisterHotKey delivers WM_HOTKEY to the
        thread that registered it, so this thread registers and then waits for messages.
        Changing the hotkey in /settings posts WM_REREGISTER to this same thread."""
        self.hotkey_thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        self._register_hotkey()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                self._explain_pressed() if msg.wParam == 2 else self._hotkey_pressed()
            elif msg.message == WM_REREGISTER:
                self._register_hotkey()

    # ================================================================ life cycle ======

    def open_hud(self) -> None:
        """The full-screen dashboard. The bar hides while it's open."""
        from . import hud

        if self.hud_open():
            self.hud.win.lift()
            if not self.hud.mini:
                self.hud.focus()
            return
        if self.visible:
            self.hide()
        self.hud = hud.Hud(self.root, self.cfg, ov=self)
        if getattr(self, "hud_mini", False):  # come back the way it was left: the corner box
            self.hud.toggle_mini()

    def _watch_files(self) -> None:
        """`toby stop` and a repeated `toby start` talk to us through small files."""
        if self.quitting:
            return
        winapi.note_front()  # also when you click into Toby instead of using the hotkey
        if config.HUD_FILE.exists():
            config.HUD_FILE.unlink(missing_ok=True)
            self.open_hud()
        if config.STOP_FILE.exists():
            config.STOP_FILE.unlink(missing_ok=True)
            self.quit("stopped from the terminal")
            return
        if config.SHOW_FILE.exists():
            config.SHOW_FILE.unlink(missing_ok=True)
            self.show()
            self._set_bug("happy", 1.2)
        self.root.after(350, self._watch_files)

    def _wake(self) -> None:
        """First appearance: the beetle wakes up and says hello."""
        if self.cfg.get("main_screen", "hud") == "hud":
            self.open_hud()
        else:
            self.show()
        self.root.after(250, self._style_window)
        self.title.configure(text=greeting(self.cfg).split(".")[0])

        def hello_now():
            self._set_bug("happy", 1.4)
            self._status(READY_SUBTITLE)
            self.hello_due = self.voice is None
            self.speak(greeting(self.cfg), moment=True)

        self.root.after(700, lambda: self._set_bug("idle"))
        self.root.after(1100, hello_now)

    def quit(self, reason: str) -> None:
        if self.quitting:
            return
        self.quitting = True
        log.info("going to sleep: %s", reason)
        if self.hud_open():
            self.hud.close()
        if self.pending_confirm:
            self._answer_confirm(False)
        if self.wake:
            self.wake.close()
        threading.Thread(target=self.door.close, daemon=True, name="toby-phone-off").start()
        if not self.visible:
            self.show()
        self._feed_clear()
        self.chips.pack_forget()
        self._status("Going to sleep…")
        try:
            rewind.flush()
        except OSError:
            log.exception("couldn't save rewind")
        journal.closing()
        waiting = buddy.goodbye()
        for text in waiting:
            self._line(text, FG, icon="◆", icon_color=theme.ACCENT)
        self._set_bug("sleeping")
        self.entry.configure(state="disabled")
        self.input.show_placeholder(False)
        self._resize()
        if self.voice:
            self.voice.stop()
            self.speak("Going to sleep. See you soon.")
        self.root.after(6000 if waiting else 2200, self._asleep)

    def _asleep(self) -> None:
        try:
            reminders.settle()  # those you just saw aren't said again next time
        except OSError:
            log.exception("couldn't save the reminders")
        self._fade(0.0, self.root.destroy)

    def run(self) -> None:
        self.assistant = Assistant(self.cfg, self)
        inbox = self.inbox  # only the inbox: worker threads must never hold a window
        buddy.start(lambda message: inbox.put(("buddy", message)), self.cfg)
        self._tell_listening()
        automations.start(lambda rule: inbox.put(("automation", rule)))
        clips.start(self.cfg)
        ahead.start(self.cfg, lambda text: inbox.put(("handoff", text)))
        threading.Thread(target=self._start_voice, daemon=True, name="toby-voice-init").start()
        threading.Thread(target=tools.app_index, daemon=True, name="toby-apps").start()
        threading.Thread(target=lambda: (semantic.warm_up(), knowledge.refresh_in_background()), daemon=True,
                         name="toby-semantic").start()
        threading.Thread(target=lambda: inbox.put(("back", survive.come_back())), daemon=True, name="toby-back").start()
        self._apply_dictation()
        self._apply_phone()
        threading.Thread(target=self._hotkey_thread, daemon=True, name="toby-hotkey").start()
        threading.Thread(target=self._check_brain, daemon=True, name="toby-brain-check").start()
        self._update_voice_status()
        self._apply_wake()
        self.root.after(3500, self._rotate_example)
        # Python's cycle collector runs on whichever thread is allocating; if that's a
        # worker and it frees an old HUD's Tk objects, Tk aborts the process. So collect
        # only here, on the main thread.
        gc.disable()
        self._collect()
        config.READY_FILE.write_text("ready")  # tells `toby start` the bar is up
        self.root.after(30, self._drain)
        self.root.after(40, self._tick)
        self.root.after(1000, self._pump_buddy)
        self.root.after(350, self._watch_files)
        self.root.after(50, self._wake)
        self.root.after(5000, self._tell_messages_ask)
        self.root.mainloop()


def run() -> int:
    """The bar process. Started by the supervisor (supervisor.py), which owns toby.pid
    and restarts this if it crashes. Exit code 0 means "went to sleep on purpose"."""
    config.ensure_home()
    logging.basicConfig(filename=config.LOG_FILE, encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(threadName)s %(message)s")
    for handler in logging.getLogger().handlers:
        handler.addFilter(private.Quiet())
    logging.getLogger("comtypes").setLevel(logging.WARNING)
    sys.excepthook = lambda *exc: log.critical("crash", exc_info=exc)
    threading.excepthook = lambda a: log.error("thread %s crashed", a.thread, exc_info=(a.exc_type, a.exc_value,
                                                                                         a.exc_traceback))
    log.info("bar starting")
    overlay = Overlay(config.load())
    try:
        overlay.run()
    finally:
        if overlay.voice:
            overlay.voice.wait(3)
        log.info("bar stopped")
    return 0
