"""What Toby shows in the terminal: only for `toby start`, `stop`, `status`, `setup`.

The main piece is `Scene`: the pixel beetle on the left and a few lines of text on
the right, redrawn ~15 times a second by rich's `Live` while the real work (checks,
launching the on-screen bar, waiting for it to stop) happens on the main thread.
"""

from __future__ import annotations

import sys
import time

from rich.console import Console
from rich.live import Live
from rich.padding import Padding
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from . import __version__, bug, theme, winapi
from .theme import AMBER as WARN
from .theme import MINT as OK
from .theme import RED as ERR

# Older consoles and pipes default to cp1252, which can't print ▀ ✓ ● etc.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

console = Console(highlight=False)

DIM = "grey50"

_ICONS = {"ok": ("✓", OK), "warn": ("!", WARN), "fail": ("✗", ERR), "off": ("–", DIM)}
_SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


class Scene:
    """The beetle plus a title, check rows and a footer, all animated."""

    def __init__(self, state: str = "idle", subtitle: str = "your windows assistant"):
        self.state = state
        # Static prints show the moment 1.5s in, so a sleeping beetle already has its z's.
        self.since = time.time() - 1.5
        self.subtitle = subtitle
        self.rows: list[dict] = []
        self.footer: list[Text] = []

    def set(self, state: str) -> None:
        if state != self.state:
            self.state, self.since = state, time.time()

    def line(self, text: Text | str, style: str = "white") -> None:
        self.footer.append(text if isinstance(text, Text) else Text(text, style=style))

    def check(self, label: str, fn, min_time: float = 0.3) -> tuple[str, str]:
        """Show a spinner row while fn() runs, then ✓ / ! / ✗ with its detail."""
        row = {"label": label, "status": None, "detail": ""}
        self.rows.append(row)
        start = time.time()
        try:
            status, detail = fn()
        except Exception as exc:
            status, detail = "fail", str(exc)
        if (rest := min_time - (time.time() - start)) > 0:
            time.sleep(rest)
        row["status"], row["detail"] = status, detail
        return status, detail

    def __rich__(self):
        now = time.time()
        still = winapi.less_motion()
        art = bug.to_rich(bug.still(self.state) if still else bug.frame(self.state, now - self.since))
        side = Text()
        side.append("Toby", style=f"bold {theme.ACCENT}")
        side.append(f"  v{__version__}\n", style=DIM)
        side.append(self.subtitle + "\n", style="grey70")
        if self.rows:
            side.append("\n")
        for row in self.rows:
            if row["status"] is None:
                side.append("… " if still else f"{_SPIN[int(now * 12) % len(_SPIN)]} ", style=f"bold {theme.ACCENT}")
                side.append(f"{row['label']}…\n", style="grey70")
            else:
                icon, style = _ICONS[row["status"]]
                side.append(f"{icon} ", style=f"bold {style}")
                side.append(f"{row['label']:<14}", style="white")
                side.append(f"{row['detail']}\n", style=DIM)
        if self.footer:
            side.append("\n")
            for i, t in enumerate(self.footer):
                side.append_text(t)
                if i < len(self.footer) - 1:
                    side.append("\n")
        grid = Table.grid(padding=(0, 3))
        grid.add_column(no_wrap=True)
        grid.add_column()
        side.rstrip()
        grid.add_row(art, side)
        return Padding(grid, (1, 0, 1, 2))

    def live(self) -> Live:
        return Live(self, console=console, refresh_per_second=15)


def check(label: str, fn) -> tuple[str, str]:
    """A single spinner → ✓ line, for `toby setup`."""
    words = Text(label, style="grey70")
    with Live(Padding(words if winapi.less_motion() else Spinner("dots", text=words, style=theme.ACCENT), (0, 0, 0, 2)),
              console=console, refresh_per_second=20, transient=True):
        try:
            status, detail = fn()
        except Exception as exc:
            status, detail = "fail", str(exc)
    icon, style = _ICONS[status]
    console.print(Text.assemble("  ", (icon + " ", f"bold {style}"), (f"{label:<17} ", "white"), (detail, DIM)))
    return status, detail


def info(msg: str) -> None:
    console.print(Text("  " + msg, style=DIM))


def warn(msg: str) -> None:
    console.print(Text.assemble(("  ! ", f"bold {WARN}"), (msg, "white")))
