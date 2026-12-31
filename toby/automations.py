"""Speak automations: "whenever I open VS Code, play lofi".

    "whenever …, do …"   ─► the AI fills in a rule: one trigger and the exact steps
    you see it in words  ─► saved only when you say yes, in automations.json
    the trigger happens  ─► the steps run as a task, each through run_tool and Permissions, without the AI

A thread looks every few seconds, and only while there is a rule that isn't paused. What it sees
(open windows, the clock, the battery) is compared with the look before and then forgotten.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
import threading
import time
import uuid
from functools import partial

import psutil

from . import buddy, config, plans, private, tasks, tools, winapi
from .tools import ToolError

log = logging.getLogger("toby.automations")
RULES_FILE = config.HOME / "automations.json"
EVERY = 5  # seconds between two looks
AGAIN = 60  # an app rule rests this long, so "when X closes, open X" can't go round and round
LATE = 10 * 60  # the PC was asleep at that time: after this long the moment has passed
LOW = 20  # battery percent
TRIGGERS = ("app_opens", "app_closes", "time", "battery_low", "watch")

_lock = threading.RLock()
_rules: list[dict] | None = None  # {id, trigger, value, steps, does, paused}, read from disk once
_run = None  # the bar's function that starts a rule's steps as a task
_due: list[str] = []  # rules whose trigger happened, waiting for the next look or for a good moment to ask
_open: set[str] | None = None  # the apps open at the last look; None = no last look to compare with
_last = 0.0  # when that was
_ran: dict[str, float] = {}
_low: set[str] = set()  # battery rules that ran and wait for the battery to recover


# ---- the rules ---------------------------------------------------------------------------

def rules() -> list[dict]:
    global _rules
    with _lock:
        if _rules is None:
            _rules = config._read_json(RULES_FILE, [])
        return list(_rules)


def _save(found: list[dict]) -> None:
    global _rules
    config.write_file(RULES_FILE, json.dumps(found))
    _rules = found


def _add(rule: dict) -> None:
    with _lock:
        _save([*rules(), rule])


def delete(rule: dict) -> None:
    with _lock:
        _save([r for r in rules() if r["id"] != rule["id"]])


def pause(rule: dict, paused: bool) -> None:
    with _lock:
        _save([{**r, "paused": paused} if r["id"] == rule["id"] else r for r in rules()])


def when(rule: dict) -> str:
    value = rule["value"]
    return {"app_opens": f"whenever {value} opens", "app_closes": f"whenever {value} closes",
            "time": f"every day at {value}", "battery_low": f"whenever the battery drops to {value}%",
            "watch": f"whenever a watch about “{value}” goes off" if value else "whenever any watch goes off",
            }[rule["trigger"]]


def next_at(rule: dict, now: float) -> float | None:
    """When a rule for a time of day runs next. None: it's another kind of rule, or paused."""
    if rule["trigger"] != "time" or rule["paused"]:
        return None
    hour, minute = map(int, rule["value"].split(":"))
    at = dt.datetime.fromtimestamp(now).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return (at if at.timestamp() > now else at + dt.timedelta(days=1)).timestamp()


def words(rule: dict) -> str:
    return f"{when(rule)}: {rule['does']}"


# ---- noticing the trigger ------------------------------------------------------------------

def _stem(app: str) -> str:
    """"obs64.exe" and "OBS" are the same app."""
    return re.sub(r"(32|64)?(\.root)?(\.exe)?$", "", app.lower().replace(" ", ""))


def _exe(app: str) -> str:
    q = tools._normal(app)
    return _stem(tools.PROCESS_NAMES.get(q, q))


def _open_apps() -> set[str]:
    """Apps with a window. Older Store apps share one program, so their title says which it is."""
    return {_stem(w.title if w.exe.lower() == "applicationframehost.exe" else w.exe) for w in winapi.windows()}


def _is_open(app: str, apps: set[str]) -> bool:
    return bool({_exe(app), _stem(tools._normal(app))} & apps)


