"""How Toby speaks up when you didn't ask it anything: quietly, rarely, at a good moment.

    buddy.is_busy()          you're typing, focusing, in a full-screen app or game, or sharing your screen
    buddy.sharing_screen()   someone else can see your screen right now
    buddy.notify(text, kind) the one way Toby speaks up unasked. Held while you're busy, and
                             shown at the next natural break: you pause, switch apps, a task
                             finishes, or you say goodbye
    buddy.finished(task)     how Toby tells you a task is done
    buddy.tip(key, text)     teach one trick: at most one a day, each only once ever
    buddy.record(action, undo)   log something Toby did, with how to undo it; buddy.undo() does that
    buddy.today()                "What did you do today?", from that log

Suggestions (asked=False) also cost from a small daily budget, and each has two answers:
Not now (that kind stays quiet today) and Never (that kind is off for good, see /settings).
A chat or a remark that Toby starts has its own setting for how often (chat.py), so it doesn't use up that budget.
A remark needs no answer, so it has only Never. Not now or Never to a chat also stops the remarks.

Safe to call from any thread. The bar calls start() once and pump() every second.
"""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import logging
import re
import textwrap
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from . import config, journal, private, tasks, verify, ways, winapi

log = logging.getLogger("toby.buddy")
ACTIONS_FILE = config.HOME / "actions.json"  # everything Toby did, newest last
KEEP_ACTIONS, KEEP_UNDOS = 1000, 50
OFFER_UNDO = 30  # seconds the UNDO button stays up after a change
STATE_FILE = config.HOME / "buddy.json"  # today's count and Not nows; tips given
LONG_TASK = 60  # seconds; after this you've probably moved on, so say what the answer is about
OWN_COUNT = {"chat", "remark"}  # not from the budget: chat.py counts these, and
ASKING = "asking about: "  # + a part of about-you.md: a question to get to know you. Not now and Never count for that part
NAME_EVERY = 3600  # seconds between two uses of your name
NUDGE_SECONDS = 60  # an unanswered suggestion makes room for the next one after this long
TYPING_SECONDS = 4  # no key or mouse for this long counts as a pause
# Apps you write in. Anywhere else, moving the mouse or scrolling doesn't count as busy.
TEXT_APPS = {"winword.exe", "excel.exe", "powerpnt.exe", "onenote.exe", "outlook.exe", "olk.exe", "notepad.exe",
             "notepad++.exe", "wordpad.exe", "code.exe", "cursor.exe", "devenv.exe", "sublime_text.exe", "pycharm64.exe",
             "idea64.exe", "webstorm64.exe", "obsidian.exe", "notion.exe", "slack.exe", "ms-teams.exe", "discord.exe",
             "whatsapp.exe", "whatsapp.root.exe", "telegram.exe", "windowsterminal.exe", "powershell.exe", "cmd.exe",
             "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe"}
# The little "you're sharing" bar each app opens, by window title (English) or class. Add a line for a new app.
# shortcut: Discord opens no such window, and sharing one window from Firefox isn't seen either; both
# need Windows' own capture list if that matters.
SHARING = [
    (re.compile(r" is sharing (your screen|a window)"), None),  # Meet and others in Chrome, Edge, Brave
    (re.compile(r"^sharing control bar", re.I), None),  # Teams
    (re.compile(r"^zoom share (toolbar|statusbar) window", re.I), "ZPToolBarParentWndClass"),  # not checked live
]


@dataclass
class Message:
    text: str
    kind: str
    asked: bool
    tip: str = ""  # the key of a tip
    shown: float = 0.0
    quiet: bool = False
    until: float = 0.0
    button: tuple | None = None  # (label, function() -> what to say): your yes to a suggestion
    by_word: bool = False  # "yes" and "no" in words count too; not for what can't be taken back
    talk: bool = False  # a question inside a chat you're having: it's free, No means only this one, and it isn't saved
    ready: object = None  # called right before it's shown; False: it isn't wanted any more
    drawn: float = 0.0  # time.monotonic() when it was really on the screen; the bar sets it

    @property
    def no(self) -> str:
        """The button to turn this one down; "" for a remark."""
        return "" if self.kind == "remark" else "No" if self.talk else "Not now"

    def stale(self) -> bool:
        return bool(self.until) and time.time() > self.until


