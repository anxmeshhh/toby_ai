"""Google Drive, Docs and Sheets through their official APIs, with the Google app you made for Gmail.

Two permissions: read all your files, and work with the files Toby made himself. So he can't change or share anything else,
even if something talked him into it. Files can come from others: what these tools return is text from others (trust.py).
"""

from __future__ import annotations

import csv
import io
import json
import re
import uuid

from .. import carry, office, tools, verify
from . import Connector, files, google, oauth, saying, spec

READ = "https://www.googleapis.com/auth/drive.readonly"
OWN = "https://www.googleapis.com/auth/drive.file"
FILES = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
DOCS = "https://docs.googleapis.com/v1/documents"
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
DOC, SHEET, SLIDES, FOLDER = (f"application/vnd.google-apps.{k}" for k in ("document", "spreadsheet", "presentation", "folder"))
KINDS = {DOC: "Google Doc", SHEET: "Google Sheet", SLIDES: "Google Slides", FOLDER: "folder"}
ROLES = {"reader": "read", "commenter": "comment on", "writer": "edit"}


def _api(method: str, url: str, params: dict | None = None, body=None, **more):
    return google.api("drive", method, url, params, body, **more)


def _id(file: str) -> str:
    """The id of a file, from its id or its web address."""
    m = re.search(r"/d/([\w-]{15,})|[?&]id=([\w-]{15,})|^([\w-]{15,})$", file.strip(), re.A)
    if not m:
        raise tools.ToolError(f"'{file}' isn't a Drive file. drive_find gives the ids")
    return m[1] or m[2] or m[3]


def _about(file: str) -> dict:
    return _api("GET", f"{FILES}/{_id(file)}", {"fields": "id,name,mimeType,size,trashed,isAppAuthorized,webViewLink"})


def drive_find(query: str = "") -> str:
    q = query.strip().replace("\\", "\\\\").replace("'", "\\'")
    params = {"q": "trashed = false" + (f" and (name contains '{q}' or fullText contains '{q}')" if q else ""), "pageSize": 15,
              "fields": "files(id,name,mimeType,modifiedTime,owners(displayName),ownedByMe)"}
    if not q:  # Google sorts a search in the text by itself, best first
        params["orderBy"] = "modifiedTime desc"
    out = []
    for f in _api("GET", FILES, params).get("files", []):
        whose = "" if f.get("ownedByMe", True) else f" | from {(f.get('owners') or [{}])[0].get('displayName', 'someone else')}"
        out.append(f"id={f['id']} | {KINDS.get(f['mimeType'], 'file')} | {f['name'][:90]} | changed {f.get('modifiedTime', '')[:10]}{whose}")
    return "\n".join(out) or "nothing found"


def _words(about: dict) -> str:
    """All the text in it. Of a sheet: its first page, as CSV."""
    kind, url = about["mimeType"], f"{FILES}/{about['id']}"
    if kind in (DOC, SHEET, SLIDES):
        return _api("GET", f"{url}/export", {"mimeType": "text/csv" if kind == SHEET else "text/plain"}, raw=True).decode("utf-8-sig", "replace").strip()
    if kind.startswith("application/vnd.google-apps."):
        raise tools.ToolError(f"{about['name']} is a {KINDS.get(kind, 'kind of file without text')}. I can only read files")
    files.fits(about["name"], int(about.get("size", 0)))
    return files.text(about["name"], _api("GET", url, {"alt": "media"}, raw=True))


def drive_read(file: str) -> str:
    about = _about(file)
    text, where = _words(about), "Google Drive"
    if text and about["mimeType"] == SHEET:
        carry.offer("table", [r for r in csv.reader(io.StringIO(text)) if any(r)], about["name"], where)
    elif text:
        carry.offer("text", text, about["name"], where)
    return f"{about['name']}, a {KINDS.get(about['mimeType'], 'file')}\n\n{text or '(no text)'}"


def _cells(text: str) -> list[list[str | int | float]]:
    """The rows of a text as a sheet gets them: a number as a number, the rest as words. Never a formula: it could send your data somewhere."""
    rows = [[(float(c.replace(",", "")) if "." in c else int(c.replace(",", ""))) if office._NUMBER.fullmatch(c) else c for c in row]
            for row in office._rows(office.as_it_is(text))]
    if not rows:
        raise tools.ToolError("a sheet needs rows: one line for each, with commas between the cells")
    return rows


def _still_there(file: str) -> bool:
    try:
        return not _about(file).get("trashed")
    except oauth.ApiError as exc:
        if exc.status == 404:
            return False
        raise  # e.g. offline: can't tell


def drive_make(kind: str, name: str, text: str) -> str:
    # both in one request, so there is never an empty file left behind
    if kind == "sheet":
        cells = [{"values": [{"userEnteredValue": {"stringValue" if isinstance(c, str) else "numberValue": c}} for c in row]} for row in _cells(text)]
        made = _api("POST", SHEETS, body={"properties": {"title": name}, "sheets": [{"data": [{"startRow": 0, "startColumn": 0, "rowData": cells}]}]})
        file, link = made.get("spreadsheetId"), made.get("spreadsheetUrl", "")
    else:
        edge = uuid.uuid4().hex
        about = json.dumps({"name": name, "mimeType": DOC})
        body = (f"--{edge}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{about}\r\n--{edge}\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n"
                f"{text}\r\n--{edge}--").encode()
        made = _api("POST", UPLOAD, {"uploadType": "multipart", "fields": "id,webViewLink"}, body, kind=f"multipart/related; boundary={edge}")
        file, link = made.get("id"), made.get("webViewLink", "")
    if file:
        verify.later(lambda: _still_there(file))
    return f"made the Google {kind} \"{name}\" (id={file}): {link}"


