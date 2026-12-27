"""Keeps the bar alive: if it crashes, start it again.

    toby start ──► supervisor (pythonw -m toby overlay)   owns toby.pid
                     └─► bar (pythonw -m toby bar)        the window you see

Exit codes tell the supervisor what happened:
  0      the bar went to sleep on purpose (`toby stop`, "go to sleep") → stop too
  other  it crashed or was killed → log it and start a fresh bar

If the bar crashes 3 times within 2 minutes, something is properly broken (bad
install, broken display...), so the supervisor gives up instead of looping forever.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import time
from pathlib import Path

from . import config

log = logging.getLogger("toby.supervisor")

MAX_CRASHES = 3
CRASH_WINDOW = 120  # seconds
LOG_LIMIT = 1_000_000  # bytes; older log moves to toby.log.1


def _rotate_log() -> None:
    try:
        if config.LOG_FILE.exists() and config.LOG_FILE.stat().st_size > LOG_LIMIT:
            config.LOG_FILE.replace(config.LOG_FILE.with_suffix(".log.1"))
    except OSError:
        pass


def _bar_command() -> list[str]:
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return [str(pyw if pyw.exists() else exe), "-m", "toby", "bar"]


def run() -> int:
    config.ensure_home()
    _rotate_log()
    logging.basicConfig(filename=config.LOG_FILE, encoding="utf-8", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    if config.running_pid():
        log.info("already running; not starting a second Toby")
        return 1
    config.write_pid()
    for f in (config.STOP_FILE, config.SHOW_FILE, config.READY_FILE):
        f.unlink(missing_ok=True)

    crashes: list[float] = []
    try:
        while True:
            config.READY_FILE.unlink(missing_ok=True)
            started = time.time()
            code = subprocess.call(_bar_command(), cwd=str(Path.home()), creationflags=subprocess.CREATE_NO_WINDOW)
            if code == 0 or config.STOP_FILE.exists():
                log.info("bar went to sleep")
                return 0
            now = time.time()
            crashes = [t for t in crashes if now - t < CRASH_WINDOW] + [now]
            log.error("bar crashed (exit code %s) after %.0fs", code, now - started)
            if len(crashes) >= MAX_CRASHES:
                log.error("bar crashed %d times in %ds; giving up. Run `toby logs` to see why.",
                          len(crashes), CRASH_WINDOW)
                return 1
            log.info("restarting the bar")
            time.sleep(1)
    finally:
        config.STOP_FILE.unlink(missing_ok=True)
        config.READY_FILE.unlink(missing_ok=True)
        config.clear_pid()
