"""The `toby` command. The terminal is only for starting and stopping Toby;
everything else happens in the floating bar on your screen.

  toby start        wake Toby: boot checks in the terminal, then it moves on screen
  toby stop         put Toby to sleep (from any terminal)
  toby status       awake or asleep? tokens used today?
  toby setup        API key, your name, voice
  toby autostart on|off|status   wake Toby when you log in to Windows
  toby logs         what Toby has been doing (and why it failed, if it did)
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import psutil

from . import __version__, config, ui

DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def _pythonw() -> str:
    """pythonw.exe runs Python without a console window."""
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return str(pyw if pyw.exists() else exe)


def launch_overlay() -> subprocess.Popen:
    """Start the on-screen bar as its own process, detached from this terminal,
    so closing the terminal doesn't close Toby."""
    args = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                close_fds=True, cwd=str(Path.home()))
    cmd = [_pythonw(), "-m", "toby", "overlay"]
    try:
        return subprocess.Popen(cmd, creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
                                | CREATE_BREAKAWAY_FROM_JOB, **args)
    except OSError:  # some terminals don't allow leaving their job; start normally then
        return subprocess.Popen(cmd, creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP, **args)


def _log_tail(n: int = 4) -> list[str]:
    try:
        return config.LOG_FILE.read_text("utf-8", "replace").strip().splitlines()[-n:]
    except OSError:
        return []


# ---- start / stop / status ----------------------------------------------------------

def cmd_start(args) -> int:
    if config.running_pid():
        config.ensure_home()
        config.SHOW_FILE.write_text("show")
        scene = ui.Scene("happy", "already awake")
        scene.line("Bringing the bar to the front.", "grey70")
        with scene.live():
            time.sleep(1.0)
        return 0

    from .brain import check_connection
    from . import tools

    cfg = config.load()
    quick = args.quick
    scene = ui.Scene("sleeping", "waking up…")
    with scene.live():
        time.sleep(0 if quick else 1.2)
        scene.set("idle")
        scene.subtitle = "running checks"
        scene.check("settings", lambda: ("ok", str(config.HOME)), 0 if quick else 0.3)
        scene.set("thinking")
        scene.check("neural link", lambda: check_connection(cfg), 0 if quick else 0.3)
        scene.check("telemetry", lambda: ("ok", " · ".join(tools.system_summary().split(" · ")[:3])),
                    0 if quick else 0.3)
        scene.set("working")
        status, detail = scene.check("on screen", lambda: _start_overlay(), 0)
        if status == "ok":
            scene.set("happy")
            scene.subtitle = "awake"
            scene.line("Toby is on your screen.", "bold white")
            scene.line(f"ctrl+space shows or hides it · toby stop puts it to sleep", "grey50")
            time.sleep(0 if quick else 1.4)
            scene.set("idle")
            time.sleep(0.2)
        else:
            scene.set("error")
            scene.subtitle = "couldn't start"
            for line in _log_tail():
                scene.line(line, "grey50")
            scene.line(f"full log: {config.LOG_FILE}", "grey50")
            time.sleep(1.5)
    return 0 if status == "ok" else 1


def _start_overlay() -> tuple[str, str]:
    """Launch the supervisor, then wait until its bar says it's ready."""
    config.READY_FILE.unlink(missing_ok=True)
    proc = launch_overlay()
    deadline = time.time() + 20
    while time.time() < deadline:
        if config.READY_FILE.exists() and config.running_pid() == proc.pid:
            return "ok", f"floating bar · pid {proc.pid}"
        if proc.poll() is not None:
            return "fail", f"Toby exited (code {proc.returncode})"
        time.sleep(0.1)
    return "fail", "the bar didn't come up in 20s"


def cmd_stop(_args) -> int:
    pid = config.running_pid()
    if not pid:
        scene = ui.Scene("sleeping", "already asleep")
        ui.console.print(scene)
        return 0
    config.ensure_home()
    config.STOP_FILE.write_text("stop")
    scene = ui.Scene("idle", "going to sleep…")
    with scene.live():
        time.sleep(0.5)
        scene.set("sleeping")
        deadline = time.time() + 10  # the bar says goodbye first
        while time.time() < deadline and psutil.pid_exists(pid):
            time.sleep(0.1)
        if psutil.pid_exists(pid) and config.running_pid() == pid:
            try:
                proc = psutil.Process(pid)
                for p in [*proc.children(recursive=True), proc]:  # the bar, then the supervisor
                    p.terminate()
            except psutil.Error:
                pass
            config.PID_FILE.unlink(missing_ok=True)
            scene.subtitle = "asleep"
            scene.line("Toby didn't answer, so it was force-closed.", "#ffaf5f")
        else:
            scene.subtitle = "asleep"
            scene.line("Toby is asleep. toby start wakes it up.", "grey70")
        time.sleep(1.6)
    config.STOP_FILE.unlink(missing_ok=True)
    return 0


