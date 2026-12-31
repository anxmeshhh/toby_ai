"""One sentence, and everything for the meeting is on the screen.

    "get everything ready for the meeting"       → its page, its files, who's coming, your note about it; the music stops
    "get me ready for the budget review meeting" → that one, by name
    "get ready for class", "… for work"          → the next class in your calendar; your window setup or last project
    "for meetings also open notion"              → from now on, and "for meetings leave the music on"
    "join the meeting"                           → only its page

Every step goes through run_tool, so your permissions count for each. An invitation is written by others: only pages of
known meeting services and Google's own documents are opened from it, and only documents from your folders, never a program.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import buddy, config, focus, meetings, reminders, setups, tools
from .apps import spotify

log = logging.getLogger("toby.get_ready")
FILE = config.HOME / "ready.json"  # {"meeting": {"open": ["notion"], "music": true}}
SOON = dt.timedelta(minutes=15)  # its page opens this long before it starts, not earlier
AHEAD = dt.timedelta(hours=24)
MOST = 2  # files of each kind that are opened; the rest is only named
MEETS = ("meet.google.com", "zoom.us", "teams.microsoft.com", "teams.live.com", "webex.com", "whereby.com")
GOOGLE = ("docs.google.com", "drive.google.com")
PAPERS = {".pdf", ".docx", ".doc", ".pptx", ".ppt", ".xlsx", ".xls", ".csv", ".txt", ".md", ".odt", ".odp", ".ods", ".rtf"}

_KIND = {"meeting": "meeting", "call": "meeting", "standup": "meeting", "interview": "meeting",
         "class": "class", "lecture": "class", "lesson": "class", "work": "work"}
_CLASS = re.compile(r"\b(?:class|lecture|lesson|lab|tutorial|seminar)\b", re.I)
_SMALL = r"(?:(?:the|my|our|a|an|next|this|todays|today's|upcoming) )*"
_THINGS = r"(?:me |us |(?:all |every)(?:the )?(?:thing|things)? ?(?:is )?|all of it |things |my pc |my desk )*"
GET = re.compile(rf"(?:get|make|set|have|prepare|prep) {_THINGS}(?:ready |set up |prepared |set )?for {_SMALL}(?P<what>.+)"
                 r"|(?P<hindi>.+) ke liye (?:sab|sab kuch|sabkuch) (?:ready|taiyar|tayyar|set)(?: (?:kar|karo|kar do|kardo|kar de|kar dena|rakho))?")
JOIN = re.compile(rf"(?:join|open) {_SMALL}(?P<what>.*?) ?(?P<kind>meeting|call|class|lecture)(?: (?:page|link|now))?")
_FOR = r"for (?:my |every |all |the )?(?P<kind>[\w' ]+?),? "
TEACH = re.compile(_FOR + r"(?:(?:also|always) )+open (?P<open>.+)")
UNTEACH = re.compile(_FOR + r"(?:don't|do not|never|no longer) open (?P<open>.+)")
MUSIC = re.compile(_FOR + r"(?:(?P<on>leave the music on|keep the music(?: on)?|don't stop the music)|(?:stop|pause) the music)")
_NOT_NOW = re.compile(r"\b(?:tomorrow|yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday|next week|and|then|also)\b|,")


def _kind(name: str) -> str:
    """"meetings", "a call" → "meeting"; your own word stays as it is."""
    name = re.sub(rf"^{_SMALL}", "", name.strip())
    single = re.sub(r"(?<=[^s])s$|(?<=class)es$", "", name)
    return _KIND.get(name) or _KIND.get(single) or single


def _yours() -> dict[str, dict]:
    return {k: v for k, v in config.cached_json(FILE).items() if isinstance(v, dict)}


def understand(t: str) -> tuple[str, dict] | None:
    """("ready" | "join" | "teach", its arguments) for a request (normalized), or None if it's about something else."""
    t = t.replace("’", "'")
    for pattern, way in ((TEACH, "open"), (UNTEACH, "not"), (MUSIC, "music")):
        if m := pattern.fullmatch(t):
            value = bool(m["on"]) if way == "music" else [w for w in re.split(r",? and |, ", m["open"]) if w]
            return "teach", {"kind": _kind(m["kind"]), way: value}
    if (m := JOIN.fullmatch(t)) and not _NOT_NOW.search(t):
        return "join", {"kind": _KIND[m["kind"]], "name": m["what"].strip()}
    m = GET.fullmatch(t)
    if not m or _NOT_NOW.search(t):
        return None
    what = re.sub(rf"^{_SMALL}", "", (m["what"] or m["hindi"]).strip())
    first, _, last = what.rpartition(" ")
    kind = _KIND.get(last)
    if kind:
        return "ready", {"kind": kind, "name": first}
    return ("ready", {"kind": _kind(what), "name": ""}) if _kind(what) in _yours() else None


