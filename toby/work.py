"""Work mode: "let's work on my-app", and Toby sits next to you.

    "let's work on my-app"        → opens the project in VS Code, Claude Code and your music, puts the apps that distract
                                    you away, says where you stopped last time and asks for today's goal
    "we decided to use SQLite"    → noted. "Let's go with the blue one" is noted too, and answered as usual
    "block discord", "allow discord"   what distracts you: kept away, or not any more
    "where were we?"              → the goal and what you decided
    "stop working"                → what we did, what we decided, and what's next: that's where the next time starts

All of this is plain patterns, without the AI. What you ask meanwhile goes the normal way, only with the goal and the
decisions added (for_prompt), so the AI thinks along. Toby never speaks up from here: buddy.py does, and while you
work it keeps suggestions for when you come back from a break. "Claude is finished" comes at your next pause.

Kept in work.json on this PC: per project the last sessions, with the goal, what was done, decided and next.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import shutil
import subprocess
import textwrap
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import buddy, chat, coding, config, focus, polite, private, tasks, tools, winapi
from .apps import spotify
from .tools import ToolError

log = logging.getLogger("toby.work")
WORK_FILE = config.HOME / "work.json"  # {folder: [sessions, oldest first]}
KEEP = 20  # sessions per project
MOST = 5  # things of each kind named in a summary
MUSIC_WAIT, SETTLE = 15, 3  # seconds for Spotify's window, and until it listens to the play key
BREAK, BACK = 180, 90  # this many seconds away is a break; for so many after it, Toby may speak up


@dataclass
class Session:
    folder: str
    started: float = field(default_factory=time.time)
    ended: float = 0.0
    goal: str = ""
    did: list[str] = field(default_factory=list)
    decided: list[str] = field(default_factory=list)
    next: str = ""

    @property
    def name(self) -> str:
        return Path(self.folder).name


_session: Session | None = None
_block: list[str] = []  # apps and sites kept away
# Toby just asked: ("goal" or "next", about which session, the goal he offered, when)
_waiting: tuple[str, Session, str, float] | None = None
ANSWER_WITHIN = 600  # seconds
_away, _back = 0.0, 0.0  # seconds without a key at the last look; when you came back from a break


def current() -> Session | None:
    return _session


# ---- what is kept ------------------------------------------------------------------------

def _all() -> dict[str, list]:
    return {k: v for k, v in config.cached_json(WORK_FILE).items() if isinstance(v, list)}


def _save(s: Session) -> None:
    if private.quiet():
        return
    data = _all()
    before = [x for x in data.get(s.folder, []) if x.get("started") != s.started]
    config.write_file(WORK_FILE, json.dumps({**data, s.folder: [*before, asdict(s)][-KEEP:]}, indent=1, ensure_ascii=False))


def _last(folder: str) -> dict:
    return next(iter(_all().get(folder, [])[-1:]), {})


# ---- which project -------------------------------------------------------------------------

def _squash(name: str) -> str:
    return re.sub(r"[\W_]+", "", name.lower())


def _repos() -> list[Path]:
    """Your git projects, up to 2 levels into Desktop, Documents and home."""
    found, deadline = [], time.time() + 4
    for root in (tools.known_folder("desktop"), tools.known_folder("documents"), Path.home()):
        for dirpath, dirs, _ in os.walk(root):
            if time.time() > deadline:
                break
            if ".git" in dirs:
                found.append(Path(dirpath))
                dirs[:] = []
            dirs[:] = tools._keep_dirs(dirs) if len(Path(dirpath).relative_to(root).parts) < 2 else []
    return list(dict.fromkeys(found))


def sessions(day: dt.date) -> list[Session]:
    """Your work sessions that started that day, oldest first."""
    known = Session.__dataclass_fields__
    found = [Session(**{k: v for k, v in s.items() if k in known}) for kept in _all().values() for s in kept if s.get("folder")]
    return sorted((s for s in found if dt.date.fromtimestamp(s.started) == day), key=lambda s: s.started)


def on_day(day: dt.date) -> list[Path]:
    """The projects you worked on that day, the one with the most work first: by your work sessions, and by what git noted there."""
    def that_day(at: float) -> bool:
        return dt.date.fromtimestamp(at) == day

    seen: dict[Path, int] = {}
    for folder, sessions in _all().items():
        if n := sum(that_day(s.get("started") or 0) for s in sessions):
            seen[Path(folder)] = n
    for folder in _repos():
        for notes in (folder / ".git/logs/HEAD", *folder.glob(".git/worktrees/*/logs/HEAD")):
            try:
                times = re.findall(r"> (\d+) [+-]\d{4}\t", notes.read_text("utf-8", "ignore"))
            except OSError:
                continue
            if n := sum(that_day(int(at)) for at in times):
                seen[folder] = seen.get(folder, 0) + n
    return sorted((f for f in seen if f.is_dir()), key=lambda f: -seen[f])


def find(name: str) -> Path | None:
    """The project you mean: its folder's whole name, or how it starts ("app" for "app_web"), those you worked on first."""
    if not name:
        return tools.last_project()
    folder, short = tools._find_project(name), re.sub(r"^(?:my|the|our) ", "", name)
    if not folder and short != name:  # "my app" may be the folder my_app, or app
        folder = tools._find_project(short)
    wanted = _squash(re.sub(r" (project|folder|repo)$", "", short))
    if folder or not wanted:
        return folder
    known = [Path(f) for f in _all() if Path(f).is_dir()] + [p for p in [tools.last_project()] if p]
    for places in (lambda: known, _repos):
        hits = list(dict.fromkeys(p for p in places() if _squash(p.name).startswith(wanted)))
        if len(hits) > 1:
            raise ToolError(f"which one do you mean: {' or '.join(p.name for p in hits[:MOST])}?")
        if hits:
            return hits[0]
    return None


