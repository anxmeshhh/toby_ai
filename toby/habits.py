"""Notices what you ask for again and again, and offers to do it by himself: "You asked me for this three times around 9:00.
Shall I do it every day at 9:00?"

The third time counts: the same thing on three different days within two weeks, at about the same time of day. He looks it up in
his own log (buddy.actions), so nothing new is kept, and the AI isn't asked. Your yes makes an ordinary rule (automations.py):
you can see it, pause it and delete it. Each thing is offered only once, ever. Off together with "learn" in /settings.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import time
from functools import partial

from . import automations, buddy, private, recipes, tasks, tools

KIND = "habit"
OFTEN, LOOK_BACK = 3, 14  # on so many different days, of the last so many
AROUND = 30  # minutes earlier or later is still about the same time
STEP = 5  # a rule starts at 9:00 or 9:05, never at 9:03
# What makes sense while nobody asked: it needs no window, no copied text and no question.
# shortcut: by hand, and only for a time of day; "whenever I open VS Code" you still say yourself
ALONE = {"open_app", "open_web", "open_path", "vscode_open", "play_song", "pc_setting", "window_setup", "media_keys"}


def look(did: list[tuple[str, dict, str]], cfg: dict) -> None:
    """A request of yours just went well. did: its steps, as (skill, args, what it says in the log)."""
    did, task = [d for d in did if d[0] not in recipes.LOOKUPS], tasks.current()
    if not did or not cfg.get("learn") or private.quiet() or task and (task.afar or task.back or task.secret):
        return
    if not all(name in ALONE and (name != "media_keys" or args.get("action") == "set_volume")
                          and not tools.needs_ok(name, args, cfg) for name, args, _ in did):
        return
    key = "habit " + hashlib.sha1("\n".join(what for *_, what in did).encode()).hexdigest()  # words of yours aren't kept twice
    if buddy.did_ever(key) or not buddy.may_offer(KIND):
        return
    start = usual([what for *_, what in did], time.time())
    steps = [{"tool": name, "args": args} for name, args, _ in did]
    if not start or any([(s["tool"], s["args"]) for s in r["steps"]] == [(s["tool"], s["args"]) for s in steps] for r in automations.rules()):
        return
    try:
        rule = automations._prepare({"action": "add", "trigger": "time", "value": start, "steps": steps})["rule"]
    except (tools.ToolError, TypeError):  # it can't be a rule, so there's nothing to offer
        return
    buddy.send(buddy.Message(f"You asked me for this {OFTEN} days at about the same time. Shall I do it by myself, {automations.words(rule)}?", KIND, False,
                             button=("Do it every day", partial(_accept, rule)), by_word=True, ready=lambda: buddy.once(key)))


def usual(whats: list[str], now: float) -> str:
    """The earliest time of day all of this was done around now, today and on enough other days, like "09:00". "" when it wasn't."""
    today, found = dt.datetime.fromtimestamp(now), {}
    for a in buddy.actions():
        when = dt.datetime.fromtimestamp(a["when"])
        apart = (when.hour - today.hour) * 60 + when.minute - today.minute  # shortcut: around midnight it's never the same time
        if a["ok"] and a["what"] in whats and a["task"] and not a["task"].startswith("Rule: ") and not a["undone"] \
                and 0 < (today.date() - when.date()).days < LOOK_BACK and abs(apart) <= AROUND:
            found.setdefault(when.date(), []).append((a["what"], apart))
    apart = [min(gap for _, gap in done) for done in found.values() if {what for what, _ in done} == set(whats)]
    if len(apart) < OFTEN - 1:
        return ""
    minutes = today.hour * 60 + today.minute + min(0, *apart)
    return "{:02d}:{:02d}".format(*divmod(minutes // STEP * STEP, 60))


def _accept(rule: dict) -> str:
    automations._add(rule)
    buddy.record(f"saving the rule {automations.words(rule)}", partial(automations.delete, rule), tool="automation", allowed="you")
    return f"Okay, {automations.when(rule)}, starting tomorrow. It's on the Automations page, and \"undo that\" takes it away."