def teach(kind: str, **what) -> str:
    """Change what belongs to this kind, and say so. It can be undone."""
    before = _yours()
    mine = {"open": [], "music": False, **before.get(kind, {})}
    if "music" in what:
        mine["music"], said = what["music"], f"for {kind}, I {'leave the music on' if what['music'] else 'stop the music'}"
    elif "not" in what:
        mine["open"] = [n for n in mine["open"] if n not in what["not"]]
        said = f"for {kind}, I don't open {' or '.join(what['not'])}"
    else:
        for name in what["open"]:
            if not tools.way_to(name):
                return f"I can't find {name} on this PC, and I know no website of that name."
        mine["open"] = list(dict.fromkeys([*mine["open"], *what["open"]]))
        said = f"for {kind}, I also open {' and '.join(what['open'])}"

    def put(data: dict) -> None:
        config.write_file(FILE, json.dumps(data, indent=1, ensure_ascii=False))

    put({**before, kind: mine})
    buddy.record(said, lambda: put(before), allowed="you")
    return f"Okay, {said} from now on."


# ---- the meeting -------------------------------------------------------------------------

def _host(url: str, hosts: tuple) -> bool:
    try:
        parts = urlsplit(url)
        name = parts.hostname or ""
        return parts.scheme == "https" and not parts.username and parts.port in (None, 443) and any(name == h or name.endswith("." + h) for h in hosts)
    except ValueError:
        return False


def link(event: dict) -> str:
    """The page of this meeting, if it's one of a service that is known."""
    ways = [e.get("uri", "") for e in (event.get("conferenceData") or {}).get("entryPoints", []) if e.get("entryPointType") == "video"]
    text = f"{event.get('location') or ''} {event.get('description') or ''}"
    ways = [event.get("hangoutLink") or "", *ways, *re.findall(r"https://[^\s<>\"')]+", text)]
    return next((url for url in ways if _host(url, MEETS)), "")


def _find(kind: str, name: str, cfg: dict) -> tuple[dict | None, str]:
    """(the event, "") or (None, why not). ToolError with a question when it could be more than one."""
    from .connectors import calendar

    if "calendar_agenda" not in tools.TOOLS:
        return None, "I can't see your calendar: connect Google Calendar on the Connections page"
    if not tools.may_alone("calendar_agenda", cfg):
        return None, "your calendar isn't on Auto in Permissions, so I didn't look"
    now = dt.datetime.now()
    try:
        events = [(calendar._times(e), e) for e in calendar._events(now, now + AHEAD)]
    except (tools.ToolError, OSError) as exc:
        log.info("no calendar: %s", exc)
        return None, "I couldn't reach your calendar"
    events = [(start, end, e) for (start, end, all_day), e in events if not all_day]
    words = set(re.findall(r"\w+", name.lower()))
    if words:
        events = [x for x in events if words <= set(re.findall(r"\w+", str(x[2].get("summary", "")).lower()))]
    elif kind == "class":
        events = [x for x in events if _CLASS.search(str(x[2].get("summary", "")))]
    coming = [x for x in events if x[0] > now - SOON] or events
    if not coming:
        return None, f"I see no {f'{name} ' if name else ''}{kind} in your calendar for the next 24 hours"
    same = [e for start, _, e in coming if start == coming[0][0]]
    if len(same) > 1:
        raise tools.ToolError(f"which one: {' or '.join(str(e.get('summary') or 'the one without a name')[:60] for e in same[:3])}?")
    return coming[0][2], ""