_lock = threading.RLock()
_show = None  # the bar's function that puts a Message on screen
_held: list[Message] = []
_front = 0  # the front window at the last look, to notice you switching apps
_nudge: Message | None = None  # the suggestion on screen
_named = float("-inf")  # when Toby last used your name
focus_until = 0.0  # you're focusing until then (focus.py): only urgent messages get through
at_break = None  # while you work (work.py): a function, whether you just came back from a break
asked_at = None  # core.py: a function, when Toby asked the question you haven't answered yet (0: there is none)
_cfg: dict | None = None  # the bar's settings; None = read them from disk


def start(show, cfg: dict | None = None) -> None:
    """The bar is up: from now on show(message) puts one on screen. It must return at once."""
    global _show, _cfg, _nudge, _named
    global _actions
    with _lock:
        _show, _cfg, _nudge, _named, _actions = show, cfg, None, float("-inf"), None
        _held.clear()
        _undos.clear()
        _by_himself.clear()
        back = ways.saved()
        for a in [a for a in actions() if a["changed"] and (a["ok"] or a.get("half")) and not a["undone"]][-KEEP_UNDOS:]:
            _undos[a["id"]] = back.get(a["id"]), a["when"], a["what"]  # also what can't be undone: undo never skips one quietly
            if a.get("himself"):
                _by_himself.add(a["id"])


def _settings() -> dict:
    return config.load() if _cfg is None else _cfg


def _state() -> dict:
    """What happened so far, with the daily parts reset on a new day."""
    state = config._read_json(STATE_FILE, {})
    today = dt.date.today().isoformat()
    if state.get("date") != today:
        state.update(date=today, nudges=0, quiet=[])
    return state


def _save(state: dict) -> None:
    config.write_file(STATE_FILE, json.dumps(state))


def did_today(key: str) -> bool:
    """Whether once_today(key) was asked today, without asking it."""
    with _lock:
        state = _state()
        return state.get("once", {}).get(key) == state["date"]


def once_today(key: str) -> bool:
    """True the first time today that this is asked for `key`."""
    with _lock:
        state = _state()
        if state.setdefault("once", {}).get(key) == state["date"]:
            return False
        state["once"][key] = state["date"]
        _save(state)
        return True


def did_ever(key: str) -> bool:
    """Whether once(key) was asked, on any day."""
    with _lock:
        return key in _state().get("once", {})


def once(key: str) -> bool:
    """True the first time ever that this is asked for `key`."""
    with _lock:
        return not did_ever(key) and once_today(key)


# ---- is this a good moment? -----------------------------------------------------------

def sharing_screen() -> bool:
    return any(title.search(name) or (cls and cls == window_class)
               for name, window_class in winapi.window_names() for title, cls in SHARING)


def _do_not_disturb() -> bool:
    """Focusing, a call, full screen, "don't disturb me", sharing, presenting or private: not even a natural break makes this a good moment."""
    from . import moments

    cfg = _settings()
    return bool(time.time() < focus_until or private.on() or cfg.get("presenting") or moments.why(cfg)) or sharing_screen()


def _at_work(message: Message) -> bool:
    """You're in work mode and not on a break, or it's late: what you didn't ask for waits."""
    return not message.talk and (bool(at_break) and not at_break() or _late())


def _late() -> bool:
    from . import voice

    return voice.late(_settings())


def question_open() -> bool:
    """Toby just asked you something: a second question now, and your "yes" could be about either."""
    return bool(asked_at) and time.time() - asked_at() < NUDGE_SECONDS


def is_busy() -> bool:
    front = winapi.front_window()
    typing = bool(front and front.exe.lower() in TEXT_APPS and winapi.idle_seconds() < TYPING_SECONDS)
    return typing or _do_not_disturb()


# ---- the budget, Not now and Never --------------------------------------------------------

def nudges_today() -> int:
    return _state()["nudges"]