# ---- starting --------------------------------------------------------------------------------

def _worked(result: str) -> bool:
    return not result.startswith(("error", tasks.CHANGED))


def _music(run_tool) -> bool | None:
    """Whether your music plays now. None: no Spotify on this PC.
    shortcut: if something else plays, like a video, the play key may pause that instead"""
    win = spotify.window()
    if win and spotify.playing(win):
        return True
    if not win:
        if not tools.find_app("spotify", min_score=85):
            return None
        if not _worked(run_tool("open_app", {"name": "spotify"})):
            return False
        end, task = time.time() + MUSIC_WAIT, tasks.current()
        while not (win := spotify.window()):
            if time.time() > end or task and task.cancelled.is_set():
                return False
            time.sleep(0.5)
        time.sleep(SETTLE)
        if spotify.playing(win):
            return True
    return _worked(run_tool("media_keys", {"action": "play_pause"})) and bool(spotify.playing(win))


def _and(names: list[str]) -> str:
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def start(name: str, run_tool, folder: Path) -> str:
    global _session, _block, _waiting, _away, _back
    last = _last(str(folder))
    ready, missed = [], []

    def note(what: str, ok: bool | None) -> None:
        if ok is not None:
            (ready if ok else missed).append(what)

    open_already = bool(coding.claude_windows())  # which project that one is in, its window doesn't say
    note("your music", _music(run_tool))  # first, so your project ends up in front
    if shutil.which("claude"):
        note("Claude Code" + " (it was open already)" * open_already,
             open_already or _worked(run_tool("open_claude", {"folder": str(folder)})))
    note("VS Code", _worked(run_tool("vscode_open", {"target": str(folder)})))
    task = tasks.current()
    if task and task.cancelled.is_set():
        return "Cancelled."
    _session, _block, _away, _back = Session(str(folder)), focus.usual(), 0.0, 0.0
    buddy.at_break = at_break
    chat.close()
    _save(_session)
    threading.Thread(target=_loop, args=(_session,), daemon=True, name="toby-work").start()

    said = f"Let's work on {folder.name}." + (f" Ready: {_and(ready)}." if ready else "")
    said += f" I couldn't get {_and(missed)} going." if missed else ""
    said += (f" I keep {_and(_block)} away. Say \"allow {_block[0]}\" if you need it." if _block else
             " If something distracts you, say \"block Discord\".")
    if last.get("decided"):
        said += f" Last time we decided: {'; '.join(last['decided'][-MOST:])}."
    offered = last.get("next") or ""
    _waiting = "goal", _session, offered, time.time()
    return f"{said} Last time you said this comes next: {offered}. Is that today's goal?" if offered else \
        f"{said} What's today's goal?"


