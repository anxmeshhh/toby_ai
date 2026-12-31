"""The road from your phone to the door (door.py): ngrok, started and stopped by Toby. It only carries what it can't read.

It's fetched from ngrok's own site when you say so, and kept only if Windows says ngrok signed it. It gets a settings file
of its own, so an ngrok that is on this PC already, with its settings and key, is never looked at. Your ngrok key is in
Windows Credential Manager; the program gets it in its environment, never in its command line or in a file."""

from __future__ import annotations

import io
import json
import logging
import os
import re
import subprocess
import threading
import zipfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

import psutil

from . import config, private, tools
from .connectors import vault

log = logging.getLogger("toby.phone")
SITE = "https://bin.ngrok.com/c/bNyj1mQVY4c/ngrok-v3-stable-windows-amd64.zip"
SIZE = "about 12 MB"
FOLDER = config.HOME / "ngrok"
EXE = FOLDER / "ngrok.exe"
SETTINGS = FOLDER / "toby.yml"
RUNNING = FOLDER / "ngrok.pid"  # after a crash of Toby it would run on
KEY = "ngrok"  # its name in the Credential Manager
OURS = """version: 3
agent:
  web_addr: false
  inspect_db_size: -1
  update_check: false
  log: stdout
  log_format: json
"""
BAD_KEY = {"ERR_NGROK_105", "ERR_NGROK_106", "ERR_NGROK_107", "ERR_NGROK_4018"}
AGAIN = (5, 15, 60, 300)  # seconds before it's started again


def ready() -> bool:
    return EXE.exists()


def signed(program: Path) -> bool:
    """Whether Windows says this program is as ngrok made it."""
    ask = "$s = Get-AuthenticodeSignature -LiteralPath $env:TOBY_FILE; $s.Status; $s.SignerCertificate.Subject"
    try:
        said = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ask], env={**os.environ, "TOBY_FILE": str(program)},
                              capture_output=True, timeout=60, creationflags=tools.NO_WINDOW).stdout.decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return False
    status, _, who = said.strip().partition("\n")
    return status.strip() == "Valid" and bool(re.search(r'(?:^|, )O="?ngrok,? Inc\.?"?(?:,|$)', who.strip(), re.I))


def get() -> None:
    """Fetch it. Only after your yes."""
    try:
        with private.out("ngrok's download"), urlopen(SITE, timeout=60) as r:
            host = urlsplit(r.url)
            if host.scheme != "https" or not (host.hostname or "").endswith(".ngrok.com"):
                raise tools.ToolError("the download didn't come from ngrok's own site, so I didn't take it")
            packed = r.read(100 * 1024 * 1024)
        program = zipfile.ZipFile(io.BytesIO(packed)).read("ngrok.exe")
    except (OSError, KeyError, zipfile.BadZipFile):
        raise tools.ToolError("I couldn't download ngrok") from None
    new = FOLDER / "new" / "ngrok.exe"
    config.write_file(new, program)
    try:
        if not signed(new):
            raise tools.ToolError("Windows can't confirm that this program is from ngrok, so I threw it away")
        os.replace(new, EXE)
    finally:
        new.unlink(missing_ok=True)


def save_key(key: str) -> None:
    key = key.strip()
    if not re.fullmatch(r"[\w-]{20,200}", key, re.A):
        raise tools.ToolError("that doesn't look like an ngrok key")
    vault.put(KEY, key)


class Road:
    """changed(): the address or the problem is another one now. Called on a thread of its own."""

    def __init__(self, changed=lambda: None):
        self.changed = changed
        self.address = ""  # wss://…, while phones can come
        self.problem = ""  # why they can't, in words for you
        self.lock = threading.Lock()
        self.stop: threading.Event | None = None

    def start(self, port: int) -> None:
        self.close()
        with self.lock:
            self.stop = threading.Event()
            threading.Thread(target=self._keep, args=(port, self.stop), daemon=True, name="toby-ngrok").start()

    def close(self) -> None:
        with self.lock:
            if self.stop:
                self.stop.set()
            self.stop = None
            kill_ours()
        self._now()

    def _now(self, address: str = "", problem: str = "") -> None:
        if (address, problem) != (self.address, self.problem):
            self.address, self.problem = address, problem
            self.changed()

    def _keep(self, port: int, stop: threading.Event) -> None:
        tries = 0
        while not stop.is_set():
            key = vault.get(KEY)
            if not ready() or not key:
                return self._now()
            if not signed(EXE):
                return self._now(problem="ngrok on this PC isn't as ngrok made it any more. Get it again")
            why = self._run(port, key, stop)
            if stop.is_set():
                return
            if why in BAD_KEY:
                return self._now(problem="ngrok doesn't accept the key. Copy it again from ngrok's site")
            log.info("ngrok ended (%s)", why or "no reason")
            tries = 0 if self.address else tries
            self._now(problem="ngrok has no connection. I keep trying" + (f" ({why})" if why else ""))
            stop.wait(AGAIN[min(tries, len(AGAIN) - 1)])
            tries += 1

    def _run(self, port: int, key: str, stop: threading.Event) -> str:
        """Until it ends. Returns ngrok's number for what went wrong. Its lines are never logged: one may quote the key."""
        clean = {k: v for k, v in os.environ.items() if not k.upper().startswith("NGROK")}
        why = ""
        with self.lock:
            if stop.is_set():
                return ""
            kill_ours()
            try:
                config.write_file(SETTINGS, OURS)
                program = subprocess.Popen([str(EXE), "http", f"127.0.0.1:{port}", "--config", str(SETTINGS)], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env={**clean, "NGROK_AUTHTOKEN": key},
                                           creationflags=tools.NO_WINDOW)
                config.write_file(RUNNING, str(program.pid))
            except OSError as exc:
                return type(exc).__name__
        for raw in program.stdout:
            line = raw.decode("utf-8", "replace")
            number = re.search(r"ERR_NGROK_\d+", line)
            why = number[0] if number else why
            try:
                said = json.loads(line)
            except ValueError:
                continue
            url = str(said.get("url", "")) if isinstance(said, dict) and said.get("msg") == "started tunnel" else ""
            if re.fullmatch(r"https://[\w.-]+", url, re.A) and not stop.is_set():
                self._now(address=f"wss://{url.removeprefix('https://')}")
        program.wait()
        return why


def kill_ours() -> None:
    """The one Toby started, also in an earlier run. Never another ngrok."""
    try:
        program = psutil.Process(int(RUNNING.read_text("utf-8")))
        if Path(program.exe()) == EXE:
            program.kill()
            program.wait(5)
    except (OSError, ValueError, psutil.Error):
        pass
    RUNNING.unlink(missing_ok=True)
