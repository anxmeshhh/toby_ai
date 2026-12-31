"""Toby on a PC without Python: what his installer does after it has put his folder there (installer/build.py makes it).

    Toby-Setup.exe ──► %LOCALAPPDATA%\\Programs\\Toby\\app-0.5.0-1234     each version in a new folder, with its own Python
                       python -m toby.install                          the old one sleeps, the shortcuts lead here, the old folder goes
    Windows' settings ──► python -m toby.install remove

Only for you, so no administrator is needed. Until the shortcuts lead to the new folder, the old Toby is still whole.
What he remembers is in ~/.toby and stays, also when you remove him.
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import winreg
from pathlib import Path

from . import __version__, cli, config

log = logging.getLogger("toby.install")
KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Toby"  # Windows' list of installed apps


def folder() -> Path | None:
    """Where the installer put him. None: he runs from somewhere else, like his source folder."""
    here = Path(sys.executable).parent
    return here if here.parent == Path(os.environ["LOCALAPPDATA"]) / "Programs/Toby" and here.name.startswith("app-") else None


def _start_menu() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Toby.lnk"


def _drop_old(here: Path) -> None:
    """The versions before this one. One that is still in use can't be renamed, so it stays whole until the next time."""
    for old in here.parent.iterdir():
        if old == here or not re.match(r"(?:app|old)-", old.name):
            continue
        gone = old.with_name(f"old-{old.name}")
        try:
            old.rename(gone)
        except OSError:
            log.info("%s is still in use", old.name)
            continue
        shutil.rmtree(gone, ignore_errors=True)


def add() -> int:
    here = folder()
    if not here:
        print("  This isn't an installed Toby. Run Toby-Setup.exe instead.")
        return 1
    if not cli.shortcut(_start_menu()):
        return 1
    try:  # from here on the shortcut leads to this folder, so a failure must not take the folder away (install.cmd)
        _take_over(here)
        print(f"  Toby {__version__} is installed. You find him in the Start menu.")
    except Exception:
        log.exception("not everything worked")
        print(f"  Toby {__version__} is installed, but not everything worked. Start him from the Start menu.")
    return 0


def _take_over(here: Path) -> None:
    if config.running_pid():
        cli.cmd_stop(None)
    if cli._startup_file().exists():  # it led to the old folder
        cli.set_autostart(True, quiet=True)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
        for name, value in {"DisplayName": "Toby", "DisplayVersion": __version__, "InstallLocation": str(here.parent),
                            "DisplayIcon": str(here / "pythonw.exe"), "UninstallString": f'"{here / "pythonw.exe"}" -m toby.install remove'}.items():
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)
    _drop_old(here)
    if config.CONFIG_FILE.exists():
        cli.launch_overlay()
    else:  # in a window of its own, so closing it halfway doesn't count as a failed installation
        subprocess.Popen([str(here / "python.exe"), "-m", "toby", "setup"], creationflags=subprocess.CREATE_NEW_CONSOLE)


def remove() -> int:
    here = folder()
    if not here:
        return 1
    if config.running_pid():
        cli.cmd_stop(None)
    cli.set_autostart(False, quiet=True)
    _start_menu().unlink(missing_ok=True)
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, KEY)
    except FileNotFoundError:
        pass
    ctypes.windll.user32.MessageBoxW(None, f"Toby is removed. What he remembers and your settings are still in {config.HOME}. "
                                     "Delete that folder too if you don't want him back.", "Toby", 0x40)
    # this Python can't delete itself, so it's done a moment after it ends
    subprocess.Popen('cmd /c "ping -n 4 127.0.0.1 >nul & rmdir /s /q "%TOBY_OLD%""', env={**os.environ, "TOBY_OLD": str(here.parent)},
                     cwd=tempfile.gettempdir(), creationflags=subprocess.CREATE_NO_WINDOW)
    return 0


if __name__ == "__main__":
    sys.exit(remove() if sys.argv[1:] == ["remove"] else add())
