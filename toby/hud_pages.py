"""The control room's other pages, one per tab in the header.

    SKILLS     every tool Toby has, the selected one in detail, how Toby is wired
               (brain, backups, ears, voice, memory, search), live transcript, handoffs,
               your saved window setups, and the recipes Toby learned
    APPROVALS  questions waiting on you, the request in detail with Approve / Deny,
               decisions today by hour, the safety rules, and Permissions: Ask / Auto /
               Off for every skill
    TASKS      the command box with counts, and the board: queued, running, needs you,
               watching, done
    SCHEDULE   timers, today on a 24-hour timeline, the session log
    USAGE      tokens today / 7 days / month / pace, daily tokens by model, limits,
               per-model table, the monthly budget
    CONNECTIONS  your accounts: connected or not, what Toby may do there, Connect / Disconnect
    LOG        today in one paragraph, and everything Toby did: when, for what, who allowed it,
               UNDO while that's possible; Export
    MEMORY     what Toby learned about you: when, and what you said; BOX (work, personal,
               any), FIX, and DELETE with UNDO;
               and the earlier conversations it can recall: DELETE, FORGET ALL

Each page has `static_<page>(h, box)` (panels, drawn once) and `live_<page>(h, t)`
(everything that changes, drawn every frame). `h` is the Hud; colors are read from
the theme module each time so personal colors apply everywhere.
"""

from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import math
import threading
import time

from . import (
    automations,
    buddy,
    chat,
    coding,
    config,
    details,
    finder,
    history,
    kokoro,
    limits,
    living,
    phonon,
    recipes,
    second,
    semantic,
    setups,
    shield,
    steps,
    tasks,
    theme,
    timing,
    tools,
    verify,
)
from . import hud as H
from .apps import ready

BADGE = {verify.VERIFIED: "CHECKED", verify.UNVERIFIED: "NOT CONFIRMED", verify.PARTLY: "PARTLY DONE", verify.CHECK_FAILED: "DIDN'T WORK"}

GROQ_FREE_DAILY = 200_000  # Groq's free tier for gpt-oss-120b, tokens per day


def cols(x1: int, x2: int, ratios, gap: int) -> list[tuple[int, int]]:
    """Split [x1, x2] into columns by ratio, with gaps between them."""
    room, out, x = x2 - x1 - gap * (len(ratios) - 1), [], x1
    for r in ratios:
        out.append((int(x), int(x + room * r)))
        x += room * r + gap
    return out


def k(n: float) -> str:
    """12400 → 12.4K, 1250000 → 1.25M."""
    n = float(n)
    return f"{n / 1e6:.2f}M" if n >= 1e6 else f"{n / 1e3:.1f}K" if n >= 1e3 else f"{n:.0f}"


def describe(spec: dict) -> str:
    return spec["schema"]["function"]["description"]


def risk(tool: str) -> tuple[str, str]:
    return {"power": ("HIGH", H.RED), "run_command": ("HIGH", H.RED)}.get(tool, ("MEDIUM", H.AMBER))


def short_model(name: str) -> str:
    return str(name).split("/")[-1]


def lines(h, x, y, text, size, color, width, font=None, tag="live"):
    """Wrapped text; returns its bottom edge."""
    item = h._text(x, y, text, size, color, font=font, tag=tag)
    h.c.itemconfigure(item, width=width)
    return h.c.bbox(item)[3]


def chip(h, x, y, text, color=None, fill=None, tag="live", spread=True) -> int:
    """A small boxed label; returns its right edge."""
    color = color or theme.ACCENT
    item = h._text(x + 7, y, H.spaced(text) if spread else text, 7, color, "w", font=h.font, tag=tag)
    right = h.c.bbox(item)[2] + 7
    rect = h.c.create_rectangle(x, y - 10, right, y + 10, outline=H.BADGE_LINE if color == theme.ACCENT else color,
                                fill=fill or "", tags=tag)
    h.c.tag_lower(rect, item)
    return right


def button(h, x2, y, label, action, primary=True, width=104, height=26, layer="live", tag=None) -> None:
    tag = tag or f"btn_{label}_{int(x2)}"
    width = max(width, h.measure(H.spaced(label), h.px(0.76), h.font) + 16)
    h.c.create_rectangle(x2 - width, y - height / 2, x2, y + height / 2, fill=theme.ACCENT if primary else H.SURFACE,
                         outline=theme.ACCENT, tags=(layer, tag))
    h._text(x2 - width / 2, y, H.spaced(label), h.px(0.76), H.BG if primary else H.TEXT, "center", font=h.font,
            tag=(layer, tag))
    h._bind_once(tag, action)


def header_row(h, x, y, names_x, size=7) -> None:
    for name, nx, anchor in names_x:
        h._text(nx, y, H.spaced(name), size, H.DIM, anchor, font=h.font)


# ------------------------------------------------------------------ skills -----------

