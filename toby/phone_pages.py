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
    reminders,
    tasks,
)
from .clips import KEY

MOST = 200  # rows under one heading, the newest
LONGEST = 500  # characters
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


def _log(cfg, done, muted) -> list[dict]:
    out = [_row("Today", buddy.summary(config.decisions()))]
    for a in buddy.actions()[:-MOST - 1:-1]:
        how = "undone" if a["undone"] else "didn't work" if not a["ok"] else "not confirmed" if buddy.unsure(a) else "done"
        out.append(_row("What he did", a["what"], buddy.ALLOWED.get(a["allowed"], a["allowed"]), when=a["when"], how=how))
    for d in [d for d in config.decisions() if "answered" in d][:-21:-1]:
        out.append(_row("Your last answers", hud_pages.question_text(d), "You said yes" if d.get("ok") else "You said no", when=d["answered"]))
    return out


PAGES = {"Jobs": _jobs, "Schedule": _schedule, "Log": _log}