DAILY = {"fix"}  # trouble that can come back: the same words are fine on another day


def own(kind: str) -> bool:
    """Whether Toby starts a conversation with this."""
    return kind in OWN_COUNT or kind.startswith(ASKING)


def turned_down(kind: str) -> bool:
    """You said Never to this kind, or Not now today."""
    return bool({*_settings().get("nudge_never", []), *_state()["quiet"]} & {kind, *["chat"] * own(kind)})


def _mark(text: str, kind: str) -> str:
    """How the list of things said knows this one. A chat may quote your memories, so its words aren't kept."""
    if kind in DAILY:
        return f"{dt.date.today()} {text}"
    return hashlib.sha1(text.encode()).hexdigest() if own(kind) else text


def said_before(text: str, kind: str) -> bool:
    """The same thing is never said twice."""
    return _mark(text, kind) in _state().get("said", [])


def _welcome(message: Message) -> bool:
    """Whether this suggestion may still be made today."""
    cfg, state = _settings(), _state()
    if message.talk:
        return message.kind not in cfg.get("nudge_never", [])
    return ((own(message.kind) or state["nudges"] < cfg.get("nudge_budget", 3)) and not turned_down(message.kind)
            and not said_before(message.text, message.kind))


def may_offer(kind: str) -> bool:
    """Whether a suggestion of this kind has a chance today, for when finding out more takes work."""
    return not private.on() and _welcome(Message("", kind, False))


def current() -> Message | None:
    """The suggestion on screen that you haven't answered yet."""
    nudge = _nudge
    return nudge if nudge and time.time() - nudge.shown < NUDGE_SECONDS else None


def quiet_today(kind: str) -> None:
    with _lock:
        state = _state()
        state["quiet"].append(kind)
        _save(state)


def answer(message: Message, never: bool) -> None:
    """You pressed Not now or Never."""
    global _nudge
    with _lock:
        if never:
            cfg = _settings()
            cfg["nudge_never"] = sorted({*cfg.get("nudge_never", []), message.kind})
            config.save(cfg)
        elif not message.talk:
            quiet_today(message.kind)
        if _nudge is message:
            _nudge = None


def replied() -> None:
    """You answered the suggestion on screen in words, so its buttons aren't needed any more."""
    global _nudge
    _nudge = None


def accept(message: Message) -> str:
    """You pressed the suggestion's own button. Returns what to say; '' if it was already answered."""
    global _nudge
    with _lock:
        if _nudge is not message or not message.button:
            return ""
        _nudge = None
    return message.button[1]()


def _deliver(message: Message) -> None:
    global _nudge
    if message.ready and not message.ready():
        return
    message.shown = time.time()
    if not message.asked and not message.talk:
        state = _state()
        state["nudges"] += not own(message.kind)
        state["said"] = (state.get("said", []) + [_mark(message.text, message.kind)])[-200:]
        if message.tip:
            state.setdefault("tips", {})[message.tip] = state["date"]
        _save(state)
    if not message.asked:
        _nudge = message
    _show(message)


# ---- speaking up ------------------------------------------------------------------------

def notify(text: str, kind: str, *, asked: bool = False, urgent: bool = False, quiet: bool = False,
           until: float = 0.0, button: tuple | None = None, talk: bool = False, by_word: bool = False) -> bool:
    """Show a message now, or hold it until a natural break. True if it was shown now, False if
    it's held, or dropped because you said Not now or Never or today's budget is spent.
    kind: what it's about ("mail", "tip"); a newer unasked message replaces a held one of its kind.
    asked: you asked for this one (a watch you set), so it's free and can't be turned off here.
    urgent: don't wait (a timer going off).
    quiet: only show it, never say it aloud.
    until: a time after which it's no use any more, so a held one is dropped.
    button: (label, function() -> what to say) to say yes to a suggestion. It runs on the UI thread, so keep it quick.
    talk: a question inside a chat you're having (see Message).
    by_word: your "yes" in words presses the button too, so then it may run on any thread."""
    return send(Message(text, kind, asked, quiet=quiet, until=until, button=button, talk=talk, by_word=by_word), urgent)


