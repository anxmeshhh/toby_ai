"""The `toby` command. The terminal is only for starting and stopping Toby;
everything else happens in the floating bar on your screen.

  toby start        wake Toby: boot checks in the terminal, then it moves on screen
  toby stop         put Toby to sleep (from any terminal)
  toby status       awake or asleep? tokens used today?
  toby setup        API key, your name, voice
  toby autostart on|off|status   wake Toby when you log in to Windows
  toby logs         what Toby has been doing (and why it failed, if it did)
  toby connect gmail             sign in, so Toby can work with that account (toby connections: which there are)
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

import psutil

from . import __version__, config, kokoro, ui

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
    return detached([_pythonw(), "-m", "toby", "overlay"])


def detached(cmd: list[str]) -> subprocess.Popen:
    """It goes on when this process ends."""
    args = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                close_fds=True, cwd=str(Path.home()))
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

    from . import tools
    from .brain import check_connection

    cfg = config.load()
    if not cfg.get("onboarded") and sys.stdin.isatty():
        from . import onboarding

        if not onboarding.run(cfg):
            ui.info("Okay. Run toby start whenever you're ready.")
            return 0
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
            scene.line("ctrl+space shows or hides it · toby stop puts it to sleep", "grey50")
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
            scene.line("Toby didn't answer, so it was force-closed.", ui.WARN)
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
    scene.line(f"voice     {'on' if cfg['voice'] else 'off'}" + (f" · {kokoro.label(cfg)}" if kokoro.label(cfg) else ""),
               "grey70")
    scene.line(f"autostart {'on' if _startup_file().exists() else 'off'}", "grey70")
    scene.line(f"tokens    {u['tokens']:,} / {cfg['daily_token_budget']:,} today", "grey70")
    ui.console.print(scene)
    return 0


def cmd_setup(args) -> int:
    """Run the onboarding again to change anything."""
    from . import onboarding

    running = bool(config.running_pid())
    start_now = onboarding.run(config.load(), offer_start=not running)
    if running:
        ui.info("Saved. Run toby stop, then toby start, to use the new settings.")
        return 0
    return cmd_start(argparse.Namespace(quick=False)) if start_now else 0


# ---- autostart: a shortcut in the Windows Startup folder ----------------------------

def _startup_file() -> Path:
    import os

    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Toby.lnk"


def set_autostart(on: bool, quiet: bool = False) -> bool:
    """Add or remove Toby's shortcut in the Startup folder. Returns True on success."""
    target = _startup_file()
    if not on:
        target.unlink(missing_ok=True)
        if not quiet:
            ui.console.print(f"  [bold {ui.OK}]✓[/] Autostart removed.")
        return True
    if not shortcut(target):
        return False
    if not quiet:
        ui.console.print(f"  [bold {ui.OK}]✓[/] Toby will wake up when you log in.  [grey50]{target}[/]")
    return True


def shortcut(target: Path) -> bool:
    """One that starts Toby, straight to pythonw: he appears with no terminal window."""
    ps = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:TOBY_LNK);"
          "$s.TargetPath=$env:TOBY_EXE; $s.Arguments='-m toby overlay';"
          "$s.WorkingDirectory=$env:USERPROFILE; $s.Description='Toby'; $s.Save()")
    import os

    env = {**os.environ, "TOBY_LNK": str(target), "TOBY_EXE": _pythonw()}
    done = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], env=env,
                          capture_output=True, text=True)
    if done.returncode != 0 or not target.exists():
        ui.warn(f"Couldn't create the shortcut: {done.stderr.strip()[:200]}")
        return False
    return True


def cmd_autostart(args) -> int:
    if args.state == "status":
        ui.info(f"autostart is {'on' if _startup_file().exists() else 'off'}")
        return 0
    return 0 if set_autostart(args.state == "on") else 1


def cmd_overlay(_args) -> int:
    from .supervisor import run

    return run()


def cmd_bar(_args) -> int:
    from .overlay import run

    return run()


def cmd_hud(_args) -> int:
    """Open the dashboard: in the running bar, or on its own if Toby is asleep."""
    if config.running_pid():
        config.HUD_FILE.write_text("hud")
        return 0
    from . import hud

    return hud.run_standalone(config.load())


def cmd_eval(args) -> int:
    from . import evals

    return evals.run_jobs(config.load()) if args.jobs else evals.run(config.load(), args.all)


def cmd_index(args) -> int:
    """Index documents and/or Toby's project for search by meaning."""
    from rich.progress import BarColumn, Progress, TextColumn

    from . import knowledge, semantic

    if not semantic.available():
        ui.warn("Search by meaning needs fastembed:  pip install fastembed")
        return 1
    names = ["project", "documents"] if args.what == "all" else [args.what]
    for name in names:
        with Progress(TextColumn("  [white]{task.description:<10}"), BarColumn(), TextColumn("{task.fields[file]}",
                      style="grey50"), console=ui.console, transient=True) as bar:
            job = bar.add_task(name, total=None, file="loading the model…")
            read, added = knowledge.build(name, lambda i, n, p, job=job: bar.update(job, completed=i, total=n,
                                                                            file=p.name[:40]))
        ui.console.print(f"  [bold {ui.OK}]✓[/] {name:<10} [grey70]{read} files read, {added} pieces added, "
                         f"{len(semantic.index(name))} in the index[/]")
    return 0


