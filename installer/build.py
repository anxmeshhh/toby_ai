"""One file that installs Toby on a PC without Python: Toby-Setup-<version>.exe. For whoever makes a release; Toby never runs this.

    python installer/build.py            → dist/Toby-Setup-0.4.0.exe
    python installer/build.py --folder   → only dist/Toby, to try it without installing

What's inside is what this Python has: Python itself, the packages in pyproject.toml with what they need, and toby/ from here.
So first make a fresh one: `python -m venv` isn't enough for Python itself, but `pip install .` in a clean Python 3.12 is.
Nothing is downloaded, signed or published here. Windows' own IExpress packs it. How it installs: toby/install.py.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata as metadata
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import tomllib
from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parent.parent
# Lib holds tests, an editor and a demo that nobody needs here
LEAVE_OUT = shutil.ignore_patterns("__pycache__", "site-packages", "test", "tests", "idlelib", "turtledemo", "ensurepip", "lib2to3", "*.pdb", "*_d.*")
INSTALL = r"""@echo off
title Installing Toby
echo.
echo   Installing Toby. This takes a minute or two.
echo.
set "TOBY_NEW=%LOCALAPPDATA%\Programs\Toby\app-{version}-%RANDOM%"
mkdir "%TOBY_NEW%" || goto bad
"%SystemRoot%\System32\tar.exe" -xf "%~dp0toby.zip" -C "%TOBY_NEW%" || goto bad
"%TOBY_NEW%\python.exe" -m toby.install || goto bad
exit /b 0
:bad
if exist "%TOBY_NEW%" rmdir /s /q "%TOBY_NEW%"
echo.
echo   That didn't work. Is there enough room on the disk (1 GB)? An older Toby is still there.
pause
exit /b 1
"""
IEXPRESS = """[Version]
Class=IEXPRESS
SEDVersion=3
[Options]
PackagePurpose=InstallApp
ShowInstallProgramWindow=0
HideExtractAnimation=0
UseLongFileName=1
InsideCompressed=0
CAB_FixedSize=0
CAB_ResvCodeSigning=0
RebootMode=N
InstallPrompt=
DisplayLicense=
FinishMessage=
TargetName={target}
FriendlyName=Toby
AppLaunched=cmd /c install.cmd
PostInstallCmd=<None>
AdminQuietInstCmd=
UserQuietInstCmd=
SourceFiles=SourceFiles
[SourceFiles]
SourceFiles0={folder}
[SourceFiles0]
install.cmd=
toby.zip=
"""


def version() -> str:
    return re.search(r'__version__ = "([\d.]+)"', (ROOT / "toby/__init__.py").read_text("utf-8"))[1]


def needed() -> list[metadata.Distribution]:
    """The packages in pyproject.toml and what they need, as they are installed here. pip too: Toby can add a voice later."""
    found: dict[str, metadata.Distribution] = {}

    def add(name: str) -> None:
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in found:
            return
        try:
            found[key] = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            sys.exit(f"{name} isn't installed here. Run: pip install .")
        for line in found[key].requires or []:
            need = Requirement(line)
            if not need.marker or need.marker.evaluate({"extra": ""}):
                add(need.name)

    for line in tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["dependencies"]:
        add(Requirement(line).name)
    add("pip")
    return list(found.values())


def folder(app: Path) -> None:
    """Toby with a Python of his own, that runs from wherever it's put."""
    base = Path(sys.base_prefix)
    shutil.rmtree(app, ignore_errors=True)
    app.mkdir(parents=True)
    for name in ("python.exe", "pythonw.exe", "python3.dll", f"python{sys.version_info[0]}{sys.version_info[1]}.dll",
                 "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copy2(base / name, app)
    for name in ("msvcp140.dll", "msvcp140_1.dll"):  # the voice needs them, and a new Windows doesn't have them
        shutil.copy2(Path(os.environ["SYSTEMROOT"]) / "System32" / name, app)
    for name in ("Lib", "DLLs", "tcl"):
        shutil.copytree(base / name, app / name, ignore=LEAVE_OUT)
    # with this file it looks nowhere else: not at another Python on that PC, and not at its settings
    (app / f"python{sys.version_info[0]}{sys.version_info[1]}._pth").write_text("Lib\nDLLs\nLib\\site-packages\nimport site\n")
    site = app / "Lib" / "site-packages"
    for package in needed():
        for file in package.files or []:
            if ".." in file.parts or file.suffix == ".pyc":  # programs in Scripts: they name the Python of this PC
                continue
            there = site / file
            there.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(file.locate(), there)
    shutil.copytree(ROOT / "toby", site / "toby", ignore=shutil.ignore_patterns("__pycache__"))


def works(app: Path) -> None:
    """It starts, with nothing of this PC's Python."""
    with tempfile.TemporaryDirectory() as home:
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "TEMP", "TMP", "LOCALAPPDATA", "APPDATA", "USERPROFILE")}
        ask = "import sys, tkinter, toby.overlay, toby.doctor, toby.install, pip; print([p for p in sys.path if not p.startswith(sys.prefix)])"
        said = subprocess.run([app / "python.exe", "-B", "-c", ask], env={**env, "TOBY_HOME": home, "PATH": env.get("SYSTEMROOT", "") + r"\System32"},
                              capture_output=True, text=True, timeout=300)
    if said.returncode or said.stdout.strip() != "[]":
        sys.exit(f"what was built doesn't start:\n{said.stdout}{said.stderr[-2000:]}")


def pack(app: Path, target: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        with zipfile.ZipFile(Path(tmp) / "toby.zip", "w", zipfile.ZIP_DEFLATED) as packed:
            for file in sorted(app.rglob("*")):
                if file.is_file():
                    packed.write(file, file.relative_to(app))
        (Path(tmp) / "install.cmd").write_text(INSTALL.format(version=version()), "ascii", newline="\r\n")
        sed = Path(tmp) / "toby.sed"
        sed.write_text(IEXPRESS.format(target=target, folder=tmp), "mbcs", newline="\r\n")
        target.unlink(missing_ok=True)
        subprocess.run([Path(os.environ["SYSTEMROOT"]) / "System32/iexpress.exe", "/N", "/Q", sed], timeout=1800)
    if not target.exists():
        sys.exit("IExpress made nothing")


def main() -> None:
    ask = argparse.ArgumentParser()
    ask.add_argument("--folder", action="store_true", help="only the folder")
    ask.add_argument("--out", type=Path, default=ROOT / "dist")
    said = ask.parse_args()
    app, target = said.out.resolve() / "Toby", said.out.resolve() / f"Toby-Setup-{version()}.exe"
    folder(app)
    works(app)
    print(f"{app}: {sum(f.stat().st_size for f in app.rglob('*') if f.is_file()) / 1e6:.0f} MB, and it starts")
    if not said.folder:
        pack(app, target)
        with open(target, "rb") as file:
            print(f"{target}: {target.stat().st_size / 1e6:.0f} MB\nsha256 {hashlib.file_digest(file, 'sha256').hexdigest()}")


if __name__ == "__main__":
    main()
