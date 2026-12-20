"""Toby's life cycle, from `toby start` to shutdown.

  BOOT      single-instance check → logo → system checks → greeting
  LISTEN    wait for you to type
  UNDERSTAND  slash command? simple local command? otherwise ask the AI brain
  ACT       run tools (asking first for risky ones), show ✓ / ✗ for each
  RESPOND   type the answer out and speak it
  ...back to LISTEN, until `exit`, Ctrl+C, or `toby stop` from another terminal.

`toby stop` works through a file: it creates ~/.toby/stop.signal, and a watcher
thread here notices it, says goodbye and ends the process.
"""

from __future__ import annotations

import atexit
import datetime as dt
import os
import re
import sys
import threading
import time

from . import config, tools, ui
from .brain import Brain, BrainError, check_connection
from .voice import Voice

EXIT_WORDS = {"exit", "quit", "bye", "goodbye", "shutdown toby", "stop toby", "go to sleep", "/exit", "/quit"}


def greeting(cfg: dict) -> str:
    hour = dt.datetime.now().hour
    part = "morning" if 5 <= hour < 12 else "afternoon" if hour < 17 else "evening" if hour < 22 else "night"
    name = config.user_name(cfg)
    return f"Good {part}{', ' + name if name else ''}. Toby is online and ready."