def tip(key: str, text: str) -> bool:
    """Teach one trick, when the caller sees it would help right now. True if it was shown now."""
    with _lock:
        given = _state().get("tips", {})
        if key in given or dt.date.today().isoformat() in given.values() or any(m.tip for m in _held):
            return False
        return send(Message(text, "tips", False, tip=key))


def send(message: Message, urgent: bool = False) -> bool:
    """notify() for a message you made yourself."""
    asked, kind = message.asked, message.kind
    with _lock:
        if not asked and (private.on() or not _welcome(message)):
            return False
        if _show and (urgent or not is_busy()) and (  # one suggestion at a time
                asked or not current() and not question_open() and not _at_work(message)):
            _deliver(message)
            return True
        if not asked:
            _held[:] = [m for m in _held if m.asked or m.kind != kind]
        _held.append(message)
        return False


def hold(message: Message) -> None:
    """Not now after all: it waits like any other."""
    message.shown = 0.0
    with _lock:
        _held.append(message)


def pump(natural_break: bool = False) -> None:
    """Deliver held messages if this is a good moment: everything you asked for, and one suggestion.
    natural_break: something just finished, so even mid-typing is fine."""
    global _front
    with _lock:
        if not _held or not _show:
            _front = 0
            return
        front = winapi.front_window()
        now = front.hwnd if front else 0
        switched, _front = bool(_front and now != _front), now
        if _do_not_disturb() if natural_break or switched else is_busy():
            return
        _held[:] = [m for m in _held if (m.asked or _welcome(m))  # the budget may be spent by now
                    and not m.stale()]
        suggestion = None if current() or question_open() else next((m for m in _held if not m.asked and not _at_work(m)), None)
        for message in [m for m in _held if m.asked] + ([suggestion] if suggestion else []):
            _held.remove(message)
            _deliver(message)


def goodbye() -> list[str]:
    """Toby is going to sleep: the held messages you asked for, so they aren't lost.
    Kept back while someone else can see your screen."""
    with _lock:
        told = [] if sharing_screen() or private.on() or _settings().get("presenting") else [
            m for m in _held if m.asked and not m.stale() and (not m.ready or m.ready())]
        _held.clear()
        for m in told:
            m.drawn = time.monotonic()
        return [m.text for m in told]


# ---- what Toby did, and undoing it --------------------------------------------------------

# Tools that leave a way back through can_undo(). Sensitive steps that aren't here say so when Toby asks.
CAN_UNDO = {"desktop_doc", "window_control", "clipboard", "calendar_add", "outlook_add", "set_timer", "notes", "memory",
            "window_setup", "rewrite_selection", "automation", "focus", "tidy_folder", "pc_setting",
            "clips", "convert_file", "living_doc"}
NO_WAY_BACK = {("clips", "clear"), ("window_control", "close")}  # except when they do this
SOMETIMES = {"type_into", "click_button", "reply_here", "web_page"}  # it depends on the app, so he doesn't say it before
_actions: list[dict] | None = None  # the log, read from disk once
_undos: dict[str, tuple] = {}  # the latest changes, oldest first: id → (how to undo it or None, when, what). ways.py keeps
# those that can last
_by_himself: set[str] = set()  # of those, what you didn't ask for
_step = threading.local()


def can_undo(back) -> None:
    """For a tool, once its change is made: back() undoes it, or raises ToolError to say why not."""
    _step.back = back


def take_undo():
    """What the tool that just ran on this thread left with can_undo(), if anything."""
    back, _step.back = getattr(_step, "back", None), None
    return back


def actions() -> list[dict]:
    """Everything Toby did: {id, when, what, tool, changed, allowed, task, ok, undone}, newest last."""
    global _actions
    with _lock:
        if _actions is None:
            _actions = config._read_json(ACTIONS_FILE, [])
        return list(_actions)


def _save_actions() -> None:
    try:
        config.write_file(ACTIONS_FILE, json.dumps(_actions))
    except OSError:  # the action itself went fine, so don't report it as failed
        log.warning("couldn't save the action log", exc_info=True)