def static_skills(h, C) -> None:
    x1, y1, x2, y2 = C
    g = int(h.size[0] * 0.012)
    (a0, a1), (b0, b1), (c0, c1) = cols(x1, x2, (0.28, 0.42, 0.30), g)
    mid, low = y1 + int((y2 - y1) * 0.5), y1 + int((y2 - y1) * 0.78)
    h.pbox = {"list": (a0, y1, a1, y2), "detail": (b0, y1, b1, mid - g // 2),
              "transcript": (b0, mid + g // 2, b1, low - g // 2), "setups": (b0, low + g // 2, b1, y2),
              "chart": (c0, y1, c1, y1 + int((y2 - y1) * 0.56)), "handoffs": (c0, y1 + int((y2 - y1) * 0.56) + g, c1, low - g // 2),
              "recipes": (c0, low + g // 2, c1, y2)}
    for key, title in (("list", "SKILLS"), ("detail", "SKILL DETAIL"), ("transcript", "LIVE TRANSCRIPT"),
                       ("setups", "YOUR SETUPS"), ("chart", "HOW TOBY IS WIRED"), ("handoffs", "HANDOFFS"),
                       ("recipes", "WHAT TOBY LEARNED")):
        h._panel(h.pbox[key], title)


def asks_first(name: str, cfg: dict) -> bool:
    """Whether this skill asks first, always or for some of its actions."""
    mode = tools.permission(name, cfg)
    return mode == "ask" or (mode == "auto" and bool(tools.TOOLS.get(name, {}).get("confirm")))


def live_skills(h, t) -> None:
    ov, B = h.ov, h.pbox
    results = list(ov.results) if ov else []
    times = list(ov.result_times) if ov else []
    used: dict[str, int] = {}
    last: dict[str, tuple[float, str]] = {}
    for (name, _args, result), when in zip(results, times):
        used[name] = used.get(name, 0) + 1
        last[name] = (when, str(result))
    table = {n: tools.TOOLS[n] for n in tools.names(h.cfg)}
    names = list(table)
    sel = h.sel_skill if h.sel_skill in table else names[0]

    x1, y1, x2, y2 = B["list"]
    asks = [n for n in names if asks_first(n, h.cfg)]
    h._badge(B["list"], f"{len(names)} SKILLS", theme.ACCENT)
    y = y1 + 50
    row = max(40, min(56, (y2 - y1 - 90) // max(1, len(names))))
    for name in names:
        if y + row > y2 - 34:
            break
        on = name == sel
        tag = f"skill_{name}"
        h.c.create_rectangle(x1 + 6, y, x2 - 6, y + row - 4, fill=H.SURFACE if on else H.PANEL, width=0,
                             tags=("live", tag))
        h._text(x1 + 18, y + 8, H.spaced(name.replace("_", " ").upper()), 9, theme.TITLE if on else H.TEXT, font=h.font,
                tag=("live", tag))
        status, color = (("OFF", H.RED) if tools.permission(name, h.cfg) == "off" else
                         ("ASKS FIRST", H.AMBER) if asks_first(name, h.cfg) else
                         (f"USED {used[name]}×", theme.ACCENT) if used.get(name) else ("READY", H.DIM))
        h._text(x2 - 18, y + 9, H.spaced(status), 7, color, "ne", font=h.font, tag=("live", tag))
        if row >= 48:
            h._text(x1 + 18, y + 28, h.fit(describe(table[name]), 8, x2 - x1 - 36), 8, H.DIM, tag=("live", tag))
        h._bind_once(tag, lambda n=name: setattr(h, "sel_skill", n))
        y += row
    h._text(x1 + 18, y2 - 16, H.spaced(f"{len(used)} USED  ·  {len(asks)} ASK FIRST  ·  {len(names) - len(used)} "
                                       "IDLE"), 7, H.DIM, "sw", font=h.font)

    x1, y1, x2, y2 = B["detail"]
    spec = table[sel]
    h._badge(B["detail"], sel.replace("_", " ").upper(), theme.ACCENT)
    big = h._text(x1 + 18, y1 + 44, h.scramble("skill", sel.replace("_", " ").upper()), 19, theme.TITLE, font=h.font)
    status = "OFF" if tools.permission(sel, h.cfg) == "off" else "ASKS FIRST" if asks_first(sel, h.cfg) else "IN USE" if sel in used else "READY"
    h._text(h.c.bbox(big)[2] + 12, y1 + 66, H.spaced(status), 7, theme.ACCENT, font=h.font)
    h.c.create_line(x1 + 18, y1 + 92, x2 - 18, y1 + 92, fill=H.LINE, tags="live")
    h._text(x1 + 18, y1 + 102, H.spaced("WHAT IT DOES"), 7, H.DIM, font=h.font)
    bottom = lines(h, x1 + 18, y1 + 120, describe(spec), 11, H.TEXT, x2 - x1 - 36)
    params = spec["schema"]["function"]["parameters"]["properties"]
    stats = [("CALLS", str(used.get(sel, 0))),
             ("LAST USED", H.ago(time.time() - last[sel][0]) + " ago" if sel in last else "never"),
             ("ASKS FIRST", "yes" if asks_first(sel, h.cfg) else "no"), ("INPUTS", str(len(params)))]
    y = bottom + 16
    cw = (x2 - x1 - 36) / 4
    for i, (label, value) in enumerate(stats):
        x = x1 + 18 + i * cw
        h.c.create_line(x, y, x + cw - 12, y, fill=H.LINE, tags="live")
        h._text(x, y + 8, H.spaced(label), 7, H.DIM, font=h.font)
        h._text(x, y + 24, value, 12, H.TEXT, font=h.mono)
    y += 62
    if params and y + 40 < y2:
        h._text(x1 + 18, y, H.spaced("INPUTS"), 7, H.DIM, font=h.font)
        x = x1 + 80
        for p in params:
            if x + 90 > x2:
                break
            x = chip(h, x, y + 6, p) + 8
        y += 30
    if sel in last and y + 46 < y2:
        h._text(x1 + 18, y, H.spaced("LAST RESULT"), 7, H.DIM, font=h.font)
        h._text(x1 + 18, y + 16, h.fit(last[sel][1].replace("\n", "  "), 9, x2 - x1 - 36, h.mono), 9, H.TEXT, font=h.mono)

    x1, y1, x2, y2 = B["transcript"]
    h._badge(B["transcript"], "STREAMING", theme.ACCENT)
    rows = list(h.activity)[: max(1, int((y2 - y1 - 80) / 22))][::-1]
    y = y1 + 54
    for when, tag, text, _color, _link in rows:
        h._text(x1 + 18, y, time.strftime("%H:%M:%S", time.localtime(when)), 9, H.DIM, font=h.mono)
        h._text(x1 + 104, y, ">", 9, theme.ACCENT, font=h.mono)
        h._text(x1 + 124, y, h.fit(f"{tag.title()}: {text}", 9, x2 - x1 - 142, h.mono), 9, H.TEXT, font=h.mono)
        y += 22
    h._text(x1 + 104, y, ">  " + ("_" if int(t * 2) % 2 else " "), 9, theme.ACCENT, font=h.mono)

    _setups(h, B["setups"])
    _recipes(h, B["recipes"])
    _wiring(h, B["chart"])

    x1, y1, x2, y2 = B["handoffs"]
    h._badge(B["handoffs"], f"{len(results)} THIS SESSION", theme.ACCENT)
    if not results:
        h._text(x1 + 18, y1 + 56, "Each time I use a skill, it's handed off here.", 9, H.DIM)
    y = y1 + 52
    for (name, args, result), when in list(zip(results, times))[::-1]:
        if y + 38 > y2 - 6:
            break
        first = h._text(x1 + 18, y, H.spaced("TOBY"), 8, theme.TITLE, font=h.font)
        to = h._text(h.c.bbox(first)[2] + 6, y + 1, "to", 8, H.DIM)
        h._text(h.c.bbox(to)[2] + 6, y, H.spaced(name.replace("_", " ").upper()), 8, theme.ACCENT, font=h.font)
        h._text(x2 - 18, y, H.ago(time.time() - when) + " ago", 8, H.DIM, "ne")
        made = H.card_for_result(name, args, str(result))
        summary = made[1] if made else str(result).split("\n")[0]
        h._text(x1 + 18, y + 17, h.fit(summary, 9, x2 - x1 - 36), 9, H.TEXT)
        h.c.create_line(x1 + 12, y + 37, x2 - 12, y + 37, fill=H.LINE, tags="live")
        y += 44


def _links(h, x2, y, links) -> float:
    """Small text buttons, right to left from x2: [(tag, label, action)]. Returns their left edge."""
    for tag, label, action in links:
        item = h._text(x2, y, H.spaced(label), 7, theme.ACCENT, "ne", font=h.font, tag=("live", tag))
        h._bind_once(tag, action)
        x2 = h.c.bbox(item)[0] - 14
    return x2


def type_for_you(h, text: str) -> None:
    """Put a half-finished command in Toby's own box, on the overview, for you to complete."""
    h.set_page("overview")
    if h.entry:
        h.entry.delete(0, "end")
        h.entry.insert(0, text)
        h.entry.focus_set()


def _setups(h, box) -> None:
    """The window setups you saved: bring back, rename, delete."""
    x1, y1, x2, y2 = box
    have = setups.saved()
    h._badge(box, f"{len(have)} SAVED", theme.ACCENT)
    if not have:
        lines(h, x1 + 18, y1 + 48, "Say \"save this as study mode\" and I'll remember which windows are open and "
              "where. \"Study mode\" brings them back.", 9, H.DIM, x2 - x1 - 36)

    def delete(name):
        what = setups.delete(name)
        buddy.record(what.replace("deleted", "deleting", 1), buddy.take_undo(), tool="window_setup")

    # shortcut: shows as many as fit; "what setups do I have" names them all
    for i, (key, setup) in enumerate(have.items()):
        y = y1 + 48 + i * 24
        if y + 18 > y2 - 6:
            break
        name = setup["name"]
        tag = key.encode().hex()  # Tk reads signs like & and ! in a tag as "and" and "not"
        left = _links(h, x2 - 18, y + 2, [
            (f"setdel_{tag}", "DELETE", lambda n=name: delete(n)),
            (f"setren_{tag}", "RENAME", lambda n=name: type_for_you(h, f"rename {n} to ")),
            (f"setrun_{tag}", "BRING BACK", lambda k=key: h.ov and h.ov._submit(f"bring back the {k} setup"))])
        item = h._text(x1 + 18, y, h.fit(name, 10, (left - x1) * 0.45), 10, H.TEXT)
        after = h.c.bbox(item)[2] + 12
        h._text(after, y + 1, h.fit(setups.describe(setup), 9, left - after - 8), 9, H.DIM)


def _recipes(h, box) -> None:
    """Jobs Toby can do without the AI: the ones it learned (how often each worked, and Delete), and the
    ready-made ones, one chip per app; a click puts an example in the box for you to finish."""
    x1, y1, x2, y2 = box
    x = x1 + 18
    y = first = y1 + 48
    for r in [r for r in ready.READY if r.example]:
        tag = f"ready_{r.app.replace(' ', '_')}"
        right = chip(h, x, y, r.app.upper(), tag=("live", "ready", tag))
        if right > x2 - 12:  # a new line
            h.c.move(tag, x1 + 18 - x, 24)
            right, y = right + x1 + 18 - x, y + 24
        h._bind_once(tag, lambda e=r.example: type_for_you(h, e))
        x = right + 6
    h.c.move("ready", 0, y2 - 18 - y)  # at the bottom; what it learned gets the room above
    y2 -= y - first + 30
    have = recipes.saved()
    h._badge(box, f"{len(have)} RECIPES", theme.ACCENT)
    if h.cfg.get("show_me") and h.ov:
        left = _links(h, x2 - 18, y1 + 50, [("show_me", "SHOW ME", h.ov.show_me)])
        h._text(x1 + 18, y1 + 48, h.fit("Do a job once, and I'll note the buttons you click.", 9, left - x1 - 24), 9, H.DIM)
        y1 += 24
    if not have and y2 - y1 > 100:  # a small screen has only room for the chips
        lines(h, x1 + 18, y1 + 48, "When a job with a few steps works, I remember the steps. Next time it's faster, "
              "and needs no AI.", 9, H.DIM, x2 - x1 - 36)
    # shortcut: shows as many as fit, last used first; the rest can be deleted in recipes.json
    for i, (key, r) in enumerate(sorted(have.items(), key=lambda kv: -kv[1]["last"])):
        y = y1 + 48 + i * 24
        if y + 18 > y2 - 6:
            break
        left = _links(h, x2 - 18, y + 2, [(f"recdel_{key.encode().hex()}", "DELETE", lambda k=key: recipes.delete(k))])
        off = recipes.retired(r)
        note = h._text(left, y + 1, "retired" if off else "new" if not r["worked"] + r["failed"] else f"worked {r['worked']} of {r['worked'] + r['failed']}", 8,
                       H.DIM, "ne", font=h.mono)
        h._text(x1 + 18, y, h.fit(r["text"], 10, h.c.bbox(note)[0] - x1 - 30), 10, H.DIM if off else H.TEXT)


def _wiring(h, box) -> None:
    """Toby's parts as an org chart: the brain on top, everything it routes to below."""
    from . import brain as brain_mod

    x1, y1, x2, y2 = box
    ov, cfg = h.ov, h.cfg
    model = cfg.get("model", "openai/gpt-oss-120b")
    b1 = brain_mod.BACKUP.get(model, "")
    b2 = brain_mod.BACKUP.get(b1, "")
    br = ov.assistant.brain if ov and getattr(ov, "assistant", None) else None
    on_backup = bool(br and br.backup_model and time.time() < br.backup_until)
    busy = any(tk.status == "running" for tk in (ov.runner.tasks if ov else []))
    rec = bool(ov and ov.recorder.recording)
    top = ("TOBY", "BACKUP ACTIVE" if on_backup else "WORKING" if busy else "READY", short_model(model))
    kids = [("EARS", "OFF" if not cfg.get("voice_input", True) else "LISTENING" if rec else "READY", "whisper"),
            ("VOICE", "MUTED" if ov and ov.muted else "SPEAKING" if h.mood == "talking" else "READY", "windows voice"),
            ("MEMORY", f"{h.facts} FACTS", "about-you.md"),
            ("BACKUP", "IN USE" if on_backup and br.backup_model == b1 else "STANDBY", short_model(b1) or "none"),
            ("BACKUP 2", "IN USE" if on_backup and br.backup_model == b2 else "STANDBY", short_model(b2) or "none"),
            ("SEARCH", "READY" if semantic.available() else "OFF", "bge-small")]
    h._badge(box, "1 BRAIN, 6 PARTS", theme.ACCENT)
    w = x2 - x1
    nw, nh = min(140, (w - 60) / 3), max(50, -h.px(3.1))
    cx = (x1 + x2) / 2
    ty = y1 + 84
    room = y2 - y1 - 84 - 40
    row1, row2 = ty + room * 0.42, ty + room * 0.78
    xs = [cx - nw - 14, cx, cx + nw + 14]

    def node(x, y, title, status, sub, lead=False):
        color = H.AMBER if status in ("BACKUP ACTIVE", "IN USE", "LISTENING", "SPEAKING") else \
            H.DIM if status in ("OFF", "MUTED", "STANDBY") else theme.ACCENT
        h.c.create_rectangle(x - nw / 2, y - nh / 2, x + nw / 2, y + nh / 2, fill=H.SURFACE if lead else H.BG,
                             outline=theme.ACCENT if lead else H.LINE, tags="live")
        h._text(x, y - nh * 0.28, H.spaced(title), 9, theme.TITLE, "center", font=h.font)
        h._text(x, y + nh * 0.04, H.spaced(status), 6, color, "center", font=h.font)
        h._text(x, y + nh * 0.33, h.fit(sub, 7, nw - 10, h.mono), 7, H.DIM, "center", font=h.mono)

    bus1 = (ty + nh / 2 + row1 - nh / 2) / 2
    bus2 = (row1 + nh / 2 + row2 - nh / 2) / 2
    h.c.create_line(cx, ty + nh / 2, cx, bus1, fill=H.LINE, tags="live")
    h.c.create_line(xs[0], bus1, xs[2], bus1, fill=H.LINE, tags="live")
    for x in xs:
        h.c.create_line(x, bus1, x, row1 - nh / 2, fill=H.LINE, tags="live")
        h.c.create_line(x, bus2, x, row2 - nh / 2, fill=H.LINE, tags="live")
    for gx in ((xs[0] + xs[1]) / 2, (xs[1] + xs[2]) / 2):
        h.c.create_line(gx, bus1, gx, bus2, fill=H.LINE, tags="live")
        h.c.create_oval(gx - 3, bus1 - 3, gx + 3, bus1 + 3, fill=theme.ACCENT, width=0, tags="live")
    h.c.create_line(xs[0], bus2, xs[2], bus2, fill=H.LINE, tags="live")
    node(cx, ty, *top, lead=True)
    for x, part in zip(xs, kids[:3]):
        node(x, row1, *part)
    for x, part in zip(xs, kids[3:]):
        node(x, row2, *part)
    h._text(cx, y2 - 14, h.fit(H.spaced("TOBY ROUTES THE WORK. EACH PART DOES ONE JOB."), 7, x2 - x1 - 36, h.font), 7, H.DIM, "s", font=h.font)


# ------------------------------------------------------------------ approvals --------

WHY = {"automation": "This runs by itself from now on. You can pause or delete it on the Tasks page.",
       "coding_agents": "Each agent can change files in its own copy and run commands. Read every brief.",
       "tell_claude": "Claude Code can change files and run commands. Read the whole message.",
       "reply_here": "A sent message can't be taken back. Check who it goes to and every word.",
       "click_button": "I press this button and no other. What it does is up to the app, so check its name.",
       "web_page": "I do exactly this on that page and nothing else. What the site does with it can't be taken back.",
       "message_contact": "A sent message can't be taken back. Check the name and every word.",
       "send_file": "A sent file can't be taken back. Check who gets it, and that it's the right file.",
       "send_to_phone": "It goes to your own phone, encrypted on the way. Check that it's the right file.",
       "put_file": "The app gets this file. On a web page or in a chat it may be uploaded at once.",
       "type_into": "I type exactly this, only into that window. Enter usually sends it, and that can't be undone.",
       "desktop_doc": "This replaces all of its text. You can undo it while I'm awake, but check the name first.",
       "power": "This can't be undone from here, so I always ask first.",
       "run_command": "PowerShell can change anything on your PC. Read the command before you approve.",
       "open_path": "This file can run a program. Only approve it if you trust where it came from."}
# These hold whatever Permissions says; everything else is set there.
RULES = [("Shut down, restart, sleep, sign out", "ASK"), ("Run a command that changes something", "ASK"),
         ("Press Delete, Pay, Post, Send …", "ASK"), ("Send a picture of a window to the AI", "ASK"),
         ("Open a program or script (.exe, .bat, .ps1 …)", "ASK"), ("Replace a whole document", "ASK"),
         ("Close system processes (explorer, csrss …)", "NEVER")]


def static_approvals(h, C) -> None:
    x1, y1, x2, y2 = C
    g = int(h.size[0] * 0.012)
    (a0, a1), (b0, b1), (c0, c1) = cols(x1, x2, (0.41, 0.29, 0.30), g)
    mid = y1 + int((y2 - y1) * 0.62)
    h.pbox = {"queue": (a0, y1, a1, mid - g // 2), "request": (b0, y1, b1, mid - g // 2),
              "decisions": (a0, mid + g // 2, a1, y2), "rules": (b0, mid + g // 2, b1, y2),
              "permissions": (c0, y1, c1, y2)}
    for key, title in (("queue", "APPROVAL QUEUE"), ("request", "REQUEST"), ("decisions", "DECISIONS"),
                       ("rules", "SAFETY RULES"), ("permissions", "PERMISSIONS")):
        h._panel(h.pbox[key], title)


def question_text(entry: dict) -> str:
    q = entry.get("question", "")
    q = q.removeprefix("Toby wants to: ").removesuffix(". Allow?").strip()
    return q[:1].upper() + q[1:] if q else "Allow this?"


def toggle(h, x, y, label, on, action, color, r=9) -> None:
    """One Ask / Auto / Off choice: a small box with two cut corners. action None = not allowed. r: half its height."""
    w, cut = 50, r / 2
    tag = ("live", action[0]) if action else "live"
    h.c.create_polygon(x, y - r, x + w - cut, y - r, x + w, y - r + cut, x + w, y + r, x + cut, y + r, x, y + r - cut,
                       fill=color if on else H.SURFACE if action else H.PANEL, outline=color if on else H.LINE, tags=tag)
    h._text(x + w / 2, y, H.spaced(label), -round(min(11, r * 1.75)), H.BG if on else H.TEXT if action else H.DIM, "center", font=h.font,
            tag=tag)
    if action:
        h._bind_once(*action)


def _permissions(h, box) -> None:
    x1, y1, x2, y2 = box
    cfg = h.cfg
    names = tools.names(cfg)
    off = sum(tools.permission(n, cfg) == "off" for n in names)
    h._badge(box, f"{off} OFF" if off else "YOU DECIDE", H.RED if off else theme.ACCENT)

    def pick(name, mode):
        tools.set_permission(name, mode, cfg)
        config.save(cfg)

    def reset():
        cfg.update(permissions={}, write_actions=config.DEFAULTS["write_actions"])
        config.save(cfg)

    recent = [d for d in (h.ov.decisions if h.ov else config.decisions()) if "answered" in d][-3:][::-1]
    rows, small = len(names) + len(tools.RISKS), y2 - y1 < 700
    foot = y2 - (44 if small else 122)  # a small screen: the skills need the room of your last answers
    # shortcut: rows shrink to fit, readable up to ~45 skills on a 1080p screen; add scrolling past that
    row = min(34, (foot - y1 - 46) / rows)
    y, size, half = y1 + 46 + row / 2, -round(min(-h.px(0.85), row * 0.95)), min(10, row / 2 - 1)
    for level, title in zip(tools.RISKS, ("LOOKS THINGS UP, HARMLESS", "CHANGES THINGS", "SENSITIVE, NEVER AUTO")):
        h._text(x1 + 18, y, H.spaced(title), -round(min(-h.px(0.6), row * 0.8)), theme.ACCENT, "w", font=h.font)
        y += row
        for name in (n for n in names if tools.skill_risk(n) == level):
            now = tools.permission(name, cfg)
            h._text(x1 + 18, y, h.fit(name.replace("_", " ").capitalize(), size, x2 - x1 - 206), size,
                    H.DIM if now == "off" else H.TEXT, "w")
            for i, (mode, color) in enumerate((("ask", H.AMBER), ("auto", theme.ACCENT), ("off", H.RED))):
                allowed = mode != "auto" or level != "sensitive"
                toggle(h, x2 - 18 - (3 - i) * 54 + 4, y, mode.upper(), now == mode,
                       (f"perm_{name}_{mode}", lambda n=name, m=mode: pick(n, m)) if allowed else None, color, half)
            y += row

    h.c.create_line(x1 + 12, foot, x2 - 12, foot, fill=H.LINE, tags="live")
    if small:
        recent = []
    else:
        h._text(x1 + 18, foot + 8, H.spaced("YOUR LAST ANSWERS"), 7, H.DIM, font=h.font)
    if not recent and not small:
        h._text(x1 + 18, foot + 24, "Nothing asked yet.", 9, H.DIM)
    for i, d in enumerate(recent):
        ok = d.get("ok")
        h._text(x1 + 18, foot + 24 + i * 17, "✓" if ok else "✗", 9, theme.ACCENT if ok else H.RED)
        h._text(x1 + 36, foot + 24 + i * 17, h.fit(question_text(d), 9, x2 - x1 - 100), 9, H.TEXT)
        h._text(x2 - 18, foot + 24 + i * 17, H.ago(time.time() - d["answered"]), 8, H.DIM, "ne", font=h.mono)
    button(h, x2 - 18, y2 - 22, "RESET TO SAFE", reset, primary=False)
    h._text(x1 + 18, y2 - 22, H.spaced("CONNECTIONS") + "  ›", 7, theme.ACCENT, "w", font=h.font,
            tag=("live", "to_connections"))
    h._bind_once("to_connections", lambda: h.set_page("connections"))


MARKS = {"next": "○", "running": "▸", "done": "✓", "failed": "✗", "skipped": "–"}


def plan_of(ov, entry):
    """The plan this waiting question is about, or None."""
    return next((t.plan for t in ov.runner.tasks if t.asking and t.asking[1] is entry.get("args")), None) \
        if ov and entry.get("tool") == "plan" else None


def plan_list(h, plan, x1, y, x2, bottom, rem=0.95, asking=False) -> None:
    """A plan's steps with their progress. SKIP / KEEP works until a step has started.
    asking: your OK is being asked here, so a sensitive step that doesn't fit won't be covered by it."""
    colors = {"next": H.TEXT, "running": theme.ACCENT, "done": H.MINT, "failed": H.RED, "skipped": H.DIM}
    room, size = (bottom - y) / len(plan.steps), h.px(rem)
    high = -size * 1.6  # one line
    for i, s in enumerate(plan.steps):
        color = colors[s.status]
        h._text(x1, y, MARKS[s.status], size, color)
        text, width = f"{i + 1}. {s.what}", x2 - x1 + size * 4.5
        rows = max(1, int(room // high))
        space = width if rows == 1 else width * rows * 0.85  # wrapping wastes some of each line
        if asking and h.measure(text, size) > space and tools.risk_of(s.tool, s.args) == "sensitive":
            s.cut, note = True, " (asks again)"
            text = h.fit(text, size, space - h.measure(note, size)) + note
        low = lines(h, x1 - size * 1.2, y, h.fit(text, size, space), size, color, width + (20 if rows == 1 else 0))
        if s.status in ("next", "skipped"):
            tag = f"skip_{plan.id}_{i}"
            h._text(x2, y + 2, H.spaced("KEEP" if s.status == "skipped" else "SKIP"), h.px(0.66), theme.ACCENT, "ne", font=h.font,
                    tag=("live", tag))
            h._bind_once(tag, lambda s=s: plan.toggle_skip(s))
        y += min(room, max(low - y, high))


def cost(task) -> str:
    """What a task took so far, with its limits: "2m of 10m · 1.2K of 5.0K tokens"."""
    took = H.ago(limits.worked(task)) + (f" of {H.ago(task.max_seconds)}" if task.max_seconds else "")
    used = k(task.tokens) + (f" of {k(task.max_tokens)}" if task.max_tokens else "")
    return took + (f" · {used} tokens" if task.tokens or task.max_tokens else "")


STEP_MARKS = {True: "✔", False: "✖", None: "⏳"}


def card_steps(task) -> tuple[list[list], int]:
    """The steps to list on a task's card, and how many more there are. While a plan is on the card, and
    once the task is finished, only what didn't work."""
    if task.active and not task.plan:
        return steps.shown(task, 5)
    bad = steps.problems(task)
    return bad[-3:], max(0, len(bad) - 3)


def step_list(h, task, x1, y, x2) -> None:
    rows, more = card_steps(task)
    if more:
        h._text(x1, y, f"{more} more", 8, H.DIM)
        y += 16
    for s in rows:
        no = steps.why(s) == steps.SAID_NO
        color = theme.ACCENT if s[1] is None else H.DIM if s[1] or no else H.RED
        h._text(x1, y, STEP_MARKS[s[1]], 8, H.MINT if s[1] else color)
        h._text(x1 + 18, y, h.fit(s[0] + (f": {steps.why(s)}" if steps.why(s) else ""), 8, x2 - x1 - 18), 8, color)
        y += 16


def time_lines(h, task, width) -> list[str]:
    """Where its time went, the longest first: "looking 4.2s · AI thinking 3.1s". Two lines at most."""
    lines: list[str] = []
    for part in filter(None, timing.words(task).split(" · ")):
        longer = f"{lines[-1]} · {part}" if lines else part
        if lines and h.measure(longer, 8) <= width:
            lines[-1] = longer
        elif len(lines) < 2:
            lines.append(h.fit(part, 8, width))
        else:
            break
    return lines


def live_rows(task, most: int) -> list[tuple[str, str, str]]:
    """(status, what, why it didn't work) for the steps on a task's live card: a plan's, or else what it did
    so far. The one running now and those that didn't work go first, then the ones around it."""
    if not task.plan:
        words, bad = {True: "done", None: "running", False: "failed"}, steps.problems(task)
        return [("skipped" if steps.why(s) == steps.SAID_NO else words[s[1]], s[0], steps.why(s) if s in bad else "")
                for s in steps.shown(task, most)[0]]
    plan = [(s.status, s.what) for s in task.plan.steps]
    reasons = {s[0]: steps.why(s) for s in list(task.steps)}
    at = next((i for i, s in enumerate(plan) if s[0] in ("running", "next")), len(plan))
    keep = sorted(range(len(plan)), key=lambda i: (plan[i][0] != "running", plan[i][0] != "failed", abs(i - at)))[:most]
    return [(*plan[i], reasons.get(plan[i][1], "") if plan[i][0] == "failed" else "") for i in sorted(keep)]


def progress(task) -> tuple[int, int]:
    """(steps that worked, steps in all). In all is 0 without a plan: nobody knows how many there will be."""
    if not task.plan:
        return sum(s[1] is True for s in list(task.steps)), 0
    wanted = [s.status for s in task.plan.steps if s.status != "skipped"]
    return wanted.count("done"), len(wanted)


def at_step(task) -> str:
    """"2/5": the step it's at. Without a plan only "2 done": nobody knows how many there will be."""
    done, total = progress(task)
    if not total:
        return f"{done} done" if done else ""
    wanted = [s.status for s in task.plan.steps if s.status != "skipped"]
    at = max((n for n, status in enumerate(wanted, 1) if status != "next"), default=0)
    return f"{at}/{total}" if at else ""


def live_steps(h, task, x1, y, x2, bottom, k: float) -> None:
    """Under the name on a task's live card: a bar with a piece for each step, its number and state, the steps, and
    what you can do. k: how far the card has faded in."""
    def ink(color):
        return H.blend(H.BG, color, k)

    rem, state = -h.px(1), H.STATUS_COLOR.get(task.status, theme.ACCENT)
    colors = {"running": state, "done": H.MINT, "failed": H.RED}
    pieces = [s.status for s in task.plan.steps if s.status != "skipped"] if task.plan else []
    if pieces:  # without a plan nobody knows how many steps there will be, so no bar
        wide, pulse = (x2 - x1 + 3) / len(pieces), 1 if h.still else 0.85 + 0.15 * math.sin(time.time() * 4)
        for n, status in enumerate(pieces):
            color = H.blend(H.LINE, colors[status], pulse if status == "running" and task.working else 1) if status in colors else H.LINE
            h.c.create_rectangle(x1 + n * wide, y, x1 + (n + 1) * wide - 3, y + 5, fill=ink(color), width=0, tags="live")
        y += 5 + 0.3 * rem
    said = f"#{task.id} {H.task_word(task)} {at_step(task)}".strip().upper()
    h._text(x1, y + 0.45 * rem, H.spaced(said), h.px(0.68), ink(state), "w", font=h.font)
    y += 1.1 * rem
    if task_buttons(task):
        high = max(24, 1.42 * rem)
        steer_buttons(h, task, x1, bottom - high, x2, bottom, "card", k, h.px(0.72))
        bottom -= high + 0.3 * rem
    size, line = h.px(0.92), 1.2 * rem
    room = max(0, int((bottom - y) // line))  # in lines
    rows = live_rows(task, room)
    if room > 1 + task.active and any(status == "failed" and why for status, _, why in rows):
        rows = live_rows(task, room - 1)  # leave a line to say why
    if not rows and task.status == "running":
        rows = [("running", "Thinking…", "")]
    spare = room - len(rows)
    for status, what, why in rows:
        if status == "running" and not task.active:
            status = "skipped"  # it was stopped in the middle of this one
        y += line
        h._text(x1, y - line / 2, "·" if status == "next" else MARKS[status], h.px(0.8), ink(colors.get(status, H.DIM)), "w")
        h._text(x1 + 1.2 * rem, y - line / 2, h.fit(what[:1].upper() + what[1:], size, x2 - x1 - 1.2 * rem), size,
                ink({"running": H.TEXT, "failed": H.RED}.get(status, H.DIM)), "w")
        if status == "failed" and why and spare > 0:
            y, spare = y + line, spare - 1
            h._text(x1 + 1.2 * rem, y - line / 2, h.fit(why[:1].upper() + why[1:], size, x2 - x1 - 1.2 * rem), size, ink(H.RED), "w")


def wrapped(h, text: str, size: int, width: float) -> list[str]:
    """The text in lines that fit, with nothing left out, not even a word longer than a line."""
    out, line = [], None
    for word in text.split(" "):
        longer = word if line is None else f"{line} {word}"
        if h.measure(longer, size) <= width:
            line = longer
            continue
        if line is not None:
            out.append(line)
        while len(word) > 1 and h.measure(word, size) > width:
            n = next(n for n in range(len(word) - 1, 0, -1) if n == 1 or h.measure(word[:n], size) <= width)
            out.append(word[:n])
            word = word[n:]
        line = word
    return out + [line or ""]


NOTE = 56  # the height of "Toby says" under the details


def _exactly(h, entry, x1, y, x2, bottom) -> float:
    """The details of a question, all of them; long ones come in parts. Returns where it ends."""
    row, names = -h.px(1.37), -h.px(5)
    if h.ask_lines[0] is not entry or h.ask_lines[1] != x2 - x1:  # measuring is slow, so once per question
        found = [(label if not n else "", line, H.AMBER if label == "Amount" else H.TEXT)
                 for label, value in details.of(entry) for n, line in enumerate(
                     piece for part in value.split("\n") for piece in wrapped(h, part, h.px(1), x2 - x1 - names))]
        h.ask_lines, h.ask_part = (entry, x2 - x1, found), 0
    found = h.ask_lines[2]
    if not found:
        return y
    fits = int((bottom - y) // row)
    if len(found) > fits and h.page == "approvals":  # Toby's own note makes room
        fits = int((bottom + NOTE - y) // row)
    if len(found) > fits:
        fits = max(1, fits - 1)  # "part 1 of 3"
    parts = (len(found) + fits - 1) // fits
    h.ask_part %= parts
    here = found[h.ask_part * fits:(h.ask_part + 1) * fits]
    end = y + row * (len(here) + (parts > 1))
    for n, (label, line, color) in enumerate(here):
        h._text(x1, y + row * (n + 0.5), h.fit(label, h.px(1), names * 0.95), h.px(1), H.DIM, "w")
        h._text(x1 + names, y + row * (n + 0.5), line, h.px(1), color, "w")
    if parts > 1:
        h._text(x1 + names, end - row / 2, f"Part {h.ask_part + 1} of {parts}", h.px(0.9), H.AMBER, "w")
    if h.ask_part == parts - 1 and not shield.on(h.cfg):
        h.read = entry
    return end + 14


def ask_each(h) -> None:
    """Say yes to the job, but keep the question before every risky step."""
    entry = next((e for e in (h.ov.confirm_waiting if h.ov else []) if e.get("shown")), {})
    plan = plan_of(h.ov, entry)
    if plan:
        plan.each = True
        h.ov._answer_confirm(True)


def live_approvals(h, t) -> None:
    ov, B, now = h.ov, h.pbox, time.time()
    waiting = list(ov.confirm_waiting) if ov else []
    x1, y1, x2, y2 = B["queue"]
    h._badge(B["queue"], f"{len(waiting)} WAITING ON YOU" if waiting else "ALL CLEAR",
                 H.AMBER if waiting else theme.ACCENT)
    w = x2 - x1
    cx = [x1 + 18, x1 + 18 + w * 0.19, x1 + 18 + w * 0.38, x2 - 140, x2 - 18]
    header_row(h, x1, y1 + 54, [("FROM", cx[0], "nw"), ("TYPE", cx[1], "nw"), ("REQUEST", cx[2], "nw"),
                                ("RISK", cx[3], "nw"), ("WAITED", cx[4], "ne")])
    y = y1 + 78
    if not waiting:
        lines(h, x1 + 18, y + 8, "Nothing is waiting on you. When I need permission for something risky, it lines "
              "up here, and the request on the right gets Approve and Deny.", 10, H.DIM, w - 36)
    for e in waiting:
        if y + 52 > y2 - 8:
            break
        if e.get("shown"):
            h.c.create_rectangle(x1 + 8, y - 6, x2 - 8, y + 44, fill=H.SURFACE, width=0, tags="live")
        h._text(cx[0], y + 4, h.fit(e.get("task") or "you", 9, cx[1] - cx[0] - 12), 9, theme.TITLE)
        kind = H.spaced((e.get("tool") or "action").replace("_", " ").upper())
        chip(h, cx[1], y + 10, h.fit(kind, 7, cx[2] - cx[1] - 24, h.font), spread=False)
        h._text(cx[2], y, h.fit(question_text(e), 11, cx[3] - cx[2] - 16), 11, H.TEXT)
        h._text(cx[2], y + 20, "On screen now" if e.get("shown") else "Next in line", 8, H.DIM)
        word, color = risk(e.get("tool", ""))
        h._text(cx[3], y + 4, H.spaced(word), 7, color, font=h.font)
        h._text(cx[4], y + 4, H.ago(now - e["asked"]), 9, H.DIM, "ne", font=h.mono)
        y += 52

    x1, y1, x2, y2 = B["request"]
    shown = next((e for e in waiting if e.get("shown")), None)
    if not shown:
        h._badge(B["request"], "NONE", H.DIM)
        lines(h, x1 + 18, y1 + 58, "No request right now. Risky actions always stop here first, so nothing that "
              "can't be undone happens without you.", 10, H.DIM, x2 - x1 - 36)
    else:
        h._badge(B["request"], f"WAITED {H.ago(now - shown['asked'])}", H.AMBER)
        tool = shown.get("tool") or "action"
        right = chip(h, x1 + 18, y1 + 60, tool.replace("_", " ").upper())
        word, color = risk(tool)
        end = h.c.bbox(h._text(x2 - 18, y1 + 60, H.spaced(f"{word} RISK"), 7, color, "e", font=h.font))[0]
        h._text(right + 10, y1 + 60, h.fit(H.spaced("FOR: " + (shown.get("task") or "you").upper()), 7, end - right - 24, h.font), 7,
                H.TEXT, "w", font=h.font)
        plan = plan_of(ov, shown)
        if plan:
            plan_list(h, plan, x1 + 18, y1 + 84, x2 - 18, y2 - 78, asking=True)
            h._text(x1 + 18, y2 - 66, "Your OK covers only what's listed. Anything else asks again.", 8, H.DIM)
            button(h, x1 + 18 + 352, y2 - 30, "ASK EACH", lambda: ask_each(h), primary=False)
        else:
            asked = question_text(shown)
            if details.of(shown):  # everything is in the list below, so the headline may be short
                asked = h.fit(asked, 17, (x2 - x1 - 36) * 1.7, h.body)
            bottom = lines(h, x1 + 18, y1 + 80, h.scramble("ask", asked), 17, theme.TITLE, x2 - x1 - 36, font=h.body)
            y = _exactly(h, shown, x1 + 18, bottom + 12, x2 - 18, y2 - 66 - NOTE)
            if y <= y2 - 48 - NOTE:
                h._text(x1 + 18, y, H.spaced("TOBY SAYS"), 7, theme.ACCENT, font=h.font)
                lines(h, x1 + 18, y + 16, WHY.get(tool, "I ask before anything risky."), 10, H.TEXT, x2 - x1 - 36)
        button(h, x1 + 18 + 110, y2 - 30, "READ ON" if h.unread(shown) else "APPROVE", h.approve)
        button(h, x1 + 18 + 220, y2 - 30, "DENY", lambda: ov._answer_confirm(False), primary=False)
        if details.may_ok_rest(shown):
            wide = h.measure(H.spaced("FOR THIS TASK"), h.px(0.76), h.font) + 16
            button(h, x1 + 18 + 232 + wide, y2 - 30, "FOR THIS TASK", lambda: ov.allow_rest(shown), primary=False, width=wide)
        elif not plan and x2 - x1 > 400:
            h._text(x2 - 18, y2 - 30, "Enter approves, Esc denies", 8, H.DIM, "e")

    x1, y1, x2, y2 = B["decisions"]
    today = dt.date.today()
    done = [d for d in (ov.decisions if ov else config.decisions())
            if "answered" in d and dt.date.fromtimestamp(d["answered"]) == today]
    yes = sum(1 for d in done if d.get("ok"))
    wait = sum(d["answered"] - d["asked"] for d in done) / len(done) if done else 0
    h._badge(B["decisions"], "TODAY", theme.ACCENT)
    stats = [("APPROVED", str(yes), theme.ACCENT), ("DENIED", str(len(done) - yes), H.TEXT),
             ("AVG WAIT", H.ago(wait) if done else "–", H.TEXT), ("ASKED", str(len(done)), H.TEXT)]
    sw = (x2 - x1) * 0.42
    for i, (label, value, color) in enumerate(stats):
        x = x1 + 18 + (i % 2) * sw / 2
        y = y1 + 56 + (i // 2) * (y2 - y1 - 70) / 2
        h.c.create_line(x, y, x + sw / 2 - 14, y, fill=H.LINE, tags="live")
        h._text(x, y + 8, H.spaced(label), 7, H.DIM, font=h.font)
        h._text(x, y + 24, value, 20, color, font=h.mono)
    bx1, bx2, by1, by2 = x1 + 36 + sw, x2 - 18, y1 + 76, y2 - 30
    h._text(bx1, y1 + 56, H.spaced("DECISIONS BY HOUR"), 7, H.DIM, font=h.font)
    counts = [0] * 24
    for d in done:
        counts[dt.datetime.fromtimestamp(d["answered"]).hour] += 1
    top, bw = max(counts + [1]), (bx2 - bx1) / 24
    for hour, n in enumerate(counts):
        bh = max(3, (by2 - by1) * n / top) if n else 3
        color = theme.ACCENT if hour == dt.datetime.now().hour else H.blend(H.PANEL, theme.ACCENT, 0.45 if n else 0.15)
        h.c.create_rectangle(bx1 + hour * bw + 1, by2 - bh, bx1 + (hour + 1) * bw - 2, by2, fill=color, width=0,
                             tags="live")
    for hour, anchor in ((0, "nw"), (12, "n"), (23, "ne")):
        h._text(bx1 + (hour + (0.5 if anchor == "n" else 1 if anchor == "ne" else 0)) * bw, by2 + 6, f"{hour:02d}:00",
                7, H.DIM, anchor, font=h.mono)

    x1, y1, x2, y2 = B["rules"]
    h._badge(B["rules"], "ALWAYS ON", theme.ACCENT)
    y, step = y1 + 52, (y2 - y1 - 60) / len(RULES)
    for text, mode in RULES:
        color = {"ASK": H.AMBER, "NEVER": H.RED}[mode]
        h._text(x1 + 18, y + step / 2, text, 10, H.TEXT, "w")
        half = min(12, step / 2 - 2)
        h.c.create_rectangle(x2 - 88, y + step / 2 - half, x2 - 18, y + step / 2 + half, outline=color, tags="live")
        h._text(x2 - 53, y + step / 2, H.spaced(mode), 7, color, "center", font=h.font)
        h.c.create_line(x1 + 12, y + step, x2 - 12, y + step, fill=H.LINE, tags="live")
        y += step

    _permissions(h, B["permissions"])


# ------------------------------------------------------------------ tasks ------------

def static_tasks(h, C) -> None:
    x1, y1, x2, y2 = C
    g = int(h.size[0] * 0.012)
    top = y1 + max(132, int((y2 - y1) * 0.17))
    foot = top + int((y2 - y1) * 0.55)
    h.pbox = {"command": (x1, y1, x2, top), "board": (x1, top + g, x2, foot)}
    pro = h.cfg.get("pro_mode")
    (a0, a1), (b0, b1) = cols(x1, x2, (0.5, 0.5), g)
    h.pbox["rules"] = (a0, foot + g, a1 if pro else x2, y2)
    h._panel(h.pbox["rules"], "AUTOMATIONS")
    if pro:
        h.pbox["agents"] = (b0, foot + g, b1, y2)
        h._panel(h.pbox["agents"], "CODING AGENTS")
    h._panel(h.pbox["command"], "COMMAND")
    h._panel(h.pbox["board"], "TASK BOARD")
    if h.entry:
        ex2 = x1 + int((x2 - x1) * 0.6)
        ey = y1 + 52
        h.c.create_rectangle(x1 + 18, ey, ex2, ey + 40, fill=H.SURFACE, outline=H.LINE, tags="static")
        h.c.create_window(x1 + 30, ey + 20, window=h.entry, anchor="w", width=ex2 - x1 - 42, tags="static")


def _agents(h, box) -> None:
    x1, y1, x2, y2 = box
    team = coding.states()
    busy = sum(coding.state_word(s) == "busy" for s in team)
    h._badge(box, f"{busy} BUSY" if team else "NONE", theme.ACCENT if busy else H.DIM)
    y, w = y1 + 50, x2 - x1
    if not team:
        h._text(x1 + 18, y, "No agents yet. Try \u201cbuild a dark mode in my project with 3 agents\u201d.", 10, H.DIM)
    for n, s in enumerate(reversed(team)):
        if y + 24 > y2 - 8:
            h._text(x1 + 18, y, f"{len(team) - n} more", 8, H.DIM)
            break
        word = coding.state_word(s)
        color = {"busy": theme.ACCENT, "folder gone": H.RED}.get(word, H.DIM)
        h._text(x1 + 18, y, h.fit(s["branch"], 10, w * 0.24, h.mono), 10, H.TEXT, font=h.mono)
        when = f" {H.ago(time.time() - s['active'])}" if word == "idle" else ""
        h._text(x1 + w * 0.27, y + 1, H.spaced((word + when).upper()), 7, color, font=h.font)
        commit = f"{s['commits']} commit{'s' * (s['commits'] != 1)}, last: {s['commit']}" if s["commits"] else s["brief"]
        h._text(x1 + w * 0.42, y, h.fit(commit, 9, w * 0.54), 9, H.TEXT if s["commits"] else H.DIM)
        tag = f"x_agent:{s['path']}"
        h._text(x2 - 18, y - 2, "×", 11, H.DIM, "ne", tag=("live", tag))
        h._bind_once(tag, lambda path=s["path"]: coding.forget_agent(path))
        y += 26


def _rules(h, box) -> None:
    """Every "whenever X, do Y", newest first."""
    x1, y1, x2, y2 = box
    rules = automations.rules()
    on = sum(not r["paused"] for r in rules)
    h._badge(box, f"{on} ON" if rules else "NONE", theme.ACCENT if on else H.DIM)
    y = y1 + 50
    if not rules:
        h._text(x1 + 18, y, h.fit("No rules yet. Try \u201cwhenever I open VS Code, play lofi\u201d.", 10, x2 - x1 - 36),
                10, H.DIM)

    def change(action, rule):
        verb = {"pause": "pausing", "resume": "resuming", "delete": "deleting"}[action]
        buddy.record(f"{verb} the rule {automations.when(rule)}", automations.change(action, [rule]), tool="automation")

    for n, r in enumerate(reversed(rules)):
        if y + 24 > y2 - 8:
            h._text(x1 + 18, y, f"{len(rules) - n} more", 8, H.DIM)
            break
        h._text(x1 + 18, y, h.fit(automations.words(r), 10, x2 - x1 - 150), 10, H.DIM if r["paused"] else H.TEXT)
        for x, label, size, action in ((x2 - 44, H.spaced("RESUME" if r["paused"] else "PAUSE"), 7,
                                        "resume" if r["paused"] else "pause"), (x2 - 18, "×", 11, "delete")):
            tag = f"rule_{action}:{r['id']}"
            h._text(x, y + (2 if size == 7 else -2), label, size, H.DIM if size == 11 else theme.ACCENT, "ne",
                    font=h.font if size == 7 else None, tag=("live", tag))
            h._bind_once(tag, lambda a=action, r=r: change(a, r))
        y += 26


def live_tasks(h, t) -> None:
    _rules(h, h.pbox["rules"])
    if "agents" in h.pbox:
        _agents(h, h.pbox["agents"])
    ov, B, now = h.ov, h.pbox, time.time()
    all_tasks = list(ov.runner.tasks) if ov else []
    groups = [("QUEUED", sorted((x for x in all_tasks if x.status in ("queued", "paused") and not x.holds_slot),
                                key=tasks.place)),
              ("RUNNING", [x for x in all_tasks if x.status in ("running", "paused") and x.holds_slot]),
              ("NEEDS YOU", [x for x in all_tasks if x.status == "waiting"]),
              ("WATCHING", tasks.watches.active()),
              ("DONE", [x for x in reversed(all_tasks) if not x.active])]
    x1, y1, x2, y2 = B["command"]
    h._badge(B["command"], H.MOOD_WORD.get(h.mood, "READY"), theme.ACCENT)
    status = ov.subtitle.cget("text") if ov else "I'm asleep. Run  toby start."
    h._text(x1 + 18, y2 - 14, H.spaced("TOBY"), 7, theme.ACCENT, "sw", font=h.font)
    h._text(x1 + 64, y2 - 13, h.fit(status, 9, (x2 - x1) * 0.5), 9, H.DIM, "sw")
    done_today = [x for x in all_tasks if x.status == "done"]
    stats = [("DONE", len(done_today), H.TEXT), ("RUNNING", len(groups[1][1]), theme.ACCENT),
             ("NEEDS YOU", len(groups[2][1]), H.AMBER), ("FAILED", sum(x.status == "failed" for x in all_tasks),
                                                         H.RED)]
    sx = x1 + (x2 - x1) * 0.64
    sw = (x2 - 18 - sx) / 4
    for i, (label, n, color) in enumerate(stats):
        h._text(sx + i * sw, y1 + 52, H.spaced(label), 7, H.DIM, font=h.font)
        h._text(sx + i * sw, y1 + 68, str(n), 22, color if n else H.TEXT, font=h.mono)

    x1, y1, x2, y2 = B["board"]
    h._badge(B["board"], f"{len(groups[1][1])} RUNNING", theme.ACCENT)
    kept = living.items()
    if ov:
        _steer_all(h, ov.runner, x1 + 18, y2 - 26)
    for (label, items), (c0, c1) in zip(groups, cols(x1 + 14, x2 - 14, (0.2,) * 5, 14)):
        h._text(c0 + 4, y1 + 54, H.spaced(label), 7, H.DIM, font=h.font)
        kept_here = kept if label == "WATCHING" else []
        h._text(c1 - 4, y1 + 54, str(len(items) + len(kept_here)), 8, H.DIM, "ne", font=h.mono)
        h.c.create_line(c0, y1 + 72, c1, y1 + 72, fill=H.LINE, tags="live")
        y = y1 + 82
        if not items and not kept_here and not (label == "DONE" and history.past()):
            h._text(c0 + 4, y + 4, "Nothing here.", 9, H.DIM)
        if label == "WATCHING":
            _living_cards(h, kept, c0, _watch_cards(h, items, c0, y, c1, y2 - 30), c1, y2 - 30)
            continue
        for n, task in enumerate(items):
            needs = task.status == "waiting"
            plan = task.plan if task.active else None
            ph = max(18, -h.px(1.1)) * len(plan.steps) + 8 if plan else 0
            rows, more = card_steps(task)
            sh = 16 * (len(rows) + bool(more)) + 6 if rows else 0
            took = time_lines(h, task, c1 - c0 - 24)
            th = 16 * len(took) + 6 * bool(took)
            badge = "" if task.active else BADGE.get(verify.result(task), "")
            again = task.status in ("done", "failed") and not task.work and task.text != chat.HIDDEN
            extra = _steer_height(task)  # only while it's going; the badge and RE-RUN come after
            ch = (86 if needs else 66) + ph + sh + th + extra + 26 * bool(badge or again)
            if y + ch > y2 - 30:
                h._text(c0 + 4, y + 4, f"{len(items) - n} more", 8, H.DIM)
                break
            fill = H.blend(H.PANEL, H.AMBER, 0.08) if needs else H.SURFACE
            h.c.create_polygon(c0, y, c1 - 10, y, c1, y + 10, c1, y + ch, c0, y + ch, fill=fill,
                               outline=H.blend(H.LINE, H.AMBER, 0.5) if needs else "", tags="live")
            h._text(c0 + 12, y + 10, h.fit(task.text, 11, c1 - c0 - 40), 11, H.TEXT if task.active else H.DIM)
            color = H.STATUS_COLOR.get(task.status, theme.ACCENT)
            left = h._text(c0 + 12, y + 34, f"#{task.id}", 8, color, font=h.mono)
            if task.started:
                left = h._text(h.c.bbox(left)[2] + 8, y + 34, cost(task), 8, H.AMBER if limits.near(task) else H.DIM, font=h.mono)
            age = H.ago(now - (task.created if task.active else task.finished))
            meta = "" if task.active and task.steps else \
                h.fit(H.task_detail(task), 8, max(0, c1 - 60 - h.c.bbox(left)[2]), h.mono) if task.status != "waiting" else ""
            h._text(c1 - 12, y + 34, f"{meta}  {age}".strip(), 8, H.DIM, "ne", font=h.mono)
            if needs:
                h._text(c0 + 12, y + 58, h.fit("Needs your OK", 9, c1 - c0 - 106, h.mono), 9, H.AMBER, font=h.mono)
                button(h, c1 - 12, y + 64, "REVIEW", lambda: h.set_page("approvals"), primary=False, width=80)
            if plan:
                plan_list(h, plan, c0 + 12, y + (88 if needs else 58), c1 - 12, y + ch - extra - th - sh - 6, 0.75)
            step_list(h, task, c0 + 12, y + (88 if needs else 58) + ph, c1 - 12)
            for n_line, line in enumerate(took):
                h._text(c0 + 12, y + (88 if needs else 58) + ph + sh + 16 * n_line, line, 8, H.DIM)
            if again:
                _again(h, c1 - 12, y + ch - 22, f"t{task.id}", task.text)
            if badge:
                chip(h, c0 + 12, y + ch - 18, badge, H.MINT if badge == "CHECKED" else H.AMBER)
            _steer_rows(h, ov.runner, task, c0 + 12, y + ch - extra, c1 - 12)
            if task.status == "running":  # a light runs along the card's foot while it works
                p = (now - task.created) * 0.6 % 1.4 - 0.2
                a, b = c0 + (c1 - c0) * max(0, p), c0 + (c1 - c0) * min(1, p + 0.25)
                if b > a:
                    h.c.create_line(a, y + ch - 1, b, y + ch - 1, fill=theme.ACCENT, width=2, tags="live")
            if task.status in ("running", "queued", "paused"):
                tag = f"x_task:{task.id}"
                h._text(c1 - 14, y + 8, "×", 11, H.DIM, "ne", tag=("live", tag))
                h._bind_once(tag, lambda key=f"task:{task.id}": h.close_card(key))
            y += ch + 10
        else:
            if label == "DONE":
                here = {x.text.lower() for x in all_tasks}
                _past_cards(h, [e for e in history.past() if e["text"].lower() not in here], c0, y, c1, y2 - 30)


def _steer_all(h, runner, x, y) -> None:
    """PAUSE ALL / RESUME ALL under the board, for whichever tasks that fits."""
    live = [t for t in runner.active() if not t.cancelled.is_set()]
    for label, fits in (("PAUSE ALL", any(t.resume.is_set() for t in live)),
                        ("RESUME ALL", any(not t.resume.is_set() for t in live))):
        if fits:
            x = _link(h, x, y, label, f"steer_{label}", lambda label=label: _all(runner, label)) + 24


def _all(runner, label: str) -> None:
    for t in runner.active():
        (runner.pause if label == "PAUSE ALL" else runner.resume)(t.id)


NOTE_MARK = {"add": "+", "change": "↺", "drop": "–"}


def _notes(task) -> list[dict]:
    return task.changes[-3:] if task.active else []


def _steer_height(task) -> int:
    return 16 * len(_notes(task)) + 28 * task.active


def task_buttons(task) -> list[str]:
    """What you can do with a task: [] once it's over or told to stop."""
    if not task.active or task.cancelled.is_set():
        return []
    if task.status == "waiting":  # it already stands still until you answer
        return ["STOP"]
    return ["PAUSE" if task.resume.is_set() else "RESUME", "STOP"]


def steer(runner, task_id: int, label: str) -> None:
    {"PAUSE": runner.pause, "RESUME": runner.resume, "STOP": runner.cancel}[label](task_id)


def steer_buttons(h, task, x1, y1, x2, y2, key: str, k: float = 1.0, size: int = 8) -> None:
    """PAUSE and STOP side by side, as wide as there is room for. k: how far they have faded in."""
    labels = task_buttons(task)
    for n, label in enumerate(labels):
        width, tag = (x2 - x1 + 8) / len(labels), f"{key}_{label}:{task.id}"
        left, right = x1 + n * width, x1 + (n + 1) * width - 8
        color, edge = (H.RED, H.blend(H.PANEL, H.RED, 0.45)) if label == "STOP" else (H.TEXT, H.BADGE_LINE)
        under = left <= h.mouse[0] <= right and y1 <= h.mouse[1] <= y2
        h.c.create_rectangle(left, y1, right, y2, fill=H.blend(H.BG, theme.HOVER if under else H.PANEL, k),
                             outline=H.blend(H.BG, color if under else edge, k), tags=("live", tag))
        h._text((left + right) / 2, (y1 + y2) / 2, H.spaced(label), size, H.blend(H.BG, color, k), "center", font=h.font, tag=("live", tag))
        h._bind_once(tag, lambda label=label: steer(h.ov.runner, task.id, label))


def _steer_rows(h, runner, task, x, y, x2) -> None:
    """The card's foot: what you changed (bright until the AI has read it), then pause, resume, stop or do it first."""
    for c in _notes(task):
        h._text(x, y, NOTE_MARK[c["kind"]], 9, theme.ACCENT, font=h.mono)
        h._text(x + 14, y, h.fit(c["note"], 9, x2 - x - 14), 9, H.DIM if c["seen"] else H.TEXT)
        y += 16
    for label in task_buttons(task):
        x = _link(h, x, y + 4, label, f"steer_{label}:{task.id}", lambda label=label: steer(runner, task.id, label)) + 16
    if task.active and not task.started and runner.line()[0] is not task:
        _link(h, x, y + 4, "DO FIRST", f"steer_first:{task.id}", lambda: runner.first(task.id))
    if H.task_word(task) in ("PAUSING", "STOPPING"):
        h._text(x2, y + 4, H.spaced(H.task_word(task)), 7, H.AMBER, "ne", font=h.font)


def _link(h, x, y, label, tag, action) -> float:
    """A small clickable word; returns where it ends."""
    h._text(x, y, H.spaced(label), 7, theme.ACCENT, font=h.font, tag=("live", tag))
    h._bind_once(tag, action)
    return x + h.measure(H.spaced(label), 7, h.font)


def _again(h, x2, y, key, text) -> None:
    _links(h, x2, y, [(f"change_{key}", "CHANGE", lambda: type_for_you(h, text)),
                      (f"rerun_{key}", "RE-RUN", lambda: h.ov._submit(text))])


def _past_cards(h, jobs, x1, y, x2, bottom) -> None:
    """Finished jobs from before this start; × takes one out of the list."""
    for job in jobs:
        if y + 62 > bottom:
            break
        h.c.create_rectangle(x1, y, x2, y + 62, outline=H.LINE, tags="live")
        h._text(x1 + 12, y + 8, h.fit(job["text"], 10, x2 - x1 - 40), 10, H.DIM)
        when = dt.datetime.fromtimestamp(job["when"])
        used = f" · {k(job['tokens'])} tokens" if job["tokens"] else ""
        didnt = " · didn't work" if job["status"] == "failed" else ""
        h._text(x1 + 12, y + 26, h.fit(f"{when:%d %b %H:%M} · {H.ago(job['seconds'])}{used}{didnt}", 8, x2 - x1 - 24, h.mono), 8,
                H.RED if didnt else H.DIM, font=h.mono)
        _again(h, x2 - 12, y + 43, job["id"], job["text"])
        tag = f"x_past:{job['id']}"
        h._text(x2 - 14, y + 6, "×", 11, H.DIM, "ne", tag=("live", tag))
        h._bind_once(tag, lambda job=job: history.forget(job["id"]))
        y += 70


def _watch_cards(h, watches, x1, y, x2, bottom) -> float:
    """What Toby is quietly keeping an eye on; × stops it. Returns where the next card can go."""
    for n, w in enumerate(watches):
        if y + 50 > bottom:
            h._text(x1 + 4, y + 4, f"{len(watches) - n} more", 8, H.DIM)
            break
        tag = f"x_watch:{w.id}"
        h.c.create_rectangle(x1, y, x2, y + 50, fill=H.SURFACE, width=0, tags="live")
        h._text(x1 + 12, y + 8, h.fit(w.what, 11, x2 - x1 - 40), 11, H.TEXT)
        h._text(x1 + 12, y + 30, f"for {H.ago(time.time() - w.created)}", 8, H.DIM, font=h.mono)
        h._text(x2 - 14, y + 8, "×", 11, H.DIM, "ne", tag=("live", tag))
        h._bind_once(tag, lambda i=w.id: tasks.watches.cancel(i))
        y += 60
    return y


def _living_cards(h, kept, x1, y, x2, bottom) -> None:
    """The documents Toby keeps up to date."""
    def stop(item):
        living.remove(item["id"])
        buddy.record(f"no longer updating {item['name']}", lambda: living.put_back(item), tool="living_doc")

    for n, item in enumerate(kept):
        if y + 70 > bottom:
            h._text(x1 + 4, y + 4, f"{len(kept) - n} more", 8, H.DIM)
            break
        state = f"updated {H.ago(time.time() - item['last'])} ago" if item["last"] else "not updated yet"
        state = f"paused · {item['note'] or state}" if item["paused"] else f"trying again · {item['note']}" if item["note"] else state
        h.c.create_rectangle(x1, y, x2, y + 70, fill=H.SURFACE, width=0, tags="live")
        h._text(x1 + 12, y + 8, h.fit(f"{item['name']}  ·  {living.about(item)}", 11, x2 - x1 - 40), 11,
                H.DIM if item["paused"] else H.TEXT)
        h._text(x1 + 12, y + 28, h.fit(state, 8, x2 - x1 - 24, h.mono), 8, H.AMBER if item["note"] else H.DIM, font=h.mono)
        left = x1 + 12
        for label, act in (("RESUME", living.resume) if item["paused"] else ("UPDATE NOW", living.hurry),
                           *([] if item["paused"] else [("PAUSE", living.pause)])):
            tag = f"living_{label}:{item['id']}"
            left = h.c.bbox(h._text(left, y + 50, H.spaced(label), 7, theme.ACCENT, font=h.font, tag=("live", tag)))[2] + 16
            h._bind_once(tag, lambda act=act, item=item: act(item))
        tag = f"living_x:{item['id']}"
        h._text(x2 - 14, y + 8, "×", 11, H.DIM, "ne", tag=("live", tag))
        h._bind_once(tag, lambda item=item: stop(item))
        y += 80


# ------------------------------------------------------------------ schedule ---------

def static_schedule(h, C) -> None:
    x1, y1, x2, y2 = C
    g = int(h.size[0] * 0.012)
    (a0, a1), (b0, b1) = cols(x1, x2, (0.3, 0.7), g)
    mid = y1 + int((y2 - y1) * 0.55)
    h.pbox = {"timers": (a0, y1, a1, y2), "today": (b0, y1, b1, mid - g // 2), "log": (b0, mid + g // 2, b1, y2)}
    for key, title in (("timers", "TIMERS & REMINDERS"), ("today", "TODAY"), ("log", "SESSION LOG")):
        h._panel(h.pbox[key], title)


def live_schedule(h, t) -> None:
    ov, B, now = h.ov, h.pbox, time.time()
    timers = sorted((c for c in h.cards.values() if c.kind == "timer" and not c.gone), key=lambda c: c.ends)
    x1, y1, x2, y2 = B["timers"]
    h._badge(B["timers"], f"{len(timers)} RUNNING" if timers else "NONE", theme.ACCENT if timers else H.DIM)
    y = y1 + 52
    for c in timers:
        if y + 70 > y2 - 80:
            break
        h.c.create_rectangle(x1 + 8, y, x2 - 8, y + 66, fill=H.SURFACE if c is timers[0] else H.PANEL, width=0,
                             tags="live")
        h._text(x1 + 20, y + 8, c.title, 12, H.TEXT)
        h._text(x1 + 20, y + 34, f"rings at {time.strftime('%H:%M', time.localtime(c.ends))}", 8, H.DIM, font=h.mono)
        h._text(x2 - 20, y + 8, H.countdown(c.ends - now), 14, H.AMBER, "ne", font=h.mono)
        frac = 1 - (c.ends - now) / c.total if c.total else 0
        h._segments(x1 + 20, y + 55, x2 - 20, frac, H.AMBER, n=28, height=4)
        y += 74
    if not timers:
        lines(h, x1 + 18, y + 4, "No timers running. Say \u201cset a timer for 10 minutes\u201d.", 10, H.DIM,
              x2 - x1 - 36)
    lines(h, x1 + 18, y2 - 64, "> Reminders that survive restarts, and routines like \u201cgood morning\u201d, "
          "arrive in Phase 7.", 9, theme.ACCENT, x2 - x1 - 36)

    x1, y1, x2, y2 = B["today"]
    stamp = dt.datetime.now()
    h._badge(B["today"], f"NOW {stamp:%H:%M}", theme.ACCENT)
    midnight = dt.datetime.combine(dt.date.today(), dt.time()).timestamp()
    lx1, lx2 = x1 + 110, x2 - 24

    def x_at(ts: float) -> float:
        return lx1 + (lx2 - lx1) * min(1.0, max(0.0, (ts - midnight) / 86400))

    for hour in range(0, 24, 3):
        h._text(x_at(midnight + hour * 3600), y1 + 54, f"{hour:02d}:00", 8, H.DIM, "n", font=h.mono)
    all_tasks = list(ov.runner.tasks) if ov else []
    decisions = [d.get("answered", 0) for d in (ov.decisions if ov else [])]
    lanes = [("TASKS", [(x.created, x.finished or now) for x in all_tasks], []),
             ("SKILLS", [], list(ov.result_times) if ov else []),
             ("TIMERS", [(c.ends - c.total, c.ends) for c in timers], []),
             ("APPROVALS", [], decisions)]
    lane_h = (y2 - y1 - 120) / len(lanes)
    y = y1 + 80
    for name, blocks, ticks in lanes:
        h._text(x1 + 18, y + lane_h / 2, H.spaced(name), 7, H.TEXT, "w", font=h.font)
        h.c.create_line(lx1, y + lane_h, lx2, y + lane_h, fill=H.LINE, tags="live")
        for start, end in blocks:
            a, b = x_at(start), x_at(end)
            h.c.create_rectangle(a, y + lane_h * 0.25, max(b, a + 4), y + lane_h * 0.75,
                                 fill=H.blend(H.PANEL, theme.ACCENT, 0.55), outline=theme.ACCENT if end > now else "",
                                 tags="live")
        for ts in ticks:
            if ts >= midnight:
                a = x_at(ts)
                h.c.create_line(a, y + lane_h * 0.25, a, y + lane_h * 0.75, fill=theme.ACCENT, width=2, tags="live")
        y += lane_h
    nx = x_at(now)
    h.c.create_line(nx, y1 + 72, nx, y, fill=theme.ACCENT, width=2, tags="live")
    h._text(x1 + 18, y2 - 14, "> Blocks are tasks and timers from start to finish. Ticks are single actions.", 8,
            H.DIM, "sw")

    x1, y1, x2, y2 = B["log"]
    finished = [x for x in reversed(all_tasks) if not x.active]
    h._badge(B["log"], "THIS SESSION", theme.ACCENT)
    if not finished:
        h._text(x1 + 18, y1 + 56, "Finished tasks are logged here with what came of them.", 9, H.DIM)
    y = y1 + 52
    for task in finished:
        if y + 24 > y2 - 34:
            break
        color = H.STATUS_COLOR.get(task.status, theme.ACCENT)
        h._text(x1 + 18, y, time.strftime("%H:%M", time.localtime(task.finished)), 9, H.DIM, font=h.mono)
        h._text(x1 + 74, y + 1, H.spaced(H.ROSTER_WORD[task.status]), 7, color, font=h.font)
        h._text(x1 + 170, y, h.fit(task.text, 10, (x2 - x1) * 0.38), 10, H.TEXT)
        h._text(x2 - 18, y, h.fit(H.task_detail(task), 8, (x2 - x1) * 0.36, h.mono), 8, color, "ne", font=h.mono)
        y += 26
    if finished:
        took = [x.finished - x.created for x in finished if x.finished]
        avg = sum(took) / len(took) if took else 0
        h._text(x1 + 18, y2 - 14, f"> {sum(x.status == 'done' for x in finished)} done, "
                f"{sum(x.status == 'failed' for x in finished)} failed. A task takes {H.ago(avg)} on average.", 9,
                theme.ACCENT, "sw")


# ------------------------------------------------------------------ usage ------------

def static_usage(h, C) -> None:
    x1, y1, x2, y2 = C
    g = int(h.size[0] * 0.012)
    r1 = y1 + max(132, int((y2 - y1) * 0.17))
    r2 = r1 + g + int((y2 - y1) * 0.44)
    (a0, a1), (b0, b1) = cols(x1, x2, (0.66, 0.34), g)
    h.pbox = {"tokens": (x1, y1, x2, r1), "chart": (a0, r1 + g, a1, r2), "limits": (b0, r1 + g, b1, r2),
              "models": (a0, r2 + g, a1, y2), "month": (b0, r2 + g, b1, y2)}
    for key, title in (("tokens", "TOKENS"), ("chart", "DAILY TOKENS BY MODEL"), ("limits", "USAGE LIMITS"),
                       ("models", "BY MODEL, TODAY"), ("month", "MONTHLY TOKENS")):
        h._panel(h.pbox[key], title)


def live_usage(h, t) -> None:
    B, cfg = h.pbox, h.cfg
    hist = dict(h.history)
    today = dt.date.today()
    hist[today.isoformat()] = h.usage
    budget = int(cfg.get("daily_token_budget", 150_000))

    def tokens_on(day: dt.date) -> int:
        return int(hist.get(day.isoformat(), {}).get("tokens", 0))

    week = sum(tokens_on(today - dt.timedelta(days=i)) for i in range(7))
    month = sum(tokens_on(today.replace(day=d)) for d in range(1, today.day + 1))
    days = calendar.monthrange(today.year, today.month)[1]
    pace = month / today.day * days
    calls7 = sum(int(hist.get((today - dt.timedelta(days=i)).isoformat(), {}).get("calls", 0)) for i in range(7))

    x1, y1, x2, y2 = B["tokens"]
    h._badge(B["tokens"], "FREE TIER", theme.ACCENT)
    stats = [("TODAY", k(h.usage.get("tokens", 0)), f"of {k(budget)} daily budget"),
             ("LAST 7 DAYS", k(week), f"{calls7} AI calls"), ("THIS MONTH", k(month), "month to date"),
             ("ON PACE FOR", k(pace), f"of a {k(budget * days)} monthly budget")]
    for (c0, c1), (label, value, sub) in zip(cols(x1 + 18, x2 - 18, (0.25,) * 4, 24), stats):
        h.c.create_line(c0, y1 + 50, c1, y1 + 50, fill=H.LINE, tags="live")
        h._text(c0, y1 + 58, H.spaced(label), 7, H.DIM, font=h.font)
        big = h._text(c0, y1 + 72, value, 20, theme.TITLE, font=h.mono)
        h._text(c0, h.c.bbox(big)[3] + 2, sub, 8, H.DIM)

    x1, y1, x2, y2 = B["chart"]
    h._badge(B["chart"], "LAST 14 DAYS", theme.ACCENT)
    days14 = [today - dt.timedelta(days=13 - i) for i in range(14)]
    models: list[str] = []
    for d in days14:
        for m in hist.get(d.isoformat(), {}).get("models", {}):
            if m not in models:
                models.append(m)
    shades = [theme.ACCENT, H.blend(theme.ACCENT, H.BG, 0.35), H.blend(theme.ACCENT, H.BG, 0.6), H.blend(theme.ACCENT, H.BG, 0.75)]
    x = x1 + 18
    for i, m in enumerate(models[:4] or ["no calls yet"]):
        h.c.create_rectangle(x, y1 + 56, x + 8, y1 + 64, fill=shades[i], width=0, tags="live")
        item = h._text(x + 14, y1 + 60, H.spaced(short_model(m).upper()), 7, H.DIM, "w", font=h.font)
        x = h.c.bbox(item)[2] + 18
    h._text(x2 - 18, y1 + 60, H.spaced(f"TODAY {k(h.usage.get('tokens', 0))}"), 7, H.TEXT, "e", font=h.font)
    cx1, cx2, cy1, cy2 = x1 + 70, x2 - 18, y1 + 84, y2 - 34
    top = max([tokens_on(d) for d in days14] + [1000])
    for i in range(5):
        gy = cy2 - (cy2 - cy1) * i / 4
        h.c.create_line(cx1, gy, cx2, gy, fill=H.GRID, tags="live")
        h._text(cx1 - 8, gy, k(top * i / 4), 7, H.DIM, "e", font=h.mono)
    bw = (cx2 - cx1) / 14
    for i, d in enumerate(days14):
        day = hist.get(d.isoformat(), {})
        parts = [(m, v.get("in", 0) + v.get("out", 0)) for m, v in day.get("models", {}).items()]
        counted = sum(v for _, v in parts)
        if day.get("tokens", 0) > counted:
            parts.append(("other", day["tokens"] - counted))
        base = cy2
        for m, v in parts:
            bh = (cy2 - cy1) * v / top
            color = shades[models.index(m) % 4] if m in models else H.blend(theme.ACCENT, H.BG, 0.75)
            h.c.create_rectangle(cx1 + i * bw + 5, base - bh, cx1 + (i + 1) * bw - 5, base, fill=color, width=0,
                                 tags="live")
            base -= bh
        h._text(cx1 + (i + 0.5) * bw, cy2 + 8, "TODAY" if d == today else str(d.day), 7,
                H.TEXT if d == today else H.DIM, "n", font=h.font if d == today else h.mono)

    x1, y1, x2, y2 = B["limits"]
    audio = float(cfg.get("daily_audio_minutes", 30)) * 60
    from . import memory

    rows = [("TOBY BUDGET", h.usage.get("tokens", 0) / budget if budget else 0, f"resets in {H.until_midnight()}"),
            ("GROQ FREE TIER", h.usage.get("tokens", 0) / GROQ_FREE_DAILY, "200K tokens a day"),
            ("VOICE", h.usage.get("audio_seconds", 0.0) / audio if audio else 0,
             f"{h.usage.get('audio_seconds', 0.0) / 60:.1f} of {audio / 60:.0f} min"),
            ("MEMORY", h.facts / memory.MAX_FACTS, f"{h.facts} of {memory.MAX_FACTS}")]
    high = max(r[1] for r in rows)
    h._badge(B["limits"], "ALL UNDER 80%" if high < 0.8 else "NEAR A LIMIT", theme.ACCENT if high < 0.8 else H.AMBER)
    y, step = y1 + 54, (y2 - y1 - 104) / len(rows)
    for name, frac, note in rows:
        h._meter(x1 + 18, y, x2 - 18, name, frac, f"{frac * 100:.0f}%", note, H.AMBER if frac >= 0.8 else theme.ACCENT)
        y += step
    lines(h, x1 + 18, y2 - 44, "> If Groq rate-limits me, I switch to a backup model for 2 minutes.", 9, theme.ACCENT,
          x2 - x1 - 36)

    x1, y1, x2, y2 = B["models"]
    today_models = h.usage.get("models", {})
    h._badge(B["models"], "TODAY", theme.ACCENT)
    w = x2 - x1
    cxs = [(x1 + 18, "MODEL", "nw"), (x1 + w * 0.45, "TOKENS IN", "ne"), (x1 + w * 0.6, "TOKENS OUT", "ne"),
           (x1 + w * 0.75, "CALLS", "ne"), (x2 - 18, "LEFT TODAY", "ne")]
    header_row(h, x1, y1 + 54, [(n, x, a) for x, n, a in cxs])
    y = y1 + 78
    if not today_models:
        h._text(x1 + 18, y + 4, "No AI calls yet today. Local commands don't use tokens.", 10, H.DIM)
    for m, v in sorted(today_models.items(), key=lambda kv: -(kv[1].get("in", 0) + kv[1].get("out", 0))):
        if y + 24 > y2 - 8:
            break
        left, limit = v.get("left"), v.get("limit")  # as Groq said with its last answer
        few = left is not None and left < limit / 5
        values = [short_model(m), k(v.get("in", 0)), k(v.get("out", 0)), str(v.get("calls", 0)),
                  "–" if left is None else f"{left} of {limit}"]
        for (x, label, anchor), value in zip(cxs, values):
            h._text(x, y, value, 10, H.AMBER if few and label == "LEFT TODAY" else theme.ACCENT if anchor == "nw" else H.TEXT,
                    anchor, font=h.mono)
        h.c.create_line(x1 + 12, y + 20, x2 - 12, y + 20, fill=H.LINE, tags="live")
        y += 26

    x1, y1, x2, y2 = B["month"]
    cap = budget * days
    h._badge(B["month"], "ON PACE" if pace <= cap else "OVER PACE", theme.ACCENT if pace <= cap else H.AMBER)
    big = h._text(x1 + 18, y1 + 54, k(month), 26, theme.TITLE, font=h.mono)
    h._text(h.c.bbox(big)[2] + 10, y1 + 70, f"of {k(cap)}", 10, H.DIM)
    h._text(x2 - 18, y1 + 70, H.spaced("THIS MONTH"), 7, H.DIM, "ne", font=h.font)
    by = y1 + 118
    h._segments(x1 + 18, by, x2 - 18, month / cap if cap else 0, theme.ACCENT, n=34, height=8)
    px = x1 + 18 + (x2 - x1 - 36) * min(1.0, pace / cap if cap else 0)
    h.c.create_line(px, by - 6, px, by + 14, fill=H.AMBER, width=2, tags="live")
    h._text(x1 + 18, by + 22, H.spaced(f"USED {month / cap * 100 if cap else 0:.0f}%"), 7, H.DIM, font=h.font)
    h._text(x2 - 18, by + 22, H.spaced(f"PACE {k(pace)}"), 7, H.AMBER, "ne", font=h.font)
    if by + 90 > y2:  # a small screen: the bar and its two numbers say it
        return
    low = lines(h, x1 + 18, by + 50, f"> At this pace the month ends at {k(pace)} tokens, {pace / cap * 100 if cap else 0:.0f}%"
          " of the budget.", 9, H.TEXT, x2 - x1 - 36)
    if low + 45 < y2:
        lines(h, x1 + 18, low + 8, "> Past the daily budget, local commands still work. I don't stop.", 9, theme.ACCENT,
              x2 - x1 - 36)


# ------------------------------------------------------------------ connections -------

PROMISES = ["You sign in on the service's own page, or give me a key you made there. I never see your password.",
            "The sign-in is kept in Windows Credential Manager. The AI only sees results, never the keys.",
            "Reading runs on its own. Sending, sharing and adding ask first. Only Google Calendar and Gmail drafts follow your Permissions.",
            "Writing a mail or an event for you to send yourself works without connecting anything."]


def static_connections(h, C) -> None:
    from . import connectors

    connectors.refresh()  # also picks up `toby connect` from a terminal
    h.accounts = [(c, connectors.granted(c.name)) for c in connectors.every()]
    x1, y1, x2, y2 = C
    g = int(h.size[0] * 0.012)
    rows = [h.accounts[n:n + 5] for n in range(0, len(h.accounts), 5)]
    mid = y1 + int((y2 - y1) * 0.71)
    high = (mid - y1 - g * (len(rows) - 1)) // len(rows)
    h.pbox = {"safety": (x1, mid + g, x2, y2)}
    for n, row in enumerate(rows):
        top = y1 + n * (high + g)
        for (c, _), (a, b) in zip(row, cols(x1, x2, (1 / len(rows[0]),) * len(rows[0]), g)):
            h.pbox[c.name] = (a, top, b, top + high)
            h._panel(h.pbox[c.name], c.label.upper())
    h._panel(h.pbox["safety"], "HOW THIS STAYS SAFE")


def change_connection(h, name: str, on: bool) -> None:
    """Connect or disconnect on a worker thread, which only sets plain values: the next frame draws them."""
    from . import connectors

    if h.connecting:
        return
    h.connecting = name
    h.connect_note = "Answer on the page that opened in your browser." if on else "Disconnecting…"

    def work():
        try:
            note = connectors.connect(name) if on else connectors.disconnect(name)
        except Exception as exc:  # shown on the page; the button must come back whatever happened
            note = f"That didn't work: {exc}."
        h.accounts = [(c, connectors.granted(c.name)) for c in connectors.every()]
        h.connect_note, h.connecting = note, ""
        if on and h.ov:
            h.ov.notify(note)  # you're in the browser by now, not on this page

    threading.Thread(target=work, daemon=True).start()
    company = connectors.get(name).company
    if on and company and company.client_id():
        h.step_aside()


def live_connections(h, t) -> None:
    for c, allowed in h.accounts:
        box = x1, y1, x2, y2 = h.pbox[c.name]
        busy = h.connecting == c.name
        h._badge(box, "WAITING" if busy else "ON" if allowed else "OFF",
                 H.AMBER if busy else theme.ACCENT if allowed else H.DIM)
        y = y1 + 56
        if y2 - y1 > 230:  # a small screen: the squares say it
            h._text(x1 + 18, y, H.spaced("WHAT I MAY DO HERE" if allowed else "WHAT I WOULD ASK FOR"), 7, H.DIM, font=h.font)
            y += 24
        for scope, words in c.scopes.items():
            words = words.replace(", after asking you", "").replace(" after asking you", "")  # the panel below says it
            on = scope in allowed
            h.c.create_rectangle(x1 + 18, y + 6, x1 + 26, y + 14, outline=theme.ACCENT if on else H.DIM,
                                 fill=theme.ACCENT if on else "", tags="live")
            y = lines(h, x1 + 38, y, words[:1].upper() + words[1:], 10, H.TEXT if on else H.DIM, x2 - x1 - 56) + 6
        if not h.connecting:
            button(h, x2 - 18, y2 - 30, "DISCONNECT" if allowed else "CONNECT",
                   lambda n=c.name, on=not allowed: change_connection(h, n, on), primary=not allowed, width=130)
    x1, y1, x2, y2 = h.pbox["safety"]
    y = y1 + 54
    for text in PROMISES:
        y = lines(h, x1 + 18, y, text, 10, H.TEXT, x2 - x1 - 36) + 5
    if h.connect_note:
        lines(h, x1 + 18, y + 6, "> " + h.connect_note, 11, H.AMBER if h.connecting else theme.ACCENT, x2 - x1 - 36)


# ------------------------------------------------------------------ log --------------

def static_log(h, C) -> None:
    x1, y1, x2, y2 = C
    g = int(h.size[0] * 0.012)
    top = y1 + int((y2 - y1) * 0.22)
    h.pbox = {"today": (x1, y1, x2, top), "log": (x1, top + g, x2, y2)}
    h._panel(h.pbox["today"], "WHAT TOBY DID TODAY")
    h._panel(h.pbox["log"], "ACTION LOG")


def export_log(h) -> None:
    try:
        h.export_note = f"Saved on your Desktop: {buddy.export(tools.known_folder('desktop')).name}"
    except OSError as exc:
        h.export_note = f"Couldn't save the file: {exc.strerror or exc}"


def live_log(h, t) -> None:
    ov, B = h.ov, h.pbox
    x1, y1, x2, y2 = B["today"]
    lines(h, x1 + 18, y1 + 50, buddy.summary(ov.decisions if ov else config.decisions()), 11, H.TEXT, x2 - x1 - 36)
    button(h, x2 - 18, y2 - 24, "EXPORT", lambda: export_log(h), primary=False)
    if h.export_note:
        h._text(x2 - 140, y2 - 24, h.fit(h.export_note, 9, x2 - x1 - 180), 9, H.DIM, "e")

    x1, y1, x2, y2 = B["log"]
    done = buddy.actions()
    h._badge(B["log"], f"{len(done)} ACTIONS", theme.ACCENT)
    w = x2 - x1
    cx = [x1 + 18, x1 + 18 + w * 0.11, x1 + 18 + w * 0.5, x1 + 18 + w * 0.72, x2 - 18]
    header_row(h, x1, y1 + 54, [("WHEN", cx[0], "nw"), ("WHAT", cx[1], "nw"), ("FOR", cx[2], "nw"),
                                ("ALLOWED BY", cx[3], "nw"), ("RESULT", cx[4], "ne")])
    if not done:
        h._text(x1 + 18, y1 + 80, "Everything I do for you is listed here.", 10, H.DIM)
    # shortcut: shows as many as fit, newest first; Export has them all. Add scrolling if that isn't enough
    for i, a in enumerate(reversed(done)):
        y = y1 + 88 + i * 26
        if y + 13 > y2 - 8:
            break
        when = dt.datetime.fromtimestamp(a["when"])
        h._text(cx[0], y, f"{when:%H:%M}" if when.date() == dt.date.today() else f"{when:%d %b %H:%M}", 9, H.DIM, "w",
                font=h.mono)
        h._text(cx[1], y, h.fit(a["what"][:1].upper() + a["what"][1:], 10, cx[2] - cx[1] - 16), 10,
                H.DIM if a["undone"] else H.TEXT, "w")
        h._text(cx[2], y, h.fit(a["task"] or "–", 9, cx[3] - cx[2] - 16), 9, H.DIM, "w")
        h._text(cx[3], y, buddy.ALLOWED.get(a["allowed"], a["allowed"]), 9, H.DIM, "w")
        if ov and buddy.undoable(a["id"]):
            tag = f"undo_{a['id']}"
            h.c.create_polygon(x2 - 82, y - 9, x2 - 24, y - 9, x2 - 18, y - 3, x2 - 18, y + 9, x2 - 76, y + 9, x2 - 82,
                               y + 3, fill=H.PANEL, outline=theme.ACCENT, tags=("live", tag))
            h._text(x2 - 50, y, H.spaced("UNDO"), 7, H.TEXT, "center", font=h.font, tag=("live", tag))
            h._bind_once(tag, lambda action_id=a["id"]: ov._undo(action_id))
        else:
            word, color = ("UNDONE", H.DIM) if a["undone"] else ("DIDN'T WORK", H.RED) if not a["ok"] else ("NOT CONFIRMED", H.AMBER) if buddy.unsure(a) else ("DONE", H.MINT)
            h._text(cx[4], y, H.spaced(word), 7, color, "e", font=h.font)


# ------------------------------------------------------------------ memory -----------

def static_memory(h, C) -> None:
    x1, y1, x2, y2 = C
    (a0, a1), (b0, b1) = cols(x1, x2, (0.58, 0.42), int(h.size[0] * 0.012))
    h.pbox = {"facts": (a0, y1, a1, y2), "chats": (b0, y1, b1, y2)}
    h._panel(h.pbox["facts"], "WHAT I LEARNED ABOUT YOU")
    h._panel(h.pbox["chats"], "EARLIER CONVERSATIONS")
    h.forget_until = 0.0  # FORGET ALL needs a second click before this time


def live_memory(h, t) -> None:
    _facts(h, h.pbox["facts"])
    _chats(h, h.pbox["chats"])


def _chats(h, box) -> None:
    """Requests and answers Toby can recall later, newest first. Deleting here is for good."""
    from . import memory

    x1, y1, x2, y2 = box
    have = memory.chats()
    h._badge(box, f"{len(have)} SAVED", theme.ACCENT)
    if not have:
        lines(h, x1 + 18, y1 + 48, "Nothing yet. I keep what you asked and what I answered, on this PC, so I can "
              "recall it later.", 9, H.DIM, x2 - x1 - 36)
        return

    def forget_all():
        if time.time() < h.forget_until:
            h.forget_until = 0.0
            memory.forget_chats()
            chat.forget()
            buddy.record("deleting all earlier conversations", tool="memory")
        else:
            h.forget_until = time.time() + 5

    def forget(text):
        memory.forget_chats(text)
        buddy.record("deleting an earlier conversation", tool="memory")

    sure = time.time() < h.forget_until
    _links(h, x2 - 18, y2 - 26, [("chatdel_all", "CLICK AGAIN TO FORGET ALL" if sure else "FORGET ALL", forget_all)])
    # shortcut: shows as many as fit, newest first; FORGET ALL reaches the rest
    for i, it in enumerate(reversed(have[-max(1, int((y2 - y1 - 90) // 40)):])):
        y, said, _, answer = y1 + 48 + i * 40, *it["text"].partition("\nToby answered: ")
        tag = hashlib.sha1(it["text"].encode()).hexdigest()
        left = _links(h, x2 - 18, y + 2, [(f"chatdel_{tag}", "DELETE", lambda w=it["text"]: forget(w))])
        h._text(x1 + 18, y, h.fit(" ".join(said.removeprefix("You said: ").split()), 10, left - x1 - 30), 10, H.TEXT)
        h._text(x1 + 18, y + 18, h.fit(f"{it.get('added', '')}   {' '.join(answer.split())}", 8, x2 - x1 - 36), 8, H.DIM)


def _facts(h, box) -> None:
    """What Toby knows about you, under the headings of about-you.md: when, what you said, and Delete."""
    from . import memory

    x1, y1, x2, y2 = box
    have = memory.facts()
    h._badge(box, f"{len(have)} FACTS", theme.ACCENT)
    if not have:
        lines(h, x1 + 18, y1 + 48, "Nothing yet. Say \"remember that …\", or let me ask during a chat.", 9, H.DIM,
              x2 - x1 - 36)

    def delete(fact):
        gone = memory.delete(fact)
        if gone:  # the log is on disk too, so it doesn't repeat what you deleted
            buddy.record("deleting a memory", lambda: memory.put_back(gone), tool="memory")

    def fix(fact):
        number = next((i for i, f in enumerate(memory.facts(), 1) if f["fact"] == fact), 0)
        if number:
            type_for_you(h, f"fix memory {number}: {fact}")

    def open_file():
        memory.open_file()
        h.step_aside()

    _links(h, x2 - 18, y2 - 26, [("memfile", "OPEN THE FILE", open_file)])
    # shortcut: shows as many as fit, the newest ones; "forget …" and the file reach the rest
    shown, room = {}, y2 - y1 - 82
    for f in reversed(have):
        room -= 40 + 24 * (f["section"] not in shown)
        if room < 0 and shown:
            break
        shown.setdefault(f["section"], []).append(f)
    y = y1 + 48
    for section, f in [(s, f) for s in [*memory.SECTIONS, *(s for s in shown if s not in memory.SECTIONS)] for f in shown.get(s, [])]:
        if f is shown[section][0]:
            h._text(x1 + 18, y, h.fit(section, 9, x2 - x1 - 36), 9, theme.ACCENT)
            y += 24
        fact = f["fact"]
        tag = fact.encode().hex()
        left = _links(h, x2 - 18, y + 2, [(f"memdel_{tag}", "DELETE", lambda w=fact: delete(w)),
                                          (f"memfix_{tag}", "FIX", lambda w=fact: fix(w)),
                                          (f"membox_{tag}", f"BOX: {memory.box(f).upper() or 'ANY'}",
                                           lambda w=fact: memory.next_box(w))])
        h._text(x1 + 18, y, h.fit(fact, 10, left - x1 - 30), 10, H.TEXT)
        source = f"{f.get('added', '')}   you said: {f['said']}" if f.get("said") else f.get("added", "")
        h._text(x1 + 18, y + 18, h.fit(source, 8, x2 - x1 - 36), 8, H.DIM)
        y += 40


# ------------------------------------------------------------------ config -----------

VOICE_GROUPS = (("natural", "KOKORO", "Natural. On this PC, works offline."),
                ("phonon", "PHONON", "Small and quick. On this PC, works offline."),
                ("windows", "WINDOWS", "Came with your PC. Speaks when no other voice can."))


BRAINS = {"smart": "Groq thinks. The smartest, with a free limit for each day.",
          "unlimited": "This PC thinks. No limit, but less smart. Web answers and looking at a window still go to Groq.",
          "auto": "Groq thinks. This PC takes over while Groq's limit or the internet is gone."}


def _brain(h, box) -> None:
    """Who thinks: Groq, a model on this PC (second.py), or whichever can."""
    x1, y1, x2, y2 = box
    cfg, rem, size = h.cfg, h._layout(*h.size[:2])["rem"], h.px(1)
    left, right = x1 + rem * 0.95, x2 - rem * 0.95

    def pick(mode: str) -> None:
        cfg["brain"] = mode
        config.save(cfg)

    def use(name: str) -> None:
        cfg["second_model"] = name
        config.save(cfg)

    def ask(name: str) -> None:
        h.removing = name

    def remove(name: str) -> None:
        h.removing = ""
        second.remove(name)

    models, brain = second.peek(), h.ov.assistant.brain if h.ov else None
    here = second.chosen(cfg, models)
    on_pc = cfg["brain"] == "unlimited" or bool(cfg["brain"] == "auto" and here and brain and brain.groq_away())
    model = here if on_pc else brain.current_model() if brain else cfg["model"]
    h._badge(box, "THIS PC" if on_pc else "GROQ", theme.ACCENT if model else H.AMBER)
    groq = h.usage.get("models", {}).get(brain.current_model() if brain else cfg["model"], {})
    left_today = f"{groq['left']} of {groq['limit']} requests" if "left" in groq else \
        f"{k(max(0, cfg['daily_token_budget'] - h.usage.get('tokens', 0)))} of {k(cfg['daily_token_budget'])} tokens"
    y = y1 + rem * 3.4
    for name, value in (("Thinks now", short_model(model) or "nobody: no model here yet"), ("Left at Groq today", left_today)):
        end = h.c.bbox(h._text(left, y, name, size, H.DIM, "w"))[2] + rem
        h._text(right, y, h.fit(value, h.px(0.88), right - end, h.mono), h.px(0.88), H.AMBER if value.startswith("nobody") else H.TEXT, "e", font=h.mono)
        y += rem * 1.7
    y += rem * 0.8
    for mode, (_, b) in zip(BRAINS, cols(left, right, (1 / 3,) * 3, rem * 0.6)):
        button(h, b, y, mode.upper(), lambda m=mode: pick(m), primary=cfg["brain"] == mode, width=(right - left - rem * 1.2) / 3,
               height=rem * 1.9, tag=f"brain_{mode}")
    y = lines(h, left, y + rem * 1.6, BRAINS[cfg["brain"]], size, H.DIM, right - left) + rem * 1.4
    h._text(left, y, H.spaced("MODELS FOR THIS PC"), h.px(0.76), H.TEXT, "w", font=h.font)
    y += rem * 1.2
    if models is None:
        y = lines(h, left, y, "They need Ollama, a free program, and I don't see it running. Is it on this PC already? "
                  "Then start it from the Start menu.", size, H.DIM, right - left) + rem * 1.6
        button(h, left + rem * 9, y, "GET OLLAMA", lambda: h.open_link(second.DOWNLOAD), width=rem * 9, height=rem * 1.9,
               tag="brain_ollama")
    elif not models:
        h._text(left, y, "Looking for Ollama…", size, H.DIM)
    high = rem * 3.2
    # shortcut: more models than fit aren't shown; add scrolling when somebody has that many
    for m in (models or [])[:int((y2 - rem - y) / high)]:
        mid, x = y + high * 0.45, left + rem * 0.6
        used = m["name"] == here
        if used:
            h.c.create_rectangle(left, y, right, y + high * 0.9, fill=H.SURFACE, width=0, tags="live")
            h.c.create_line(left, y, left, y + high * 0.9, fill=theme.ACCENT, width=2, tags="live")
        end, name = right - rem * 0.4, m["name"]
        about = f"{m['size'] / 1e9:.1f} GB · " + ("fits this PC" if m["fits"] else "too big for this PC")
        if name in second.SCORES:
            about += " · {} of {} test jobs right".format(*second.SCORES[name])
        coming, asking = second.getting.get("name") == name, m["here"] and h.removing == name
        if coming:
            buttons, about = [("STOP", second.stop)], f"getting it, {second.getting.get('percent', 0)}%"
        elif asking:
            buttons, about = [("KEEP", lambda: ask("")), ("REMOVE IT", lambda n=name: remove(n))], "Remove it from this PC?"
        elif m["here"]:
            buttons = [("REMOVE", lambda n=name: ask(n))] + [("USE", lambda n=name: use(n))] * (m["fits"] and not used)
        else:
            buttons = [("GET", lambda n=name: second.get(n))] * (m["fits"] and not second.getting)
        for label, act in buttons:
            tag = f"brain_{label}_{name}"
            button(h, end, mid, label, act, primary=label in ("GET", "USE"), width=rem * 3.4, height=rem * 1.7, tag=tag)
            end = h.c.bbox(tag)[0] - rem * 0.5
        if used and not asking:
            end = h.c.bbox(h._text(end - rem * 0.3, mid, H.spaced("IN USE"), h.px(0.7), theme.ACCENT, "e", font=h.font))[0] - rem
        h._text(x, mid - rem * 0.65, h.fit(m["name"], h.px(0.88), end - x, h.mono), h.px(0.88),
                theme.TITLE if used else H.TEXT if m["fits"] else H.DIM, "w", font=h.mono)
        h._text(x, mid + rem * 0.6, h.fit(about, size, end - x), size, H.AMBER if asking else H.DIM, "w")
        y += high


def static_config(h, C) -> None:
    x1, y1, x2, y2 = C
    g = int(h.size[0] * 0.012)
    foot = y2 - int(h._layout(*h.size[:2])["rem"] * 8.4)
    (a1, a2), (b1, b2), (c1, c2) = cols(x1, x2, (0.31, 0.31, 0.38), g)
    half = (y1 + foot - g) // 2
    h.pbox = {"natural": (a1, y1, a2, foot), "phonon": (b1, y1, b2, half), "windows": (b1, half + g, b2, foot),
              "speak": (a1, foot + g, b2, y2), "brain": (c1, y1, c2, y2)}
    for engine, title, _ in VOICE_GROUPS:
        h._panel(h.pbox[engine], title)
    h._panel(h.pbox["speak"], "HOW I SPEAK")
    h._panel(h.pbox["brain"], "BRAIN")
    h.removing = ""  # the model you're asked about
    h.voices_here = None


def live_config(h, t) -> None:
    ov, cfg, rem, size = h.ov, h.cfg, h._layout(*h.size[:2])["rem"], h.px(1)
    getting = bool(ov and ov.voice_installing)
    if h.voices_here is None or h.voices_here[0] != getting:  # looking for the files takes too long for every frame
        h.voices_here = getting, {"natural": kokoro.available(), "phonon": phonon.ready(), "windows": True}
    installed = ov._voice_names() if ov else []
    default = (cfg["voice_name"] or (ov.voice.label if ov and ov.voice else "")).lower()
    voices = {"natural": [(v, name, kokoro.kind(v)) for v, name in kokoro.VOICES.items()],
              "phonon": [(v, name, phonon.kind(v)) for v, name in phonon.VOICES.items()],
              "windows": [(v, v.replace("Microsoft ", "").replace(" Desktop", ""), "") for v in installed]}
    now = {"natural": kokoro.mix(cfg["natural_voice"])[0], "phonon": cfg["phonon_voice"],
           "windows": next((v for v in installed if default in v.lower()), "")}
    for engine, _, about in VOICE_GROUPS:
        box = x1, y1, x2, y2 = h.pbox[engine]
        here, mine = h.voices_here[1][engine], cfg["voice"] and cfg["voice_engine"] == engine
        wait = getting and not here and mine
        h._badge(box, "GETTING IT…" if wait else "NOT HERE YET" if not here else "YOUR VOICE" if mine else "READY",
                 H.AMBER if wait else theme.ACCENT if mine and here else H.DIM)
        left, right, high = x1 + rem * 0.95, x2 - rem * 0.95, rem * 2.3
        h._text(left, y1 + rem * 3, h.fit(about, size, right - left), size, H.DIM, "w")
        y = y1 + rem * 5
        # shortcut: more Windows voices than fit aren't shown; /settings goes through all of them
        for n, (voice, name, kind) in enumerate(voices[engine][:int((y2 - rem * (0.8 if here else 3.6) - y) / high + 0.5)]):
            on, tag = mine and here and voice == now[engine], ("live", f"voice_{engine}_{n}")
            state = "" if not here else "PLAY" if not on else "STARTING…" if not ov or not ov.voice else \
                "SPEAKING" if ov.voice.talking() else "IN USE"
            h.c.create_rectangle(left, y - high * 0.44, right, y + high * 0.44, fill=H.SURFACE if on else H.PANEL, width=0, tags=tag)
            if on:
                h.c.create_line(left, y - high * 0.44, left, y + high * 0.44, fill=theme.ACCENT, width=2, tags=tag)
            x, r = left + rem * 0.8, rem * 0.35
            h.c.create_polygon(x, y - r, x, y + r, x + r * 1.7, y, fill=theme.ACCENT if here else H.LINE, tags=tag)
            end = right - rem * 0.6
            if state:
                end = h.c.bbox(h._text(end, y, H.spaced(state), h.px(0.7), theme.ACCENT if on else H.DIM, "e", font=h.font, tag=tag))[0] - rem * 0.6
            words = kokoro.label(cfg) if on and engine == "natural" else name  # with what you mixed in
            shown = h._text(x + rem * 1.2, y, h.fit(words, size, end - x - rem * 1.2), size, theme.TITLE if on else H.TEXT if here else H.DIM, "w", tag=tag)
            x = h.c.bbox(shown)[2] + rem * 0.7
            if kind and x + h.measure(kind, size) < end:
                h._text(x, y, kind, size, H.DIM, "w", tag=tag)
            if ov:
                h._bind_once(tag[1], lambda e=engine, v=voice: ov.pick_voice(e, v))
            y += high
        if not here and ov and not getting:
            button(h, right, y + rem * 0.4, "GET IT", lambda e=engine, v=now[engine]: ov.pick_voice(e, v), width=rem * 6, height=rem * 1.9,
                   tag=f"get_{engine}")
            cost = "about 209 MB" if engine == "natural" else phonon.SIZE
            h._text(left, y + rem * 0.4, h.fit(f"{cost}, once. Free.", size, right - left - rem * 7), size, H.DIM, "w")

    _brain(h, h.pbox["brain"])
    x1, y1, x2, y2 = h.pbox["speak"]
    x, y, high = x1 + rem * 0.95, y1 + rem * 3.6, rem * 1.9
    if not ov:
        h._text(x, y, "Start Toby to pick a voice.", size, H.DIM, "w")
        return
    for tag, before, label, act in (("voice_on", "Voice", "ON" if cfg["voice"] else "OFF", ov._toggle_voice),
                                    ("voice_slower", "Speed", "–", lambda: ov._change_rate(-1)),
                                    ("voice_faster", f"{cfg['voice_rate']:+d}", "+", lambda: ov._change_rate(1))):
        x = h.c.bbox(h._text(x, y, before, size, H.TEXT, "w"))[2] + rem * 0.8 + rem * 3
        button(h, x, y, label, act, primary=label == "ON", width=rem * 3, height=high, tag=tag)
        x += rem * (0.8 if label == "–" else 2)
    more = h.c.bbox(h._text(x2 - rem * 0.95, y, H.spaced("ALL SETTINGS") + "  ›", h.px(0.76), theme.ACCENT, "e", font=h.font, tag=("live", "all_settings")))[0]
    h._bind_once("all_settings", lambda: finder.open_setting(h, "Voice"))
    h._text(x, y, h.fit(ov.voice_status["text"].cget("text"), size, more - x - rem), size, H.DIM, "w")  # also how far a download is
    x, y = x1 + rem * 0.95, y + rem * 2.2
    hint = h.c.bbox(h._text(x2 - rem * 0.95, y, "Click a voice: you hear it, and I use it from now on.", size, H.DIM, "e"))[0]
    level = cfg["starts_talking"]
    x = h.c.bbox(h._text(x, y, "Starts talking", size, H.TEXT, "w"))[2] + rem * 0.8 + rem * 6
    button(h, x, y, level.upper(), ov._cycle_chat, primary=level != "off", width=rem * 6, height=high, tag="starts_talking")
    h._text(x + rem * 0.8, y, h.fit(ov.starts_talking(), size, hint - x - rem * 2), size, H.DIM, "w")


STATIC = {"skills": static_skills, "approvals": static_approvals, "tasks": static_tasks, "schedule": static_schedule,
          "usage": static_usage, "connections": static_connections, "log": static_log, "memory": static_memory,
          "config": static_config}
LIVE = {"skills": live_skills, "approvals": live_approvals, "tasks": live_tasks, "schedule": live_schedule,
        "usage": live_usage, "connections": live_connections, "log": live_log, "memory": live_memory,
        "config": live_config}