# ---- while you work --------------------------------------------------------------------------

def _loop(session: Session) -> None:
    while session is _session:
        try:
            tick()
        except Exception:
            log.exception("work mode's look failed")
        time.sleep(focus.EVERY)


def tick() -> None:
    """One look: put what distracts you away, and notice when you come back from a break."""
    global _away, _back
    focus.put_away(_block, lambda: bool(_session))
    was, _away = _away, winapi.idle_seconds()
    if was >= BREAK > _away:
        _back = time.time()


def at_break() -> bool:
    """You just came back from a break: the one time in work mode when Toby may bring up something himself."""
    return time.time() - _back < BACK


def for_prompt() -> str:
    """For the AI, with every request while you work."""
    s = _session
    if not s:
        return ""
    return (f"\nThey are working on the project {s.name} now, with you next to them." + (f" Today's goal: {s.goal}." if s.goal else "")
            + (f" Decided so far: {'; '.join(s.decided[-10:])}." if s.decided else "")
            + " Think along: if what they say goes against the goal or a decision, tell them in a few words.")


def _decide(s: Session, what: str) -> None:
    if what in s.decided:
        return
    s.decided.append(what)
    _save(s)

    def back() -> None:
        s.decided.remove(what)
        _save(s)

    buddy.record(f"noting your decision: {what}", back, tool="work")


# ---- the end -----------------------------------------------------------------------------------

def _done(s: Session) -> list[str]:
    """What happened: your commits, or else what Claude finished."""
    try:
        since = dt.datetime.fromtimestamp(s.started).astimezone().isoformat(timespec="seconds")
        commits = coding._git(s.folder, "log", f"--since={since}", "--format=%s", "-n", "50").splitlines()
    except (ToolError, OSError, subprocess.TimeoutExpired):  # no git project
        commits = []
    return commits[::-1] or [textwrap.shorten(said, 100, placeholder="…") for when, said in coding.finished if when >= s.started]


def _named(things: list[str]) -> str:
    more = f"; and {len(things) - MOST} more" if len(things) > MOST else ""
    return "; ".join(t.rstrip(" .") for t in things[-MOST:]) + more


def stop() -> str:
    global _session, _waiting
    s, _session = _session, None
    buddy.at_break = None
    s.ended, s.did = time.time(), _done(s)
    _save(s)
    _waiting = "next", s, "", time.time()
    return (f"We worked {tools._dur(s.ended - s.started)} on {s.name}." + (f" The goal was: {s.goal}." if s.goal else "")
            + (f" Done: {_named(s.did)}." if s.did else " I saw no new commits.")
            + (f" We decided: {_named(s.decided)}." if s.decided else "")
            + " What's next? I'll start with that next time.")


# ---- your words, without the AI ------------------------------------------------------------------

_SO = r"(?:(?:ok|okay|so|and|then|right|alright|great|no|actually),? )*"
START = re.compile(rf"{_SO}(?:(?:let'?s|let us|time to|start) (?:(?:start|get to|get|go) )?(?:to )?work(?:ing)?(?: (?:on|in) (?P<a>.+))?"
                   r"|(?:i want to|i need to|we should|i'?m ready to) (?:start )?work(?:ing)? on (?P<c>.+))|(?:(?:start|begin) )?(?P<mode>work mode)(?: (?:on|for|in) (?P<b>.+))?")
END = re.compile(rf"{_SO}(?:let'?s )?(?:(?:stop|end|finish|quit|exit|leave) (?:the |this )?work(?:ing)?(?: mode| session)?"
                 r"|(?:that'?s (?:it|all|enough)|(?:(?:i'?m|we'?re|i am|we are) )?done) (?:for (?:today|now)|with work|working))")