def record(action: str, undo=None, *, tool: str = "", changed: bool = True, allowed: str = "",
           ok: bool = True, himself: bool = False, checked: list | None = None) -> str:
    """Log something Toby did, and return its id for undo(). undo: a function that puts it back, or None if nothing can.
    allowed: "you" (you said yes), "auto" (your Auto setting) or "" (harmless, or you asked for it directly).
    changed: False for things that only look something up or open it.
    checked: what a second look showed, as verify.run() gives it.
    himself: Toby did it without a request, so after OFFER_UNDO "undo that" is about what you asked for again.
    In private mode it isn't logged; "undo that" still works until Toby sleeps."""
    hidden = private.quiet()
    action = "something you asked for in private mode" if hidden else action
    task = tasks.current()
    entry = {"id": uuid.uuid4().hex, "when": time.time(), "what": action, "tool": tool, "changed": changed,
             "allowed": allowed, "task": task.text if task else "", "ok": ok, "undone": False,
             **({"checked": checked[0]} if checked else {}), **({"himself": True} if himself else {}),
             **({"half": True} if undo and not ok else {})}  # it may have half happened, and there is a way back
    with _lock:
        actions()
        if not hidden:
            _actions.append(entry)
            del _actions[:-KEEP_ACTIONS]
            _save_actions()
        if changed and (ok or undo):
            if task:
                task.did.append(entry["id"])
            _undos[entry["id"]] = (undo, entry["when"], action)
            ways.save(entry["id"], undo)
            if himself:
                _by_himself.add(entry["id"])
            while len(_undos) > KEEP_UNDOS:
                oldest = next(iter(_undos))
                del _undos[oldest]
                journal.drop_undo(oldest)
    return entry["id"]


def undoable(action_id: str) -> bool:
    return bool(_undos.get(action_id, (None,))[0])


def just_changed() -> tuple[str, str] | None:
    """(id, what) of the latest change, if it's fresh and can be undone."""
    with _lock:
        if not _undos:
            return None
        action_id, (back, when, what) = next(reversed(_undos.items()))
        return (action_id, what) if back and time.time() - when < OFFER_UNDO else None


def _latest() -> str:
    """The change "undo that" is about."""
    old = time.time() - OFFER_UNDO
    return next((i for i in reversed(_undos) if i not in _by_himself or _undos[i][1] > old), next(reversed(_undos)))


def last_change(among: list[str] | None = None) -> str:
    """The id of the latest change that isn't undone yet, of these if given; "" if there is none."""
    with _lock:
        return _latest() if among is None and _undos else next((i for i in reversed(_undos) if i in (among or ())), "")


def undo(action_id: str = "") -> tuple[str, bool]:
    """Undo that change, or the latest one. Returns (what to say, whether it worked).
    May use the network, so never call it on the UI thread."""
    from .core import friendly
    from .tools import ToolError

    with _lock:
        if not _undos:
            return "There's nothing to undo.", True
        action_id = action_id or _latest()
        if action_id not in _undos:
            return "That's already undone.", True
        back, when, what = _undos[action_id]
        if not back:  # never quietly undo something older instead
            return f"I can't undo the last change: {what}.", False
        del _undos[action_id]  # taken: pressing UNDO twice can't undo two things
    try:
        back()
    except Exception as exc:
        log.info("couldn't undo %s", what, exc_info=True)
        if isinstance(exc, ToolError) and not str(exc).startswith(private.SORRY):  # it changed since: that stays so
            journal.drop_undo(action_id)
        else:  # the file is open, or you're offline or private: you can try again
            with _lock:
                _undos[action_id] = back, when, what
        return f"I couldn't undo that ({what}): {friendly(exc)}.", False
    journal.drop_undo(action_id)
    with _lock:
        for entry in actions():
            if entry["id"] == action_id:
                entry["undone"] = True
        _save_actions()
    return f"Undone: {what}.", True


ALLOWED = {"you": "You said yes", "auto": "Your Auto setting", "": "No need to ask"}


def _is_today(when: float) -> bool:
    return dt.date.fromtimestamp(when) == dt.date.today()