def cmd_status(_args) -> int:
    cfg = config.load()
    pid = config.running_pid()
    u = config.usage_today()
    if pid:
        up = int((time.time() - psutil.Process(pid).create_time()) // 60)
        scene = ui.Scene("idle", f"awake · on screen for {up // 60}h {up % 60}m" if up >= 60 else
                         f"awake · on screen for {up}m")
    else:
        scene = ui.Scene("sleeping", "asleep · toby start wakes it up")
    scene.line(f"brain     {cfg['model']} · key {'set' if config.api_key(cfg) else 'missing (toby setup)'}", "grey70")
    scene.line(f"voice     {'on' if cfg['voice'] else 'off'}" + (f" · {cfg['voice_name']}" if cfg["voice_name"] else ""),
               "grey70")
    scene.line(f"autostart {'on' if _startup_file().exists() else 'off'}", "grey70")
    scene.line(f"tokens    {u['tokens']:,} / {cfg['daily_token_budget']:,} today", "grey70")
    ui.console.print(scene)
    return 0


def cmd_setup(_args) -> int:
    from rich.prompt import Confirm, Prompt

    from .brain import check_connection
    from .voice import Voice

    cfg = config.load()
    ui.console.print(ui.Scene("idle", "setup"))
    ui.info(f"Settings are saved in {config.CONFIG_FILE} (never in the repo).")
    ui.console.print()

    cfg["user_name"] = Prompt.ask("  What should Toby call you?", default=config.user_name(cfg) or None,
                                  console=ui.console) or ""
    has_key = bool(cfg.get("groq_api_key"))
    hint = " (Enter keeps the current one)" if has_key else " (from console.groq.com/keys)"
    key = Prompt.ask(f"  Groq API key{hint}", password=True, default="", show_default=False, console=ui.console)
    if key.strip():
        cfg["groq_api_key"] = key.strip()
    status, _ = ui.check("checking key", lambda: check_connection(cfg))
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
    ui.console.print("\n  [bold #5fd787]✓[/] Saved. Run [bold]toby start[/]"
                     + (" (then toby stop and start again to use the new settings)." if config.running_pid() else "."))
    return 0 if status != "fail" else 1


# ---- autostart: a shortcut in the Windows Startup folder ----------------------------

def _startup_file() -> Path:
    import os

    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Toby.lnk"


def cmd_autostart(args) -> int:
    target = _startup_file()
    if args.state == "on":
        # A shortcut straight to pythonw: Toby appears at login with no terminal window.
        ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:TOBY_LNK);"
              "$s.TargetPath=$env:TOBY_EXE; $s.Arguments='-m toby overlay';"
              "$s.WorkingDirectory=$env:USERPROFILE; $s.Description='Toby'; $s.Save()")
        import os

        env = {**os.environ, "TOBY_LNK": str(target), "TOBY_EXE": _pythonw()}
        done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env,
                              capture_output=True, text=True)
        if done.returncode != 0 or not target.exists():
            ui.warn(f"Couldn't create the shortcut: {done.stderr.strip()[:200]}")
            return 1
        ui.console.print(f"  [bold #5fd787]✓[/] Toby will wake up when you log in.  [grey50]{target}[/]")
    elif args.state == "off":
        target.unlink(missing_ok=True)
        ui.console.print("  [bold #5fd787]✓[/] Autostart removed.")
    else:
        ui.info(f"autostart is {'on' if target.exists() else 'off'}")
    return 0


def cmd_overlay(_args) -> int:
    from .supervisor import run

    return run()


def cmd_bar(_args) -> int:
    from .overlay import run

    return run()


def cmd_logs(args) -> int:
    from rich.text import Text

    styles = {"ERROR": "#ff5f5f", "CRITICAL": "bold #ff5f5f", "WARNING": "#ffaf5f"}

    def show(line: str) -> None:
        level = next((lv for lv in styles if f" {lv} " in line), None)
        ui.console.print(Text(line, style=styles.get(level, "grey70")), soft_wrap=True)

    if not config.LOG_FILE.exists():
        ui.info("No log yet. It appears after the first `toby start`.")
        return 0
    lines = config.LOG_FILE.read_text("utf-8", "replace").splitlines()
    for line in lines[-args.lines:]:
        show(line)
    if args.follow:
        ui.info("following… Ctrl+C to stop")
        with config.LOG_FILE.open(encoding="utf-8", errors="replace") as f:
            f.seek(0, 2)
            while True:
                line = f.readline()
                if line:
                    show(line.rstrip("\n"))
                else:
                    time.sleep(0.3)
    return 0


def cmd_help(parser) -> int:
    scene = ui.Scene("idle")
    for cmd, what in (("toby start", "wake Toby up (it moves onto your screen)"),
                      ("toby stop", "put Toby to sleep"),
                      ("toby status", "awake or asleep?"),
                      ("toby setup", "API key, your name, voice"),
                      ("toby autostart on", "wake up when you log in to Windows"),
                      ("toby logs", "what Toby has been doing")):
        scene.line(f"{cmd:<18} {what}", "grey70")
    ui.console.print(scene)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="toby", description="Toby, your Windows assistant.")
    parser.add_argument("--version", action="version", version=f"toby {__version__}")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("start", help="wake Toby up")
    p.add_argument("--quick", action="store_true", help="skip the animations")
    p.set_defaults(fn=cmd_start)
    sub.add_parser("stop", help="put Toby to sleep").set_defaults(fn=cmd_stop)
    sub.add_parser("status", help="awake or asleep?").set_defaults(fn=cmd_status)
    sub.add_parser("setup", help="API key, name, voice").set_defaults(fn=cmd_setup)
    p = sub.add_parser("autostart", help="wake Toby at Windows login")
    p.add_argument("state", choices=["on", "off", "status"])
    p.set_defaults(fn=cmd_autostart)
    p = sub.add_parser("logs", help="show what Toby has been doing")
    p.add_argument("-n", "--lines", type=int, default=30, help="how many lines (default 30)")
    p.add_argument("-f", "--follow", action="store_true", help="keep showing new lines")
    p.set_defaults(fn=cmd_logs)
    sub.add_parser("overlay", help=argparse.SUPPRESS).set_defaults(fn=cmd_overlay)  # supervisor
    sub.add_parser("bar", help=argparse.SUPPRESS).set_defaults(fn=cmd_bar)  # the window itself

    args = parser.parse_args(argv)
    if not getattr(args, "fn", None):
        return cmd_help(parser)
    try:
        return args.fn(args)
    except KeyboardInterrupt:
        return 130
