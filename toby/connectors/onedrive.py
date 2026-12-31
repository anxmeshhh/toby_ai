"""OneDrive through Microsoft Graph: find a file, read it, or save it on this PC. He can't change anything there.

Files can come from others: what these tools return is text from others (trust.py). A saved file gets Windows' own mark
"from the internet", as from a browser, so Windows warns before a program in it runs.
"""

from __future__ import annotations

import contextlib
import re
from pathlib import Path
from urllib.parse import quote

from .. import carry, tidy, tools, verify
from . import Connector, files, oauth, spec
from .microsoft import MICROSOFT, api

READ = "Files.Read"
_RESERVED = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.I)  # Windows takes these for devices


def onedrive_find(query: str) -> str:
    if not query.strip():
        raise tools.ToolError("I need a word from the file's name or text")
    q = quote(query.strip().replace("'", "''"), safe="")
    found = api("onedrive", "GET", f"me/drive/root/search(q='{q}')", {"$top": 15, "$select": "id,name,size,file,folder,lastModifiedDateTime"}).get("value", [])
    return "\n".join(f"id={f['id']} | {'folder' if 'folder' in f else 'file'} | {f['name'][:90]} | changed {f.get('lastModifiedDateTime', '')[:10]}"
                     for f in found) or "nothing found"


def _about(file: str) -> dict:
    if not re.fullmatch(r"[\w!%.-]{5,200}", file.strip(), re.A) or ".." in file:
        raise tools.ToolError(f"'{file}' isn't a OneDrive file. onedrive_find gives the ids")
    about = api("onedrive", "GET", f"me/drive/items/{quote(file.strip(), safe='!%')}")
    if "file" not in about:
        raise tools.ToolError(f"{about.get('name', 'that')} is a folder, not a file")
    return about


def _content(about: dict) -> bytes:
    link = about.get("@microsoft.graph.downloadUrl", "")
    if not link.startswith("https://"):
        raise tools.ToolError(f"Microsoft gives no download for {about['name']}")
    return oauth.fetch("GET", link, raw=True)  # this address works by itself: the sign-in stays with Graph


def onedrive_read(file: str) -> str:
    about = _about(file)
    files.fits(about["name"], int(about.get("size", 0)))
    text = files.text(about["name"], _content(about))
    if text:
        carry.offer("text", text, about["name"], "OneDrive")
    return f"{about['name']}\n\n{text or '(no text)'}"


def _named(a: dict) -> dict:
    """Look the file up before he asks: you say yes to its name."""
    about = _about(a["file"])
    if int(about.get("size", 0)) > oauth.BIGGEST:
        raise tools.ToolError(f"{about['name']} is over {oauth.BIGGEST // 1_000_000} MB, too big for me")
    return {**a, "file": about["id"], "name": about["name"]}


def onedrive_fetch(file: str, name: str = "") -> str:
    about = _about(file)
    if name and about["name"] != name:
        raise tools.ToolError(f"it's called {about['name']} now, so I saved nothing")
    clean = re.sub(r'[\x00-\x1f<>:"/\\|?*]', "_", about["name"]).strip(". ") or "file"
    folder, content = tools.known_folder("downloads") or Path.home() / "Downloads", _content(about)
    path = tidy._free(folder / (f"_{clean}" if _RESERVED.match(clean) else clean), set())
    with path.open("xb") as f:
        f.write(content)
    with contextlib.suppress(OSError):  # a disk that can't keep the mark, like a USB stick
        Path(f"{path}:Zone.Identifier").write_text("[ZoneTransfer]\nZoneId=3\n", "ascii")
    verify.later(lambda: path.is_file() and path.stat().st_size == len(content))
    return f"saved {about['name']} as {path}"


_FILE = {"type": "string", "description": "File id"}
CONNECTOR = Connector(
    "onedrive", "OneDrive", {READ: "find and read your files, and save one on this PC after asking you"},
    {"onedrive_find": spec(onedrive_find, "Find files in the user's OneDrive by name or by what they say. Gives ids.", {"query": {"type": "string"}}, ["query"],
                           "read", lambda a: f"looking for '{a.get('query', '')}' in your OneDrive", READ),
     "onedrive_read": spec(onedrive_read, "Read a file in OneDrive.", {"file": _FILE}, ["file"], "read", lambda a: "reading a file in your OneDrive", READ),
     "onedrive_fetch": {**spec(onedrive_fetch, "Save a file from OneDrive in the user's Downloads.", {"file": _FILE}, ["file"], "sensitive",
                               lambda a: f"save “{a.get('name') or 'a file'}” from OneDrive in your Downloads", READ), "prepare": _named}},
    company=MICROSOFT)