DECIDED = re.compile(rf"{_SO}(?:(?:we|i)(?:'ve| have)? (?:just )?decided(?: (?:that|on|to))?|(?:our |my |the )?decision(?: is)? ?[:,-]?) (?P<what>.+)")
GOES_WITH = re.compile(rf"{_SO}(?:let'?s|we'?ll|we will|i'?ll|i will) (?P<what>(?:go with|stick (?:with|to)) .+)")
GOAL = re.compile(rf"{_SO}(?:(?:today'?s|the|my|our|new|a new) )*goal(?: for today)?(?: is(?: to)?(?: ?[:,-])?| ?[:,-]) (?P<what>.+)")
WHERE = re.compile(r"where (?:were|are) we|what(?:'s| is| was) (?:the|my|our|today's) goal(?: again)?|what (?:did|have) we decided?(?: so far)?")
BLOCK = re.compile(r"block (?P<what>.+)")
ALLOW = re.compile(r"(?:allow|unblock|stop blocking|i need) (?P<what>.+?)(?: (?:now|again|for a (?:bit|moment|minute)))?")
SKIP = re.compile(rf"{_SO}(?:no(?:pe|ne)?|skip(?: it| that)?|not? (?:sure|goal|idea)(?: yet)?|nothing|i don'?t know(?: yet)?|no idea)(?:,? (?:thanks|today|yet))?")
# after a question of Toby's: this is a request, not the answer. _JOB also after "I want to": there "open" or "set up" may be the goal
_JOB = (r"play|find my|pause|resume|skip|stop|send|message|text|mail|email|call|remind|listen|watch|(?:next|previous) (?:song|track|video)"
        r"|(?:start|set|add|make|create|write|take) (?:(?:an?|another|new|the) )*(?:[\w.]+[ -]?(?:sec|second|min|minute|hour|hr)s? )?"
        r"(?:timer|alarm|reminder|note|meeting|appointment)|(?:read|check) (?:(?:my|the|new|latest|last|unread) )*"
        r"(?:e?-?mails?|inbox|messages|calendar|notifications|news|weather)|\w+ .+ (?:to|on|in|from|off) my (?:\w+ )?(?:list|calendar|notes)")
REQUEST = re.compile(rf"(?:(?:i want to|we'?ll|i'?ll) (?:{_JOB})|{_JOB}|open|close|search|google|look up|set|turn|tell|ask|show|run claude|i want claude"
                     r"|what|who|when|where|why|how|which|is|are|do|does|did|can|could|will|would|hey|hi|hello|thanks|thank you|undo|note"
                     r"|good (?:night|morning|afternoon|evening)|bye|goodbye|see you|lock|wrap up)\b")


def _distracts(name: str) -> bool:
    """Whether that's an app or a website. "Two hours on my calendar" is something else to block."""
    return bool(name.lower() in map(str.lower, [*_block, *focus.usual()]) or re.fullmatch(r"(?:https?://)?[\w-]+(?:\.[\w-]+)+(?:/\S*)?", name)
                or tools.way_to(name, 85))


def _yours(text: str, what: str) -> str:
    """The end of the request as you wrote it: "SQLite", not "sqlite"."""
    return " ".join(polite.bare(text)[-len(what):].split())


def asked_at() -> float:
    """When Toby asked for your goal, what's next, or your OK for a prompt, and you haven't said anything yet; else 0."""
    return max(_waiting[3] if _waiting else 0.0, coding.asked_at())


