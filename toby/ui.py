"""Everything Toby draws in the terminal: the boot logo, checks, thinking animation,
action lines, typed replies and the power-down bar. Built on the `rich` library.

Animations use rich's `Live`: it redraws a renderable many times a second on its own
thread, so a spinner keeps moving while the main thread is busy (calling the AI,
opening an app...). `transient=True` erases the animation when it ends, leaving only
the final line.
"""

from __future__ import annotations

import sys
import threading
import time
from contextlib import contextmanager

from rich import box
from rich.console import Console
from rich.live import Live
from rich.padding import Padding
from rich.panel import Panel
from rich.prompt import Confirm
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from . import __version__

# Older consoles and pipes default to cp1252, which can't print ● ✓ ━ etc.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

console = Console(highlight=False)
_lock = threading.RLock()  # timers and `toby stop` print from other threads

ACCENT = "#5fd7ff"  # arctic cyan
ACCENT2 = "#5f87ff"
OK = "#5fd787"
WARN = "#ffaf5f"
ERR = "#ff5f5f"
DIM = "grey50"

_LETTERS = {
    "T": ["████████╗", "╚══██╔══╝", "   ██║   ", "   ██║   ", "   ██║   ", "   ╚═╝   "],
    "O": [" ██████╗ ", "██╔═══██╗", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
    "B": ["██████╗ ", "██╔══██╗", "██████╔╝", "██╔══██╗", "██████╔╝", "╚═════╝ "],
    "Y": ["██╗   ██╗", "╚██╗ ██╔╝", " ╚████╔╝ ", "  ╚██╔╝  ", "   ██║   ", "   ╚═╝   "],
}


def _blend(a: str, b: str, t: float) -> str:
    ca = [int(a[i : i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(ca, cb))


# ---- boot ----------------------------------------------------------------------

def clear() -> None:
    console.clear()


def boot_logo(animate: bool = True) -> None:
    rows = ["".join(_LETTERS[c][i] for c in "TOBY") for i in range(6)]
    console.print()
    for i, row in enumerate(rows):
        console.print(Text("   " + row, style=f"bold {_blend(ACCENT, ACCENT2, i / 5)}"))
        if animate:
            time.sleep(0.07)
    console.print(Text(f"   personal assistant for windows · v{__version__}", style=DIM))
    console.print()


_ICONS = {"ok": ("✓", OK), "warn": ("!", WARN), "fail": ("✗", ERR), "off": ("–", DIM)}


def check(label: str, fn, animate: bool = True) -> tuple[str, str]:
    """Run one boot check with a spinner, then print ✓ / ! / ✗ and its detail.
    `fn` returns (status, detail) where status is ok | warn | fail | off."""
    spinner = Spinner("dots", text=Text(label, style="grey70"), style=ACCENT)
    start = time.time()
    with Live(Padding(spinner, (0, 0, 0, 3)), console=console, refresh_per_second=20, transient=True):
        try:
            status, detail = fn()
        except Exception as exc:
            status, detail = "fail", str(exc)
        if animate and (rest := 0.35 - (time.time() - start)) > 0:
            time.sleep(rest)
    icon, style = _ICONS[status]
    console.print(Text.assemble("   ", (icon + " ", f"bold {style}"), (f"{label:<20}", "white"), (detail, DIM)))
    return status, detail


def online(greeting: str, model: str, voice: str) -> None:
    body = Text.assemble(
        (greeting + "\n\n", "bold white"),
        ("brain ", DIM), (model, ACCENT),
        ("    voice ", DIM), (voice, OK if voice not in ("off", "unavailable") else DIM),
        ("\n/help for commands · type ", DIM), ("exit", "white"), (" or run ", DIM),
        ("toby stop", "white"), (" to shut down", DIM),
    )
    console.print()
    console.print(Panel(body, title=f"[bold {OK}]● online[/]", title_align="left",
                        border_style=ACCENT, box=box.ROUNDED, padding=(1, 2)))


# ---- conversation --------------------------------------------------------------

def prompt() -> str:
    console.print()
    return console.input(Text("you › ", style="bold white"))


class _Thinking:
    """A Knight-Rider style scanner, a rotating phrase and a timer."""

    PHRASES = ("thinking", "working it out", "connecting the dots", "almost there")
    FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

    def __init__(self, label: str | None = None):
        self.start = time.time()
        self.label = label

    def __rich__(self) -> Text:
        t = time.time() - self.start
        width = 14
        pos = int(t * 16) % (width * 2 - 2)
        pos = pos if pos < width else width * 2 - 2 - pos
        text = Text("  " + self.FRAMES[int(t * 12) % len(self.FRAMES)] + " ", style=f"bold {ACCENT}")
        for i in range(width):
            d = abs(i - pos)
            text.append("━", style=(ACCENT, "#3a8fb7", "#24506a")[d] if d < 3 else "grey23")
        phrase = self.label or self.PHRASES[int(t / 2.5) % len(self.PHRASES)]
        text.append(f"  {phrase}{'.' * (int(t * 3) % 4):<3}", style="italic grey70")
        text.append(f" {t:4.1f}s", style="grey42")
        return text


@contextmanager
def thinking(label: str | None = None):
    with _lock, Live(_Thinking(label), console=console, refresh_per_second=24, transient=True):
        yield


def countdown(seconds: float, label: str) -> None:
    end = time.time() + seconds
    with Live(console=console, refresh_per_second=10, transient=True) as live:
        while (left := end - time.time()) > 0:
            live.update(Text(f"  ◷ {label} in {left:4.1f}s", style=WARN))
            time.sleep(0.1)


class ActionResult:
    def __init__(self) -> None:
        self.error: str | None = None
        self.note: str = ""

    def fail(self, reason: str) -> None:
        self.error = reason


@contextmanager
def action(desc: str):
    """Spinner line while Toby does something on the PC, then ✓ or ✗."""
    result = ActionResult()
    spinner = Spinner("dots", text=Text(desc + "…", style="grey70"), style=ACCENT)
    try:
        with Live(Padding(spinner, (0, 0, 0, 2)), console=console, refresh_per_second=20, transient=True):
            yield result
    except BaseException as exc:
        result.error = result.error or str(exc) or exc.__class__.__name__
        raise
    finally:
        if result.error:
            console.print(Text.assemble("  ", ("✗ ", f"bold {ERR}"), (desc, "white"), (f"  {result.error}", DIM)))
        else:
            console.print(Text.assemble("  ", ("✓ ", f"bold {OK}"), (desc, "white"),
                                        (f"  {result.note}" if result.note else "", DIM)))


def confirm(question: str) -> bool:
    return Confirm.ask(Text.assemble(("  ? ", f"bold {WARN}"), (question, "white")),
                       console=console, default=False)


def reply(text: str, animate: bool = True) -> None:
    """Type Toby's answer out with a cursor, then leave the final line."""
    text = text.replace("**", "").strip()
    label = ("toby › ", f"bold {ACCENT}")
    if animate and text:
        step = max(1, len(text) // 90)  # long replies type faster; ~1.5s max
        with Live(console=console, refresh_per_second=60, transient=True) as live:
            for i in range(0, len(text), step):
                live.update(Text.assemble(label, (text[:i], "white"), ("▌", ACCENT)))
                time.sleep(0.016)
    console.print(Text.assemble(label, (text, "white")))


def info(msg: str) -> None:
    console.print(Text("  " + msg, style=DIM))


def warn(msg: str) -> None:
    console.print(Text.assemble(("  ! ", f"bold {WARN}"), (msg, "white")))


def error(msg: str) -> None:
    console.print(Text.assemble(("  ✗ ", f"bold {ERR}"), (msg, "white")))


def notify(msg: str) -> None:
    """Print from a background thread (timer, stop signal) without breaking the layout."""
    with _lock:
        console.print()
        console.print(Text.assemble(("  ◆ ", f"bold {WARN}"), (msg, "bold white")))


def help_table() -> None:
    t = Table(box=box.SIMPLE, show_header=False, padding=(0, 2))
    t.add_column(style=ACCENT)
    t.add_column(style="white")
    for cmd, what in [
        ("/help", "show this"),
        ("/mute  /unmute", "turn Toby's voice off or on"),
        ("/clear", "forget this conversation"),
        ("/usage", "AI tokens used today"),
        ("/status", "battery, CPU, memory"),
        ("exit", "shut Toby down (or run `toby stop` anywhere)"),
    ]:
        t.add_row(cmd, what)
    console.print(Padding(t, (0, 0, 0, 2)))
    info("Or just ask: open chrome · play lofi on youtube · how's my battery · set a 10 minute timer")


# ---- shutdown ------------------------------------------------------------------

def power_down(reason: str = "") -> None:
    with _lock:
        console.print()
        with Live(console=console, refresh_per_second=50, transient=True) as live:
            for i in range(30, -1, -1):
                live.update(Text.assemble(("   powering down  ", DIM), ("█" * i, ACCENT), ("░" * (30 - i), "grey23")))
                time.sleep(0.022)
        tail = f"  ({reason})" if reason else ""
        console.print(Text.assemble("   ", ("●", ERR), (" toby offline", "grey70"), (tail, DIM)))
        console.print()
