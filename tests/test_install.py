"""Installing Toby and removing him. The registry and the shortcuts are pretend ones."""

import os
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from toby import cli, config, install

POPEN = subprocess.Popen  # the tests replace it (conftest.py), and one here runs something for real
BUILD = Path(__file__).parent.parent / "installer" / "build.py"


@pytest.fixture
def box(monkeypatch, tmp_path):
    """A PC where the installer just put app-new. .root; .did: what happened, in order; .keys: Windows' list of apps."""
    p = SimpleNamespace(root=tmp_path / "Programs" / "Toby", did=[], keys={})
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    p.new = p.root / "app-0.5.0-7"
    p.new.mkdir(parents=True)
    monkeypatch.setattr(install.sys, "executable", str(p.new / "python.exe"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    (tmp_path / "AppData/Microsoft/Windows/Start Menu/Programs/Startup").mkdir(parents=True)
    monkeypatch.setattr(cli, "shortcut", lambda target: (p.did.append(target.parent.name), target.write_text("x"), True)[2])
    monkeypatch.setattr(cli, "launch_overlay", lambda: p.did.append("start"))
    monkeypatch.setattr(cli, "cmd_stop", lambda args: p.did.append("stop"))
    monkeypatch.setattr(config, "running_pid", lambda: None)

    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass
    monkeypatch.setattr(install, "winreg", SimpleNamespace(HKEY_CURRENT_USER=1, REG_SZ=1, REG_DWORD=4, CreateKey=lambda *a: Key(),
                                                           SetValueEx=lambda key, name, _, kind, value: p.keys.update({name: value}),
                                                           DeleteKey=lambda *a: p.keys.clear()))
    monkeypatch.setattr(install.ctypes, "windll", SimpleNamespace(user32=SimpleNamespace(MessageBoxW=lambda *a: p.did.append(a[1]))))
    monkeypatch.setattr(install.subprocess, "Popen", lambda cmd, **how: p.did.append((cmd, how["env"]["TOBY_OLD"]) if "env" in how else cmd[-1]))
    return p


def test_the_first_time_he_asks_who_you_are(box):
    config.CONFIG_FILE.unlink(missing_ok=True)
    assert install.add() == 0
    assert box.did == ["Programs", "setup"]  # no Startup: that's yours to choose
    assert box.keys["InstallLocation"] == str(box.root) and "-m toby.install remove" in box.keys["UninstallString"]


def test_a_new_version_takes_the_place_of_the_old_one(box, monkeypatch):
    config.save(config.load())
    old = box.root / "app-0.4.0-1"
    old.mkdir()
    (old / "python.exe").write_text("x")
    cli._startup_file().write_text("to the old one")
    (box.root / "mine.txt").write_text("not his")
    monkeypatch.setattr(config, "running_pid", lambda: 5)
    assert install.add() == 0
    assert box.did == ["Programs", "stop", "Startup", "start"]
    assert sorted(p.name for p in box.root.iterdir()) == ["app-0.5.0-7", "mine.txt"]


def test_when_something_fails_the_folder_the_shortcut_leads_to_stays(box, monkeypatch):
    """install.cmd takes the new folder away when this says 1."""
    monkeypatch.setattr(install, "_take_over", lambda here: (_ for _ in ()).throw(OSError()))
    assert install.add() == 0
    monkeypatch.setattr(cli, "shortcut", lambda target: False)
    assert install.add() == 1


def test_an_old_one_that_is_still_in_use_stays_whole(box, monkeypatch):
    old = box.root / "app-0.4.0-1"
    old.mkdir()
    (old / "python.exe").write_text("x")
    monkeypatch.setattr(install.Path, "rename", lambda *a: (_ for _ in ()).throw(PermissionError()))
    install._drop_old(box.new)
    assert (old / "python.exe").exists()


def test_removing_him_leaves_what_he_remembers(box):
    config.save(config.load())
    install.add()
    box.did.clear()
    assert install.remove() == 0
    message, (command, folder) = box.did
    assert str(config.HOME) in message and not box.keys and not install._start_menu().exists()
    assert folder == str(box.root) and "%TOBY_OLD%" in command and config.CONFIG_FILE.exists()


def test_toby_from_his_source_folder_is_never_removed(box, monkeypatch):
    monkeypatch.setattr(install.sys, "executable", r"C:\Python312\python.exe")
    assert install.folder() is None and install.add() == install.remove() == 1 and not box.did


@pytest.fixture
def build():
    import importlib.util

    pytest.importorskip("tomllib")  # the build needs Python 3.11 or newer; Toby doesn't
    spec = importlib.util.spec_from_file_location("build", BUILD)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_installer_unpacks_next_to_the_old_one_and_cleans_up_when_it_fails(build, tmp_path):
    """The real install.cmd, in a temporary folder, with a program that says no in the place of Python."""
    import zipfile

    windows = Path(os.environ["SYSTEMROOT"]) / "System32"
    with zipfile.ZipFile(tmp_path / "toby.zip", "w") as packed:
        packed.write(windows / "where.exe", "python.exe")
    (tmp_path / "install.cmd").write_text(build.INSTALL.format(version="0.5.0").replace("rmdir", "echo %TOBY_NEW%>went & rmdir"), "ascii", newline="\r\n")
    (tmp_path / "Programs/Toby/app-0.4.0-1").mkdir(parents=True)
    ran = POPEN(["cmd", "/c", str(tmp_path / "install.cmd")], cwd=tmp_path, env={**os.environ, "LOCALAPPDATA": str(tmp_path)},
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=subprocess.CREATE_NO_WINDOW)
    said, _ = ran.communicate(timeout=60)
    assert ran.returncode == 1 and "older Toby is still there" in said
    assert re.search(r"Programs\\Toby\\app-0\.5\.0-\d+$", (tmp_path / "went").read_text().strip())
    assert [p.name for p in (tmp_path / "Programs/Toby").iterdir()] == ["app-0.4.0-1"]


def test_everything_in_pyproject_goes_in(build):
    names = {re.sub(r"[-_.]+", "-", d.metadata["Name"]).lower() for d in build.needed()}
    assert {"pip", "rich", "groq", "psutil", "keyring", "pydantic", "en-core-web-sm"} <= names and "pytest" not in names
