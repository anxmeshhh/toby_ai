"""End-of-day wrap: three lines about today and tomorrow, at a time you choose. Off until you turn it on.

    "wrap up my day at 6 pm"     → on, every day at that time (also in /settings)
    "wrap up my day"             → right now
    "turn off the day wrap"      → off

    Done today: adding to 'ideas', opening spotify. 12 things in all.
    Still open: task 3, summarize my mail; the tea timer.
    Tomorrow starts with: 09:00-09:15 Standup.

The facts come from the action log, the task table, work mode, your reminders and your calendar, without the AI.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
import textwrap

from . import buddy, chat, private, reminders, tasks, tools, work

log = logging.getLogger("toby.wrap")
DEFAULT = "18:00"
_WRAP = r"(?:the |my )?(?:end[- ]of[- ])?day wrap(?:[- ]up)?"
NOW = re.compile(rf"(?:wrap up (?:my|the) day|(?:give me |show me |do )?{_WRAP})(?: now)?")
ON = re.compile(rf"(?:wrap up (?:my|the) day|(?:turn on|start|do|give me|set) {_WRAP})(?: every day)?"
                r"(?: (?:at|for|to) (?P<at>.+?))?(?: every day)?")
OFF = re.compile(rf"(?:turn off|stop|disable) {_WRAP}|stop wrapping up my day|(?:turn )?{_WRAP} off")


def clock(text: str, evening: int = 12) -> str:
    """"6", "6 pm", "6:30pm" and "18:30" as "18:30"; "" if it isn't a time.
    evening: an hour below this, without am or pm, means the one after noon."""
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d\d))? ?(am|pm|a\.m|p\.m|o'?clock)?", text.strip().lower())
    if not m:
        return ""
    hour, minute, half = int(m[1]), int(m[2] or 0), (m[3] or "")[:1]
    if half in ("a", "p") and 1 <= hour <= 12:
        hour = hour % 12 + 12 * (half == "p")
    elif 1 <= hour < evening and not (half == "" and m[1].startswith("0")):  # "06:30" is the morning
        hour += 12
    if hour > 23 or minute > 59:
        return ""
    return "23:59" if hour == minute == 0 else f"{hour:02}:{minute:02}"  # midnight ends this day, not the next


def set_time(cfg: dict, at: str) -> str:
    """Turn the wrap on (at "18:00") or off (at ""). The caller saves the settings. Returns what to say."""
    cfg["day_wrap"] = at
    if not at:
        return "Okay, no more end-of-day wrap."
    if f"{dt.datetime.now():%H:%M}" >= at:
        buddy.once_today(f"wrap {at}")  # that time has passed, so it isn't due any more
        return f"I'll wrap up your day at {at}, starting tomorrow."
    return f"I'll wrap up your day at {at}, every day I'm awake."


def due(cfg: dict) -> bool:
    """True once a day, at the first look after the time you chose."""
    at = cfg.get("day_wrap")
    return bool(at) and f"{dt.datetime.now():%H:%M}" >= at and buddy.once_today(f"wrap {at}")


def still_open(runner) -> list[str]:
    """What isn't finished yet: tasks, things Toby is watching, timers."""
    mine = tasks.current()
    left = [f"task {t.id}, {textwrap.shorten(t.text, 50, placeholder='…')}"
            for t in (runner.active() if runner else []) if t is not mine]
    failed = [f"task {t.id}, {textwrap.shorten(t.text, 50, placeholder='…')} (it didn't work)"
              for t in (runner.tasks if runner else []) if t.status == "failed" and t is not mine]
    return left + failed[-3:] + [f"the {t.label} timer" for t in tools.active_timers()]


def coming() -> str:
    """What you set for tomorrow yourself: reminders, and what you said comes next in a project you worked on today."""
    day = dt.date.today() + dt.timedelta(days=1)
    mine = [f"{dt.datetime.fromtimestamp(i['at']):%H:%M} {i['text']}" for i in sorted(reminders.saved(), key=lambda i: i["at"])
            if dt.date.fromtimestamp(i["at"]) == day]
    return (f"Reminders tomorrow: {'; '.join(mine[:5])}. " if mine else "") + "".join(
        f"Next in {s.name}: {s.next.rstrip('.')}. " for s in work.sessions(dt.date.today()) if s.next)


def tomorrow(cfg: dict) -> str:
    """The first thing in your calendar. "" if it isn't connected, or you set it to Ask or Off."""
    agenda = None if private.on() else tools.TOOLS.get("calendar_agenda")
    if not agenda or tools.permission("calendar_agenda", cfg) != "auto":
        return ""
    day = dt.date.today() + dt.timedelta(days=1)
    try:
        found = agenda["fn"](day.isoformat()).splitlines()
    except Exception:  # offline, or the sign-in ran out: the other two lines still count
        log.info("no calendar for the wrap", exc_info=True)
        return "I couldn't reach your calendar for tomorrow."
    if found[0].startswith("nothing"):
        return "Nothing in your calendar tomorrow."
    first = next((line for line in found if " all day " not in line), found[0])
    return f"Tomorrow starts with: {' '.join(first.split()[3:])}."  # without "Tue 5 Mar"


def lines(cfg: dict, left: list[str]) -> str:
    done = buddy.done_today()
    names = list(dict.fromkeys(textwrap.shorten(a["what"], 60, placeholder="…") for a in done if a["changed"])) \
        or list(dict.fromkeys(textwrap.shorten(a["what"], 60, placeholder="…") for a in done))
    out = [f"Done today: {', '.join(names[-3:])}." + (f" {len(done)} things in all." if len(done) > 3 else "")
           if done else "A quiet day: nothing done by me today.",
           f"Still open: {'; '.join(left)}." if left else "Nothing left open.", tomorrow(cfg), coming().strip()]
    looked, unsure = sum(a.get("checked") is True for a in done), [textwrap.shorten(a["what"], 60, placeholder="…") for a in done if buddy.unsure(a)]
    if looked:
        out[0] += f" {looked} of them I looked at again, and they're right."
    if unsure:
        out[0] += f" I couldn't check: {', '.join(dict.fromkeys(unsure[-3:]))}."
    decided = [d for s in work.sessions(dt.date.today()) for d in s.decided]
    out.insert(1, f"You decided: {'; '.join(decided[-5:])}." if decided else "")
    return "\n".join(line for line in out if line)


def deliver(cfg: dict, left: list[str]) -> None:
    """Reads the calendar, so never on the UI thread."""
    buddy.notify(lines(cfg, left), "wrap", asked=True)
    if cfg.get("day_chat"):
        chat.end_of_day()


def understand(t: str) -> tuple[str, str] | None:
    """("now" / "on" / "off" / "ask", time) for a request (normalized text), or None."""
    if OFF.fullmatch(t):
        return "off", ""
    if NOW.fullmatch(t):
        return "now", ""
    m = ON.fullmatch(t)
    if not m:
        return None
    at = clock(m["at"]) if m["at"] else DEFAULT
    return ("on", at) if at else ("ask", "")