def cmd_connect(args) -> int:
    """Sign in to a service in the browser (and set up your own app there the first time), or with a key you paste."""
    from . import connectors, tools

    try:
        from rich.prompt import Prompt

        c = connectors.get(args.service)
        if c.check:
            ui.info(f"{c.label} works with a key that you make there: {c.page}")
            ui.info(f"How to, step by step: https://github.com/anxmeshhh/toby_ai/blob/main/docs/connect/{c.name}.md")
            return _connected(connectors.connect(c.name, Prompt.ask("  Key (hidden while you paste)", console=ui.console, password=True)))
        if args.new_app or not c.company.client_id():
            ui.info(f"Toby signs in through your own {c.company.label} app. Making one takes about 10 minutes, once:")
            ui.info(f"https://github.com/anxmeshhh/toby_ai/blob/main/docs/connect/{c.company.name}.md")
            c.company.save_client(Prompt.ask("  Client ID", console=ui.console),
                                  Prompt.ask("  Client secret (hidden while you paste)", console=ui.console, password=True) if c.company.secret else "")
        ui.info(f"Opening the consent page for {c.label} in your browser. I'm waiting for your answer there…")
        ui.info(f"{c.company.label} shows an error page instead? Press Ctrl+C, then run this again with --new-app.")
        done = connectors.connect(c.name)
    except (tools.ToolError, ConnectionError) as exc:
        ui.warn(f"Not connected: {exc}.")
        return 1
    return _connected(done)


def _connected(done: str) -> int:
    ui.console.print(f"  [bold {ui.OK}]✓[/] {done}")
    _tell_running_toby()
    return 0


def cmd_disconnect(args) -> int:
    from . import connectors, tools

    try:
        ui.info(connectors.disconnect(args.service))
    except tools.ToolError as exc:
        ui.warn(str(exc))
        return 1
    _tell_running_toby()
    return 0


def _tell_running_toby() -> None:
    if config.running_pid():
        ui.info("Toby is awake: open its Connections page (Ctrl+7) and it will notice.")


def cmd_connections(_args) -> int:
    from . import connectors

    for c in connectors.every():
        allowed = connectors.granted(c.name)
        ui.info(f"{c.label:<16} " + (f"connected · Toby can {', '.join(c.scopes[s] for s in allowed)}" if allowed
                                     else f"not connected · toby connect {c.name}"))
    return 0


def cmd_doctor(_args) -> int:
    from . import doctor

    return doctor.run(config.load())


def cmd_logs(args) -> int:
    from rich.text import Text

    styles = {"ERROR": ui.ERR, "CRITICAL": f"bold {ui.ERR}", "WARNING": ui.WARN}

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
                      ("toby setup", "guided setup: name, AI key, voice, startup"),
                      ("toby autostart on", "wake up when you log in to Windows"),
                      ("toby logs", "what Toby has been doing"),
                      ("toby doctor", "check everything, with fixes"),
                      ("toby eval", "score the AI on real requests"),
                      ("toby index", "make documents searchable by meaning"),
                      ("toby connections", "your accounts: connected or not"),
                      ("toby hud", "full-screen live dashboard")):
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
    sub.add_parser("setup", help="guided setup: name, AI key, voice, startup").set_defaults(fn=cmd_setup)
    p = sub.add_parser("autostart", help="wake Toby at Windows login")
    p.add_argument("state", choices=["on", "off", "status"])
    p.set_defaults(fn=cmd_autostart)
    sub.add_parser("hud", help="full-screen live dashboard").set_defaults(fn=cmd_hud)
    p = sub.add_parser("eval", help="test the AI brain with 10 real requests (uses tokens)")
    p.add_argument("--all", action="store_true", help="all of them at once")
    p.add_argument("--jobs", action="store_true", help="the 20 jobs that go from one app into another")
    p.set_defaults(fn=cmd_eval)
    p = sub.add_parser("index", help="index documents / Toby's code for search by meaning")
    p.add_argument("what", nargs="?", default="all", choices=["all", "documents", "project"])
    p.set_defaults(fn=cmd_index)
    p = sub.add_parser("connect", help="connect an account: gmail, calendar, drive, github, notion, slack, outlook, onedrive, teams or zoom")
    p.add_argument("service")
    p.add_argument("--new-app", action="store_true", help="paste another client ID (Google: and secret)")
    p.set_defaults(fn=cmd_connect)
    p = sub.add_parser("disconnect", help="disconnect an account")
    p.add_argument("service")
    p.set_defaults(fn=cmd_disconnect)
    sub.add_parser("connections", help="which accounts are connected").set_defaults(fn=cmd_connections)
    sub.add_parser("doctor", help="check everything and say how to fix problems").set_defaults(fn=cmd_doctor)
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