def _words(title: str, names: str = "") -> set[str]:
    """What it's about: without the usual words, and without who comes."""
    return set(re.findall(r"[^\W_]{3,}", title.lower())) - meetings.DULL - {"the", "and", "for", "call", "class", "our"} - set(re.findall(r"\w+", names.lower()))


def _papers(words: set[str]) -> list[Path]:
    """Your documents with all of these words in their name, the newest first."""
    found, end = {}, time.monotonic() + 3
    for root in filter(None, map(tools.known_folder, ("desktop", "documents", "downloads"))) if words else ():
        for folder, dirs, files in os.walk(root):
            dirs[:] = tools._keep_dirs(dirs) if len(Path(folder).relative_to(root).parts) < 2 else []
            for name in files:
                path = Path(folder, name)
                if path.suffix.lower() in PAPERS and not name.startswith("~$") and words <= set(re.findall(r"[^\W_]{3,}", path.stem.lower())):
                    try:
                        found[path] = path.stat().st_mtime
                    except OSError:
                        continue
            if time.monotonic() > end:
                break
    return sorted(found, key=found.get, reverse=True)


def _note(words: set[str]) -> str:
    """The newest note with all of these words in it."""
    hits = [n for n in tools._notes() if words and words <= set(re.findall(r"[^\W_]{3,}", n.lower()))]
    return " ".join(re.sub(r"^- [\d-]+ [\d:]+ ", "", hits[-1]).split())[:160] if hits else ""


def look(kind: str, name: str, cfg: dict) -> dict:
    """What belongs to it. Opens nothing. {"title", "start", "who", "mails", "link", "pages", "files", "note", "why"}"""
    event, why = _find(kind, name, cfg)
    title = str((event or {}).get("summary") or name)[:80]
    guests = [g for g in (event or {}).get("attendees", []) if not g.get("self") and not g.get("resource")]
    words = _words(title, " ".join(str(g.get("displayName") or "") for g in guests))
    out = {"title": title, "why": why, "start": None, "who": [], "mails": [], "link": "", "pages": [],
           "files": _papers(words) if tools.may_alone("find_files", cfg) else [], "note": _note(words)}
    if event:
        from .connectors import calendar

        out |= {"start": calendar._times(event)[0], "link": link(event), "mails": meetings._mails(guests[:2]),
                "who": [str(g.get("displayName") or g.get("email", "someone"))[:40] for g in guests],
                "pages": [(str(a.get("title") or "a document")[:60], a["fileUrl"]) for a in event.get("attachments", [])
                          if _host(a.get("fileUrl", ""), GOOGLE)]}
    return out