class Session:
    def __init__(self, cfg: dict, mute: bool = False, quick: bool = False, at_boot: bool = False):
        self.cfg = cfg
        self.quick = quick
        self.at_boot = at_boot
        self.voice: Voice | None = None
        self.mute = mute
        self.brain = Brain(cfg, self.run_tool)
        self.stopping = threading.Event()

    # ==== BOOT =======================================================================

    def boot(self) -> None:
        animate = not self.quick
        ui.clear()
        ui.boot_logo(animate)

        ui.check("core systems", lambda: ("ok", f"python {sys.version.split()[0]} · windows"), animate)
        ui.check("memory", lambda: ("ok", str(config.HOME)), animate)
        ui.check("voice", self._start_voice, animate)
        ui.check("neural link", self._check_brain, animate)
        ui.check("telemetry", lambda: ("ok", " · ".join(tools.system_summary().split(" · ")[:3])), animate)
        ui.check("app index", lambda: ("ok", f"{len(tools.app_index())} apps found"), animate)

        voice = "off" if not (self.voice and self.voice.ok) else ("muted" if self.mute else self.voice.label)
        hello = greeting(self.cfg)
        ui.online(hello, self.cfg["model"] if self.brain.client else "not connected", voice)
        self.speak(hello)

    def _start_voice(self) -> tuple[str, str]:
        if not self.cfg["voice"]:
            self.voice = None
            return "off", "disabled in settings"
        self.voice = Voice(True, self.cfg["voice_name"], self.cfg["voice_rate"])
        if not self.voice.ok:
            return "warn", f"unavailable ({self.voice.error}) · text only"
        return "ok", self.voice.label + (" · muted" if self.mute else "")

    def _check_brain(self) -> tuple[str, str]:
        status, detail = check_connection(self.cfg)
        # Launched at Windows login the Wi-Fi may not be up yet: keep trying for ~30s.
        tries = 0
        while self.at_boot and detail.startswith("offline") and tries < 10:
            time.sleep(3)
            tries += 1
            status, detail = check_connection(self.cfg)
        return status, detail

    # ==== LISTEN → UNDERSTAND → ACT → RESPOND =========================================

    def loop(self) -> str:
        while not self.stopping.is_set():
            try:
                text = ui.prompt().strip()
            except (EOFError, KeyboardInterrupt):
                return "closed"
            if not text:
                continue
            if text.lower().strip(".! ") in EXIT_WORDS:
                return "you said goodbye"
            if text.startswith("/"):
                self.slash(text)
                continue
            if self.voice:
                self.voice.stop()  # stop talking when you start a new request
            try:
                answer = self.quick_intent(text) or self.brain.ask(text)
            except BrainError as exc:
                answer = str(exc)
            except KeyboardInterrupt:
                ui.info("cancelled")
                continue
            ui.reply(answer)
            self.speak(answer)
        return "stopped"

    def quick_intent(self, text: str) -> str | None:
        """Common commands handled locally: instant, and they cost no AI tokens.
        Returns None to let the AI handle it."""
        t = text.lower().strip().rstrip(".!?")
        t = re.sub(r"^(hey |ok )?toby[, ]*", "", t)
        t = re.sub(r"^(please |can you |could you )", "", t)

        if t in ("time", "what time is it", "what's the time", "whats the time"):
            return f"It's {dt.datetime.now():%I:%M %p}.".replace(" 0", " ")
        if t in ("date", "what's the date", "whats the date", "what day is it", "today's date"):
            return f"Today is {dt.datetime.now():%A, %d %B %Y}."
        if t in ("lock", "lock screen", "lock the pc", "lock my pc", "lock the laptop", "lock my laptop"):
            self.speak("Locking.")
            self.run_tool("power", {"action": "lock"})
            return "Locked."

        m = re.fullmatch(r"(?:open|launch|start)\s+(.+)", t)
        if not m:
            return None
        target = m.group(1).strip()
        if target in tools.SITES or re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", target):
            result = self.run_tool("open_web", {"url": target})
            return None if result.startswith("error") else f"Opening {target}."
        if tools.known_folder(target):
            result = self.run_tool("open_path", {"path": target})
            return None if result.startswith("error") else f"Opening {target}."
        found = tools.find_app(target, min_score=85)  # strict: only confident matches
        if found:
            self.run_tool("open_app", {"name": target})
            return f"Opening {found[0]}."
        return None

    def run_tool(self, name: str, args: dict) -> str:
        """Run one tool for the brain (or quick_intent): confirm if risky, show progress."""
        spec = tools.TOOLS.get(name)
        if not spec:
            return f"error: there is no tool called {name}"
        args = tools.clean_args(name, args)
        desc = spec["describe"](args)
        needs_ok = spec["confirm"](args) if callable(spec["confirm"]) else spec["confirm"]
        if needs_ok:
            self.speak("I need your go-ahead for that.")
            if not ui.confirm(f"Toby wants to: {desc}. Allow?"):
                ui.info("declined")
                return "error: the user declined. Do not try again unless they ask."
        try:
            with ui.action(desc) as act:
                try:
                    return str(spec["fn"](**args))
                except tools.ToolError as exc:
                    act.fail(str(exc))
                    return f"error: {exc}"
                except (TypeError, ValueError) as exc:
                    act.fail("bad arguments")
                    return f"error: bad arguments ({exc})"
        except KeyboardInterrupt:
            raise
        except Exception as exc:  # a tool crashed: report it instead of killing Toby
            return f"error: {exc}"

    def slash(self, text: str) -> None:
        cmd = text.split()[0].lower()
        if cmd == "/help":
            ui.help_table()
        elif cmd in ("/mute", "/unmute"):
            self.mute = cmd == "/mute"
            if self.mute and self.voice:
                self.voice.stop()
            ui.info("voice muted" if self.mute else "voice on")
        elif cmd == "/clear":
            self.brain.reset()
            ui.info("conversation cleared")
        elif cmd == "/usage":
            u = config.usage_today()
            ui.info(f"today: {u['tokens']:,} tokens in {u['calls']} AI calls · budget {self.cfg['daily_token_budget']:,}")
        elif cmd == "/status":
            ui.info(tools.system_summary())
        else:
            ui.warn(f"unknown command {cmd} · try /help")

    def speak(self, text: str) -> None:
        if self.voice and not self.mute:
            self.voice.say(text)

    # ==== SHUTDOWN ===================================================================

    def watch_for_stop(self) -> None:
        """Background thread: shut down when `toby stop` drops the signal file."""
        while not self.stopping.is_set():
            if config.STOP_FILE.exists():
                try:
                    config.STOP_FILE.unlink()
                except OSError:
                    pass
                self.stopping.set()
                self.shutdown("stopped from another terminal")
                config.clear_pid()
                os._exit(0)  # the main thread is blocked waiting for input; end the process
            time.sleep(0.4)

    def shutdown(self, reason: str) -> None:
        bye = "Shutting down. See you soon."
        self.speak(bye)
        ui.power_down(reason)
        if self.voice:
            self.voice.wait(4)


def start(mute: bool = False, quick: bool = False, at_boot: bool = False) -> int:
    pid = config.running_pid()
    if pid:
        ui.warn(f"Toby is already running (pid {pid}). Use `toby stop` first.")
        return 1
    cfg = config.load()
    config.write_pid()
    atexit.register(config.clear_pid)
    try:
        config.STOP_FILE.unlink(missing_ok=True)
    except OSError:
        pass

    session = Session(cfg, mute=mute, quick=quick, at_boot=at_boot)
    tools.notify = lambda msg: (ui.notify(msg), session.speak(msg))
    try:
        session.boot()
    except KeyboardInterrupt:
        ui.power_down("boot cancelled")
        return 130
    threading.Thread(target=session.watch_for_stop, daemon=True, name="toby-stop-watch").start()
    reason = session.loop()
    session.stopping.set()
    session.shutdown(reason)
    return 0