def handle(text: str, t: str, run_tool, chatted: float = 0.0) -> str | None:
    """Everything above, for a request and the same in normalized form. None: it's about something else.
    chatted: when the chat that's open last went on. If that's after Toby's question, you're answering there."""
    global _waiting
    asked, _waiting = _waiting, None  # Toby's question stands only for the very next thing you say
    if asked and (chatted > asked[3] or time.time() - asked[3] > ANSWER_WITHIN):
        asked = None
    m = START.fullmatch(t)
    if m:
        name = m["a"] or m["b"] or m["c"] or ""
        name = "" if coding.LAST.fullmatch(name) else name
        if _session and (not name or _squash(_session.name).startswith(_squash(name))):
            return f"We're on it. {_where(_session)}"
        try:
            folder = find(name)
        except ToolError as exc:
            return f"{str(exc)[:1].upper()}{str(exc)[1:]}"
        if not folder:  # "let's work on my speech" is a request like any other
            return "Which project? Say it like \"let's work on my-app\"." if not name else \
                f"I can't find a project folder called {name}." if m["mode"] else None
        if _session:
            return f"We're still working on {_session.name}. Say \"stop working\" first, then I'll switch."
        return start(name, run_tool, folder)
    if asked and (said := _answered(asked, text, t)):
        return said
    s = _session
    if not s:
        return None
    if END.fullmatch(t):
        return stop()
    if WHERE.fullmatch(t):
        return _where(s)
    if m := GOAL.fullmatch(t):
        return _set_goal(s, _yours(text, m["what"]))
    if m := DECIDED.fullmatch(t):
        what = _yours(text, m["what"])
        _decide(s, what)
        return f"Noted: {what}."
    if (m := GOES_WITH.fullmatch(t)) and not text.rstrip().endswith("?"):
        _decide(s, _yours(text, m["what"]))  # and it may be the answer to a question, so it goes on to the AI
        return None
    m = BLOCK.fullmatch(t)
    new = [n.strip() for n in re.split(r",| and ", _yours(text, m["what"])) if focus._site(n)] if m else []
    if new and all(map(_distracts, new)):
        _block[:] = list({n.lower(): n for n in [*_block, *new]}.values())
        focus.save_usual(list({n.lower(): n for n in [*focus.usual(), *new]}.values()))  # "allow" was only for today
        _waiting = asked  # Toby's greeting suggests this, so his question for the goal still stands
        return f"Okay, I keep {_and(_block)} away while we work."
    lists = [_block, *([focus.current().block] if focus.current() else [])]  # a focus session has its own
    if (m := ALLOW.fullmatch(t)) and (free := list(dict.fromkeys(
            n for names in lists for n in names if focus._site(n) == focus._site(m["what"])))):
        for names in lists:
            names[:] = [n for n in names if n not in free]
        _waiting = asked
        return f"Okay, {_and(free)} may stay open today."
    return None


def _where(s: Session) -> str:
    return ((f"Today's goal: {s.goal}." if s.goal else "We have no goal yet.")
            + (f" We decided: {_named(s.decided)}." if s.decided else " Nothing decided yet."))


def _set_goal(s: Session, goal: str) -> str:
    s.goal = goal
    _save(s)
    return f"Good, today's goal: {goal}. I'll be quiet while you work. Tell me what you decide, and I'll note it."


def _answered(asked: tuple[str, Session, str, float], text: str, t: str) -> str | None:
    """Your answer to "What's today's goal?" or "What's next?". None: it's something else."""
    global _waiting
    kind, s, offered, _ = asked
    if kind == "goal" and s is not _session:
        return None
    if offered and chat.YES.fullmatch(t):
        return _set_goal(s, offered)
    if SKIP.fullmatch(t):
        if offered:
            _waiting = kind, s, "", time.time()
            return "Then what's the goal today?"
        return "Okay, no goal then." if kind == "goal" else "Okay. See you next time."
    m = GOAL.fullmatch(t) or not REQUEST.match(t) and re.fullmatch(
        r"(?:(?:next|it)(?: is|'s)|i want to|we'?ll|i'?ll) (?:to )?(?P<what>.+)", t)
    if not m and (len(t.split()) < 2 or text.rstrip().endswith("?") or REQUEST.match(t) or END.fullmatch(t) or DECIDED.fullmatch(t)
                  or kind == "goal" and (BLOCK.fullmatch(t) or ALLOW.fullmatch(t))):
        return None
    what = _yours(text, m["what"]) if m else " ".join(text.split()).rstrip(".! ")
    if kind == "goal":
        return _set_goal(s, what)
    s.next = what
    _save(s)
    return f"Noted. Next time we start with this: {what}."