def _happened(rule: dict, now: float, last: float, before: set[str] | None, apps: set[str]) -> bool:
    kind, value = rule["trigger"], rule["value"]
    if kind in ("app_opens", "app_closes"):
        if before is None or now - _ran.get(rule["id"], 0) < AGAIN:
            return False
        return (_is_open(value, before), _is_open(value, apps)) == (kind == "app_closes", kind == "app_opens")
    if kind == "time":
        hour, minute = map(int, value.split(":"))
        at = dt.datetime.fromtimestamp(now).replace(hour=hour, minute=minute, second=0, microsecond=0).timestamp()
        return last < at <= now < at + LATE
    if kind == "battery_low":
        battery = psutil.sensors_battery()
        low, was = bool(battery) and not battery.power_plugged and battery.percent <= int(value), rule["id"] in _low
        (_low.add if low else _low.discard)(rule["id"])
        return low and not was
    return False  # a watch says so itself: _watch_fired


def _watch_fired(watch: tasks.Watch) -> None:
    with _lock:
        _due.extend(r["id"] for r in rules() if r["trigger"] == "watch" and not r["paused"]
                    and r["value"].lower() in watch.what.lower() and r["id"] not in _due)


tasks.watches.fired = _watch_fired


def tick(now: float) -> None:
    """One look: start every rule whose trigger just happened."""
    global _open, _last
    if private.on():  # rules wait, and what was due meanwhile is skipped
        _last = now
        return
    with _lock:
        live = {r["id"]: r for r in rules() if not r["paused"]}
        looking = any(r["trigger"].startswith("app_") for r in live.values())
        before, _open = _open, _open_apps() if looking else None
        last, _last = _last or now, now
        _due[:] = [i for i in _due if i in live]
        _due.extend(i for i, r in live.items() if _happened(r, now, last, before, _open or set()) and i not in _due)
        ready = []
        for i in list(_due):
            if _asks(live[i]) and buddy.is_busy():
                continue  # a question would take the keyboard while you type
            _due.remove(i)
            _ran[i] = now
            ready.append(live[i])
    for rule in ready:
        if _run:
            _run(rule)


def _asks(rule: dict) -> bool:
    cfg = config.load()
    return any(s["tool"] in tools.TOOLS and tools.needs_ok(s["tool"], s["args"], cfg) for s in rule["steps"])


def _loop() -> None:
    while True:
        time.sleep(EVERY)
        try:
            tick(time.time())
        except Exception:
            log.exception("looking for triggers failed")


def start(run) -> None:
    """The bar is up: run(rule) starts a rule's steps as a task. It must return at once."""
    global _run
    _run = run
    threading.Thread(target=_loop, daemon=True, name="toby-automations").start()


def perform(rule: dict, run_tool) -> tuple[str, bool]:
    """Do a rule's steps, inside its task. Stops at the first one that doesn't work: the next may need it."""
    for step in rule["steps"]:
        result = run_tool(step["tool"], dict(step["args"]))
        if result.startswith("error: the user declined"):
            return "Okay, I won't.", True
        if result.startswith(("error", tasks.CHANGED)):
            return f"My rule “{when(rule)}” stopped: {result.removeprefix('error: ')}", False
    return "", True


# ---- the skill -----------------------------------------------------------------------------

def _value(trigger: str, value: str) -> str:
    value = " ".join(value.split())
    if trigger in ("app_opens", "app_closes"):
        if not _exe(value):
            raise ToolError("which app?")
        return value
    if trigger == "time":
        m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", value)
        if not m:
            raise ToolError("the time must look like 21:30")
        return f"{int(m[1]):02d}:{m[2]}"
    if trigger == "battery_low":
        if not psutil.sensors_battery():
            raise ToolError("this PC has no battery")
        percent = re.sub(r"\D", "", value) or str(LOW)
        if not 1 <= int(percent) <= 99:
            raise ToolError("the battery level must be 1 to 99 percent")
        return percent
    return value