def _mine(a: dict) -> dict:
    """Look the file up before he asks: you say yes to its name, and only for one he made himself."""
    about = _about(a["file"])
    if not about.get("isAppAuthorized"):
        raise tools.ToolError(f"I can only change or share files I made myself, and {about['name']} isn't one. The user can do it in Drive"
                              f"{': ' + about['webViewLink'] if about.get('webViewLink') else ''}")
    return {**a, "file": about["id"], "name": about["name"], "kind": KINDS.get(about["mimeType"], "file")}


def drive_add(file: str, text: str, name: str = "", kind: str = "") -> str:
    if kind == KINDS[SHEET]:
        rows = _cells(text)
        got = _api("POST", f"{SHEETS}/{file}/values/A1:append", {"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"}, {"values": rows})
        added = got.get("updates", {}).get("updatedRange", "")
        if added:
            verify.later(lambda: len(_api("GET", f"{SHEETS}/{file}/values/{added.replace('/', '%2F').replace(' ', '%20')}").get("values", [])) == len(rows))
        return f"added {len(rows)} row{'s' * (len(rows) != 1)} to {name}"
    if kind != KINDS[DOC] or not text.strip():
        raise tools.ToolError(f"I can only add text to a Google Doc or a Google Sheet{'' if text.strip() else ', and there is no text'}")
    _api("POST", f"{DOCS}/{file}:batchUpdate", body={"requests": [{"insertText": {"text": f"\n{text}", "endOfSegmentLocation": {}}}]})
    end = " ".join(text.split())[-60:]
    verify.later(lambda: end in " ".join(_words({"id": file, "mimeType": DOC, "name": name}).split()))
    return f"added to the end of {name}"


def drive_share(file: str, to: str, role: str = "reader", name: str = "", kind: str = "") -> str:
    to = to.strip()
    if not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", to):
        raise tools.ToolError(f"'{to}' isn't one email address; ask the user for it")
    made = _api("POST", f"{FILES}/{file}/permissions", {"sendNotificationEmail": "true", "fields": "id"}, {"type": "user", "role": role, "emailAddress": to})
    if made.get("id"):
        verify.later(lambda: any(p.get("id") == made["id"] and p.get("role") == role
                                 for p in _api("GET", f"{FILES}/{file}/permissions", {"fields": "permissions(id,role)"}).get("permissions", [])))
    return f"shared {name} with {to}, who can {ROLES[role]} it now and got a mail about it"


_TEXT = {"type": "string"}
_FILE = {**_TEXT, "description": "File id"}
_ROWS = {**_TEXT, "description": "For a sheet: one line per row, commas between cells"}
CONNECTOR = Connector(
    "drive", "Google Drive", {READ: "find and read your files", OWN: "make documents and sheets, and add to or share those, after asking you"},
    {"drive_find": spec(drive_find, "Find files in the user's Google Drive by name or by what they say. Gives ids.",
                        {"query": {**_TEXT, "description": "Words; default: the newest files"}}, [], "read",
                        lambda a: f"looking for '{a['query']}' in your Drive" if a.get("query") else "looking at your Drive", READ),
     "drive_read": spec(drive_read, "Read a Google Doc, Sheet or other file in Drive.", {"file": _FILE}, ["file"], "read",
                        lambda a: "reading a file in your Drive", READ),
     "drive_make": spec(drive_make, "Make a new Google Doc or Google Sheet. For a file on this PC use desktop_doc.",
                        {"kind": {**_TEXT, "enum": ["doc", "sheet"]}, "name": _TEXT, "text": _ROWS}, ["kind", "name", "text"], "sensitive",
                        lambda a: f"make the Google {a.get('kind', 'doc')} \"{a.get('name', '')}\" in your Drive{saying(a.get('text'))}", OWN),
     "drive_add": {**spec(drive_add, "Add text or rows to the end of a Google Doc or Sheet that Toby made.", {"file": _FILE, "text": _ROWS}, ["file", "text"],
                          "sensitive", lambda a: f"add to “{a.get('name') or 'a file'}” in your Drive{saying(a.get('text'))}", OWN), "prepare": _mine},
     "drive_share": {**spec(drive_share, "Share a file in Drive that Toby made with one person.",
                            {"file": _FILE, "to": {**_TEXT, "description": "Email address"}, "role": {**_TEXT, "enum": list(ROLES)}}, ["file", "to"], "sensitive",
                            lambda a: f"share “{a.get('name') or 'a file'}” with {a.get('to', '')}, who can then {ROLES.get(a.get('role') or 'reader', 'read')} it, "
                            "and Google mails them", OWN), "prepare": _mine}},
    company=google.GOOGLE)
