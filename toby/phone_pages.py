"""The pages of the phone, from the same places as the HUD's. Only to read: a page changes nothing.

    rows("Schedule", …) -> [{"in": "Timers and reminders", "text": "Tea", "note": "", "ends": …, "total": …}, …]

Each row says under which heading it goes ("in"), what it is ("text") and a little more ("note"). What a page has besides
that: docs/learn/phone.md. Log and Memory are private, so they need a permission of their own, see needs().
Never on a page: keys, mail addresses, answers and results (they can quote a file), anything you said off the record.
"""

from __future__ import annotations

import re
import time

from . import (
    automations,
    buddy,
    coding,
    config,
    hud_pages,
    living,
    memory,
    recipes,
    reminders,
    setups,
    tasks,
    tools,
)
from .apps import ready
from .clips import KEY

MOST = 200  # rows under one heading, the newest
LONGEST = 500  # characters
RISKS = {"read": "Looks things up, harmless", "write": "Changes things", "sensitive": "Sensitive, never on its own"}
MAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def rows(name: str, cfg: dict, done: list[tasks.Task], muted: bool) -> list[dict]:
    """done: the jobs that are over and may be shown."""
    made = PAGES[name](cfg, done, muted)
    return [{**row, "text": clean(row["text"]), "note": clean(row["note"])} for row in made]


def needs(name: object) -> str:
    """What a phone must be allowed to for this page, see phones.MAY."""
    return "private" if name in ("Log", "Memory") else "jobs"


def clean(text: object) -> str:
    text = " ".join(str(text)[:4 * LONGEST].split())
    text = MAIL.sub("(a mail address)", KEY.sub("(a key)", text))
    return text if len(text) <= LONGEST else text[:LONGEST - 1] + "…"


def _row(where: str, text: object, note: object = "", **more) -> dict:
    return {"in": where, "text": text, "note": note, **more}


def _name(skill: str) -> str:
    return skill.replace("_", " ").capitalize()


def _jobs(cfg, done, muted) -> list[dict]:
    """The jobs themselves come as `job`."""
    out = [_row("Watching", w.what, since=w.created) for w in tasks.watches.active() if not w.private]
    for item in living.items():
        out.append(_row("Kept up to date", item["name"], item["note"] or living.about(item), last=item["last"], on=not item["paused"]))
    out += [_row("Automatic", automations.words(r), on=not r["paused"]) for r in automations.rules()[::-1]]
    out += [_row("Claude Code", s["branch"], f"{coding.state_word(s)}, {s['commits']} commit{'s' * (s['commits'] != 1)}")
            for s in coding.states()[::-1]]
    return out


def _schedule(cfg, done, muted) -> list[dict]:
    now, where = time.time(), "Timers and reminders"
    out = [_row(where, "a timer from private mode" if reminders.secret(t.id) else t.label, ends=t.ends, total=t.total) for t in reminders.timers()]
    out += [_row(where, i["text"], ends=i["at"], total=0) for i in reminders.saved() if not reminders.secret(i["id"])]
    out += [_row("Automatic", r["does"], ends=at, total=0) for r in automations.rules() if (at := automations.next_at(r, now))]
    return sorted(out, key=lambda r: r["ends"]) + [_row("Done since he started", t.text, t.status, when=t.finished) for t in done[:-MOST - 1:-1]]


def _permissions(cfg, done, muted) -> list[dict]:
    """can: what the phone may change it to. Only stricter."""
    out = []
    for risk, title in RISKS.items():
        for name in tools.names(cfg):
            if tools.skill_risk(name) == risk:
                out.append(_row(title, _name(name), skill=name, now=tools.permission(name, cfg), can=list(tools.stricter(name, cfg))))
    return out


def _memory(cfg, done, muted) -> list[dict]:
    """Not what he answered: that can quote a file or a mail."""
    out = [_row(f["section"], f["fact"], f.get("added", ""), number=n) for n, f in enumerate(memory.facts(), 1)][-MOST:]
    for it in memory.chats()[:-MOST - 1:-1]:
        out.append(_row("Earlier chats", it["text"].partition("\nToby answered: ")[0].removeprefix("You said: "), it.get("added", "")))
    return out


def _log(cfg, done, muted) -> list[dict]:
    out = [_row("Today", buddy.summary(config.decisions()))]
    for a in buddy.actions()[:-MOST - 1:-1]:
        how = "undone" if a["undone"] else "didn't work" if not a["ok"] else "not confirmed" if buddy.unsure(a) else "done"
        out.append(_row("What he did", a["what"], buddy.ALLOWED.get(a["allowed"], a["allowed"]), when=a["when"], how=how))
    for d in [d for d in config.decisions() if "answered" in d][:-21:-1]:
        out.append(_row("Your last answers", hud_pages.question_text(d), "You said yes" if d.get("ok") else "You said no", when=d["answered"]))
    return out


def _skills(cfg, done, muted) -> list[dict]:
    out = [_row("Try one", r.app, r.example) for r in ready.READY if r.example]
    for r in sorted(recipes.saved().values(), key=lambda r: -r["last"]):
        out.append(_row("Jobs he learned", r["text"], "retired" if recipes.retired(r) else f"worked {r['worked']} of {r['worked'] + r['failed']} times"))
    out += [_row("Your window setups", s["name"], setups.describe(s)) for s in setups.saved().values()]
    return out + [_row("All skills", _name(n), hud_pages.describe(tools.TOOLS[n]), skill=n) for n in tools.names(cfg)]


PAGES = {"Jobs": _jobs, "Schedule": _schedule, "Permissions": _permissions, "Memory": _memory, "Log": _log, "Skills": _skills}
