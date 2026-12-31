"""New versions. Off until you switch "Updates" on in /settings: then Toby looks at GitHub once a day and says when there is one.

    "update Toby"     → he looks, asks, gets it, and installs it; he's gone for a minute and comes back by himself

He never gets or installs anything without your yes at the PC. GitHub only sees that somebody asked for the newest version.
Only the installed Toby can do it (install.py); one that runs from its source folder just tells you.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
import shutil
from typing import NamedTuple
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from . import __version__, buddy, cli, config, install, private, tasks

log = logging.getLogger("toby.updates")
NEWEST = "https://api.github.com/repos/anxmeshhh/toby_ai/releases/latest"
FILES = "https://github.com/anxmeshhh/toby_ai/releases/download/"
BIGGEST = 1_000_000_000  # bytes
ROOM = 2_000_000_000  # for the file and what it unpacks
FOLDER = config.HOME / "update"
_looked = ""  # the day of the last look that worked: without internet he tries again an hour later
ASK = re.compile(r"(?:please )?(?:update (?:toby|yourself)|(?:get|install) the (?:new version|update) of toby|(?:get|install) the new toby|(?:check|look) for (?:updates?|a new version)"
                 r"|(?:is there an?|are there any) (?:update|updates|new version)(?: of toby)?)(?: now)?(?: please)?")


class New(NamedTuple):
    version: str
    url: str
    size: int
    sha256: str


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(n) for n in version.split("."))


def newest() -> New | None:
    """The version after this one. None when this is the newest. OSError or ValueError when GitHub can't say."""
    try:
        with private.out("a look for a new Toby"), urlopen(Request(NEWEST, headers={"User-Agent": "Toby"}), timeout=20) as answer:
            said = json.loads(answer.read(1_000_000))
    except HTTPError as exc:
        if exc.code == 404:  # nothing was published yet
            return None
        raise
    try:
        version = re.fullmatch(r"v?(\d{1,4}(?:\.\d{1,4}){1,3})", said["tag_name"])[1]
        if _number(version) <= _number(__version__):
            return None
        file = next(a for a in said["assets"] if a["name"] == f"Toby-Setup-{version}.exe")
        sha = re.fullmatch(r"sha256:([0-9a-f]{64})", file["digest"])[1]
        if not file["browser_download_url"].startswith(FILES) or not 0 < file["size"] <= BIGGEST:
            raise ValueError
        return New(version, file["browser_download_url"], file["size"], sha)
    except (KeyError, TypeError, StopIteration, ValueError):
        raise ValueError("that release has no installer I trust") from None


def look(cfg: dict) -> None:
    """Now and then, on the thread that looks ahead (ahead.py), only when it's on."""
    global _looked
    today = f"{dt.date.today()}"
    if _looked == today:
        return
    new = newest()
    _looked = today
    if not new:
        shutil.rmtree(FOLDER, ignore_errors=True)  # the installer of last time
    if new and cfg.get("update_told") != new.version:
        cfg["update_told"] = new.version
        config.save(cfg)
        buddy.notify(f"There's a new Toby, {new.version}. Say \"update Toby\" when it suits you.", "update", asked=True, quiet=True)


def _get(new: New):
    """The installer, only when it's exactly the file GitHub named."""
    shutil.rmtree(FOLDER, ignore_errors=True)
    FOLDER.mkdir(parents=True)
    if shutil.disk_usage(FOLDER).free < ROOM:
        raise OSError("there isn't enough room on the disk")
    path, seen, size = FOLDER / f"Toby-Setup-{new.version}.exe", hashlib.sha256(), 0
    part = path.with_suffix(".part")
    with private.out("the new Toby"), urlopen(new.url, timeout=60) as answer, part.open("wb") as file:
        while size <= new.size and (block := answer.read(1 << 18)):
            size += len(block)
            seen.update(block)
            file.write(block)
    if size != new.size or seen.hexdigest() != new.sha256:
        part.unlink()
        raise OSError("the file didn't arrive as it should")
    return part.replace(path)


def run(cfg: dict, confirm) -> str:
    """"Update Toby". confirm(question): your yes."""
    task = tasks.current()
    if task and task.afar:
        return "I only update when you ask me at the PC."
    if private.quiet():
        return private.NO
    if not cfg.get("updates"):
        return "Updates are off, so I don't look for any. You can switch them on in /settings."
    try:
        new = newest()
    except (OSError, ValueError) as exc:
        log.info("no look for a new version: %s", type(exc).__name__)
        return "I couldn't find out whether there's a new version. Try again later."
    if not new:
        return f"You have the newest Toby, {__version__}."
    if not install.folder():
        return f"There's a new Toby, {new.version}. This one runs from his source folder, so get it there with git pull."
    if not confirm(f"Toby wants to: get Toby {new.version} ({new.size / 1e6:.0f} MB) from GitHub and install it. I'm gone for a few minutes then, "
                   "and what I'm doing stops. Allow?"):
        return "Okay, I won't."
    if task and task.cancelled.is_set():
        return "Okay, I changed nothing."
    try:
        path = _get(new)
        cli.detached([str(path)])
    except OSError as exc:
        log.info("no update: %s", exc)
        return "The update didn't work, so nothing changed. Try again later."
    return f"Toby {new.version} is being installed. I'll be back in a few minutes."