def done_today() -> list[dict]:
    """The actions of today that worked and weren't undone."""
    return [a for a in actions() if _is_today(a["when"]) and a["ok"] and not a["undone"]]


def unsure(action: dict) -> bool:
    """Done, but a second look couldn't tell. Older entries don't say."""
    return action["ok"] and action.get("checked", "") is None


def _times(n: int) -> str:
    return {1: "once", 2: "twice"}.get(n, f"{n} times")


def summary(decisions: list[dict], who: str = "") -> str:
    """Today in one paragraph. decisions: your Allow/Deny answers, as config.decisions() gives them."""
    log_today = [a for a in actions() if _is_today(a["when"])]
    done = [a for a in log_today if a["ok"]]
    if not log_today:
        return "Nothing yet today. What can I do for you?"
    kept = Counter(textwrap.shorten(a["what"], 80, placeholder="…") for a in done if a["changed"] and not a["undone"])
    parts = [f"Today I did {len(done)} thing{'s' * (len(done) != 1)} for you{who}."]
    if kept:
        named = [what + (f" ({_times(n)})" if n > 1 else "") for what, n in list(kept.items())[-5:]]
        more = [f"and {len(kept) - 5} more"] if len(kept) > 5 else []
        parts.append(f"What I changed: {'; '.join(named + more)}.")
    looked = sum(not a["changed"] for a in done)
    if looked:
        parts.append(f"I opened or looked something up {_times(looked)}.")
    doubts = sum(map(unsure, done))
    if doubts:
        parts.append(f"{doubts} of them I couldn't confirm.")
    undone, failed = sum(a["undone"] for a in done), len(log_today) - len(done)
    if undone:
        parts.append(f"You had me undo something {_times(undone)}.")
    if failed:
        parts.append(f"{failed} thing{'s' * (failed != 1)} didn't work.")
    answers = [bool(d.get("ok")) for d in decisions if _is_today(d.get("answered", 0))]
    if answers:
        said = [f"{word} {_times(answers.count(ok))}" for word, ok in (("yes", True), ("no", False)) if ok in answers]
        parts.append(f"When I asked, you said {' and '.join(said)}.")
    return " ".join(parts)


def today() -> str:
    return summary(config.decisions(), name())


def export(folder: Path) -> Path:
    """Save the whole log as a spreadsheet file (CSV). Returns where it is."""
    path = folder / f"Toby log {dt.datetime.now():%Y-%m-%d %H%M%S}.csv"
    with path.open("x", encoding="utf-8-sig", newline="") as f:  # the BOM makes Excel read é correctly
        out = csv.writer(f)
        out.writerow(["When", "What", "For your request", "Allowed by", "Result"])
        for a in actions():
            row = [f"{dt.datetime.fromtimestamp(a['when']):%Y-%m-%d %H:%M:%S}", a["what"], a["task"],
                   ALLOWED.get(a["allowed"], a["allowed"]),
                   "undone" if a["undone"] else "didn't work" if not a["ok"] else "done, not confirmed" if unsure(a) else "done"]
            # a cell starting with one of these would run as a formula in Excel
            out.writerow(["'" + cell if cell[:1] in ("=", "+", "-", "@") else cell for cell in row])
    return path


# ---- Toby's tone --------------------------------------------------------------------------

def name() -> str:
    """", Sam" to end a phrase with, or "" if Toby used your name in the last hour."""
    global _named
    who = config.user_name(_settings())
    if not who or time.monotonic() - _named < NAME_EVERY:
        return ""
    _named = time.monotonic()
    return f", {who}"


def finished(task) -> str:
    """A finished task's answer, with what a second look showed. After a long one, Toby first says that it's done."""
    claims = verify.missed(task) and not verify.OPEN_ABOUT_IT.search(task.reply)  # "I made it", but it isn't there
    answer = f"{'' if claims else task.reply} {verify.words(task)}".strip()
    if not task.ok or time.time() - task.started < LONG_TASK or verify.result(task) in (verify.PARTLY, verify.FAILED):
        return answer
    return f"That's done{name()}. {answer}"
