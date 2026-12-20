"""The `toby` command.

  toby start        boot Toby in this terminal
  toby stop         shut down a running Toby (from any terminal)
  toby status       is Toby running? since when?
  toby setup        API key, your name, voice
  toby autostart on|off|status   start Toby when you log in to Windows
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from pathlib import Path

import psutil

from . import __version__, config, ui


def cmd_start(args) -> int:
    from .session import start

    return start(mute=args.mute, quick=args.quick, at_boot=args.boot)


def cmd_stop(_args) -> int:
    pid = config.running_pid()
    if not pid:
        ui.info("Toby isn't running.")
        return 0
    config.ensure_home()
    config.STOP_FILE.write_text("stop")
    with ui.thinking("sending stop signal"):
        for _ in range(60):  # Toby says goodbye first, so give it a few seconds
            if not psutil.pid_exists(pid):
                break
            time.sleep(0.15)
    if psutil.pid_exists(pid) and config.running_pid() == pid:
        try:
            psutil.Process(pid).terminate()
        except psutil.Error:
            pass
        config.PID_FILE.unlink(missing_ok=True)
        ui.warn("Toby didn't respond, so it was force-closed.")
    else:
        ui.console.print("  [bold #5fd787]✓[/] Toby stopped.")
    config.STOP_FILE.unlink(missing_ok=True)
    return 0


def cmd_status(_args) -> int:
    cfg = config.load()
    pid = config.running_pid()
    if pid:
        up = time.time() - psutil.Process(pid).create_time()
        ui.console.print(f"  [bold #5fd787]●[/] Toby is [bold]online[/]  [grey50]pid {pid} · up {int(up // 60)}m[/]")
    else:
        ui.console.print("  [bold #ff5f5f]●[/] Toby is [bold]offline[/]  [grey50]run `toby start`[/]")
    u = config.usage_today()
    key = "set" if config.api_key(cfg) else "missing"
    ui.info(f"brain {cfg['model']} · key {key} · voice {'on' if cfg['voice'] else 'off'} · "
            f"autostart {'on' if _startup_file().exists() else 'off'}")
    ui.info(f"AI tokens today {u['tokens']:,} / {cfg['daily_token_budget']:,}")
    return 0


def cmd_setup(_args) -> int:
    from rich.prompt import Confirm, Prompt

    from .brain import check_connection
    from .voice import Voice

    cfg = config.load()
    ui.boot_logo(animate=False)
    ui.info(f"Settings are saved in {config.CONFIG_FILE} (never in the repo).")
    ui.console.print()

    cfg["user_name"] = Prompt.ask("  What should Toby call you?", default=config.user_name(cfg) or None,
                                  console=ui.console) or ""
    has_key = bool(cfg.get("groq_api_key"))
    hint = " (Enter keeps the current one)" if has_key else " (from console.groq.com/keys)"
    key = Prompt.ask(f"  Groq API key{hint}", password=True, default="", show_default=False, console=ui.console)
    if key.strip():
        cfg["groq_api_key"] = key.strip()
    status, detail = ui.check("checking key", lambda: check_connection(cfg))
    cfg["model"] = Prompt.ask("  Model", default=cfg["model"], console=ui.console)

    cfg["voice"] = Confirm.ask("  Speak replies out loud?", default=cfg["voice"], console=ui.console)
    if cfg["voice"]:
        voices = Voice(True).voices()
        for i, v in enumerate(voices, 1):
            ui.info(f"{i}. {v}")
        if voices:
            pick = Prompt.ask("  Voice number", default="1", console=ui.console)
            if pick.isdigit() and 1 <= int(pick) <= len(voices):
                cfg["voice_name"] = voices[int(pick) - 1].split(" - ")[0]
            demo = Voice(True, cfg["voice_name"], cfg["voice_rate"])
            demo.say("Hello. I'm Toby.")
            demo.wait(5)

    config.save(cfg)
    ui.console.print("\n  [bold #5fd787]✓[/] Saved. Run [bold]toby start[/].")
    return 0 if status != "fail" else 1


# ---- autostart: a small .cmd in the Windows Startup folder --------------------------

def _startup_file() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Toby.cmd"


def cmd_autostart(args) -> int:
    target = _startup_file()
    if args.state == "on":
        python = Path(sys.executable)
        pythonw_free = python.with_name("python.exe") if python.name.lower() == "pythonw.exe" else python
        launch = f'"{pythonw_free}" -m toby start --boot'
        if shutil.which("wt"):
            launch = f'start "" wt.exe --title Toby {launch}'
        target.write_text(f"@echo off\r\ntitle Toby\r\n{launch}\r\n", encoding="utf-8")
        ui.console.print(f"  [bold #5fd787]✓[/] Toby will start when you log in.  [grey50]{target}[/]")
    elif args.state == "off":
        target.unlink(missing_ok=True)
        ui.console.print("  [bold #5fd787]✓[/] Autostart removed.")
    else:
        ui.info(f"autostart is {'on' if target.exists() else 'off'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="toby", description="Toby, your Windows assistant.")
    parser.add_argument("--version", action="version", version=f"toby {__version__}")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("start", help="boot Toby in this terminal")
    p.add_argument("--mute", action="store_true", help="start with the voice muted")
    p.add_argument("--quick", action="store_true", help="skip the boot animation")
    p.add_argument("--boot", action="store_true", help=argparse.SUPPRESS)  # used by autostart
    p.set_defaults(fn=cmd_start)
    sub.add_parser("stop", help="shut down a running Toby").set_defaults(fn=cmd_stop)
    sub.add_parser("status", help="is Toby running?").set_defaults(fn=cmd_status)
    sub.add_parser("setup", help="API key, name, voice").set_defaults(fn=cmd_setup)
    p = sub.add_parser("autostart", help="start Toby at Windows login")
    p.add_argument("state", choices=["on", "off", "status"])
    p.set_defaults(fn=cmd_autostart)

    args = parser.parse_args(argv)
    if not getattr(args, "fn", None):
        ui.boot_logo(animate=False)
        parser.print_help()
        return 0
    try:
        return args.fn(args)
    except KeyboardInterrupt:
        return 130