def _prepare(a: dict) -> dict:
    if a["action"] != "add":
        if a["action"] == "list":
            return a
        asked = a.get("value", "").lower().strip()
        found = [r for r in rules() if asked == "all" or asked in words(r).lower()]
        if not found:
            raise ToolError("there is no rule like that" if rules() else "there are no rules yet")
        if len(found) > 1 and asked != "all":
            raise ToolError(f"which one? {'; '.join(map(words, found))}")
        return {**a, "found": found}
    if a.get("trigger") not in TRIGGERS:
        raise ToolError("what should start the rule? Give a trigger")
    cfg = config.load()
    steps = plans.build(a.get("steps"), cfg).steps
    does = []
    for n, s in enumerate(steps, 1):
        if s.tool == "automation":
            raise ToolError("a rule can't make or change rules")
        if s.later:
            raise ToolError(f"step {n} needs {', '.join(s.later)}: a rule runs later, without you, so give everything now")
        asks = tools.needs_ok(s.tool, s.args, cfg) and "I'll ask again then" not in s.what
        does.append((f"{n}) " if len(steps) > 1 else "") + s.what + (" (I'll ask each time)" if asks else ""))
    rule = {"id": uuid.uuid4().hex, "trigger": a["trigger"], "value": _value(a["trigger"], a.get("value", "")),
            "steps": [{"tool": s.tool, "args": s.args} for s in steps], "does": "; ".join(does), "paused": False}
    if len(words(rule)) > tools.SHOWN_IN_FULL:
        raise ToolError("that rule is too long to show you completely; make it shorter")
    return {**a, "rule": rule}


def _line(a: dict) -> str:
    if a.get("rule"):
        return f"save this rule: {words(a['rule'])}"
    names = "; ".join(map(when, a.get("found", [])))
    return {"pause": "pausing", "resume": "resuming", "delete": "deleting"}.get(
        a.get("action"), "looking at") + f" the rule{'s' * (len(a.get('found', [])) != 1)} {names}".rstrip()


@tools.tool("Rules that run by themselves: 'whenever I open VS Code, play lofi', 'every day at 9:00 …'. Nothing can mute "
            "Windows notifications; say so.",
            {"action": {"type": "string", "enum": ["add", "list", "pause", "resume", "delete"]},
             "trigger": {"type": "string", "enum": list(TRIGGERS)},
             "value": tools._str("App, HH:MM, battery %, or a word of the watch; to pause/resume/delete: a word of the "
                                 "rule or 'all'"),
             "steps": {"type": "array", "items": {"type": "object"}, "description": "Like plan's steps, all args given"}},
            ["action"], risk="read", prepare=_prepare, describe=_line,
            confirm=lambda a: {"add": "sensitive", "resume": "write", "delete": "write"}.get(a.get("action"), "read"))
def automation(action: str, trigger: str = "", value: str = "", steps: list | None = None,
               rule: dict | None = None, found: list | None = None) -> str:
    if action == "list":
        return "\n".join(words(r) + (" [paused]" if r["paused"] else "") for r in rules()) or "no rules yet"
    if action == "add":
        _add(rule)
        buddy.can_undo(partial(delete, rule))
        return "saved. It works while Toby is running" + (
            "; it needs a watch to go off, so start one with `watch` if there is none" if trigger == "watch" else
            f"; I'll know the app by its program name, {_exe(rule['value'])}.exe" if trigger.startswith("app_")
            and tools._normal(rule["value"]) not in tools.PROCESS_NAMES else "")
    buddy.can_undo(change(action, found))
    return f"{action.removesuffix('e')}ed {len(found)} rule{'s' * (len(found) != 1)}"


def change(action: str, found: list[dict]):
    """Pause, resume or delete these rules. Returns what puts them back."""
    ids = {r["id"] for r in found}
    found = [r for r in rules() if r["id"] in ids]  # as they are now, not as they were when drawn or asked about
    for r in found:
        delete(r) if action == "delete" else pause(r, action == "pause")
    return partial(put_back, action, found)


def put_back(action: str, found: list[dict]) -> None:
    for r in found:
        _add(r) if action == "delete" else pause(r, r["paused"])