def _list(names: list[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def about(found: dict) -> str:
    """When, with whom and what you last wrote each other, in a sentence or three."""
    if not found["start"]:
        return found["why"][:1].upper() + found["why"][1:] + "."
    start, now = found["start"], dt.datetime.now()
    when = "started" if start <= now else "starts"
    day = " tomorrow" if start.date() > now.date() else ""
    who = found["who"]
    people = f", with {_list(who[:4] + [f'{len(who) - 4} more'] * (len(who) > 4))}" if who else ""
    said = [f"{found['title'] or 'Your meeting'} {when}{day} at {reminders.clock(start.timestamp())}{people}."]
    if found["mails"]:
        said.append(f"Your last mails: {'; '.join(found['mails'])}.")
    return " ".join(said)


# ---- getting ready -----------------------------------------------------------------------

def run(kind: str, name: str, cfg: dict, run_tool) -> str:
    """Do it, and say what is on the screen now and what isn't. The meeting's page comes last, so it's in front."""
    mine = {"open": [], "music": False, **_yours().get(kind, {})}
    opened, failed, said = [], [], []

    def step(label: str, tool: str, args: dict) -> bool:
        result = run_tool(tool, args)
        fine = not result.startswith("error")
        (opened if fine else failed).append(label if fine else f"{label} ({result.removeprefix('error: ').splitlines()[0].rstrip('.')})")
        return fine

    found = None
    if kind in ("meeting", "class"):
        found = look(kind, name, cfg)
        said.append(about(found))
    away = focus.put_away(focus.usual(), lambda: True) if tools.may_alone("focus", cfg) else []
    win = None if mine["music"] else spotify.window()
    paused = bool(win and spotify.playing(win)) and not run_tool("media_keys", {"action": "pause"}).startswith("error")
    if kind == "work":
        folder = tools.last_project()
        if "work" in setups.saved():
            step("your work windows", "window_setup", {"action": "restore", "name": "work"})
        elif folder:
            step(f"your project {folder.name}", "vscode_open", {"target": str(folder)})
    for other in mine["open"]:
        way = tools.way_to(other)
        step(other, "open_web" if way and way[1] == "web" else "open_app", {"url": other} if way and way[1] == "web" else {"name": other})
    if found:
        for path in found["files"][:MOST]:
            step(path.name, "open_path", {"path": str(path)})
        for title, url in found["pages"][:MOST]:
            step(title, "open_web", {"url": url})
        early = found["start"] and found["start"] - dt.datetime.now() > SOON
        if found["link"] and not early:
            step("the meeting's page", "open_web", {"url": found["link"]})
    if opened:
        said.append(f"Opening {_list(opened)}.")
    if paused or away:
        said.append(f"I {_list([*(['paused the music'] if paused else []), *([f'put {_list(away)} away'] if away else [])])}.")
    if failed:
        said.append(f"This didn't open: {'; '.join(failed)}.")
    if found:
        more = [p.name for p in found["files"][MOST:]] + [t for t, _ in found["pages"][MOST:]]
        if more:
            said.append(f"Also there: {', '.join(more[:3])}.")
        if found["note"]:
            said.append(f"Your note: {found['note']}")
        if found["link"] and early:
            said.append("It's too early for its page. Say \"join the meeting\" when it starts.")
        elif found["start"] and not found["link"]:
            said.append("There is no meeting link that I know in the invitation.")
    if not (opened or failed or paused or away) and not found:
        said.append(f"I don't know yet what belongs to {kind}. Say it like \"for {kind} also open spotify\".")
    return " ".join(said)


def join(kind: str, name: str, cfg: dict, run_tool) -> str:
    event, why = _find(kind, name, cfg)
    if not event:
        return f"{why[:1].upper()}{why[1:]}."
    title = str(event.get("summary") or "your meeting")[:80]
    if not link(event):
        return f"There is no meeting link that I know in the invitation of {title}."
    result = run_tool("open_web", {"url": link(event)})
    return f"I couldn't open its page: {result.removeprefix('error: ')}" if result.startswith("error") else f"Opening the page of {title}."


@tools.tool("Everything about the user's next meeting or class, or one by name: when, who comes, its link, files and notes, and your last "
            "mails with them. To get the user ready: open what it names, and pause the music.",
            {"kind": {"type": "string", "enum": ["meeting", "class"]}, "name": {"type": "string", "description": "Words of its title; default: the next one"}},
            describe=lambda a: "looking what belongs to the meeting", risk="read")
def meeting_info(kind: str = "meeting", name: str = "") -> str:
    found = look(kind, name, config.load())
    lines = [about(found), f"link: {found['link']}" if found["link"] else "",
             *(f"file: {p}" for p in found["files"][:4]), *(f"document: {t}: {u}" for t, u in found["pages"][:4]),
             f"the user's note: {found['note']}" if found["note"] else ""]
    return "\n".join(filter(None, lines))
