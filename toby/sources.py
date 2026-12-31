"""A memory you can check: where Toby knows something from, how sure he is, and what belongs together.

    "how do you know that?"               → about what he just said
    "how do you know where I live?"       → the line, your words and the day
    "tell me everything about Sam"        → facts, reminders, projects, notes and earlier jobs that name Sam
    "export your memory"                  → a file in Documents, to read or take with you

Everything here is read from this PC, without the AI.
"""

from __future__ import annotations

import datetime as dt
import re

from . import chat, config, history, memory, private, reminders, tools, work

WHY = re.compile(r"(?:and )?(?:how (?:do|did|would) you know(?: about)?|where do you (?:know|have|get) (?:that|this|it) from|who told you|why do you think)"
                 r"(?: (?P<what>.+))?")
ALL = re.compile(r"(?:tell me |show me |what is |what'?s )?(?:everything|all) (?:you (?:know|have|remember) )?(?:about|on) (?P<all>.+)"
                 r"|what do you (?:know|remember|have) about (?P<name>.+)")
EXPORT = re.compile(r"(?:export|save|download|back up|give me|copy) (?:your|my|toby'?s|the) (?:whole )?memory(?: (?:to|as|in) (?:a |my )?(?:file|documents))?"
                    r"|(?:export|save|download) (?:everything|all) you know about me")
_THAT = {"that", "this", "it", "so", "all that", "all this"}
_OLD = 365  # days; after that he says himself that it may have changed


def _day(iso: str) -> str:
    try:
        day = dt.date.fromisoformat(iso)
    except ValueError:
        return "some time ago"
    return "today" if day == dt.date.today() else f"on {day.day} {day:%B %Y}"


def sure(fact: dict) -> str:
    """How sure Toby is of a fact, and until when it holds."""
    today, on = dt.date.today(), fact.get("on", "")
    if on and on < today.isoformat():
        return f"It was about {_day(on).removeprefix('on ')}, so it's over."
    if fact.get("seen"):
        return "That's a guess from what you often do, so I'm not sure."
    try:
        old = (today - dt.date.fromisoformat(fact.get("added", ""))).days > _OLD
    except ValueError:
        old = True
    return ("That's a while ago, so it may have changed." if old else "I'm sure: those are your words." if re.match(r"\W*(?:\w+\W+){0,3}remember\b", fact.get("said", ""), re.I)
            else "I put it in my own words, so tell me if it's wrong." if fact.get("said") else "It's in the file about you, and you can change it there.")


def where_from(fact: dict) -> str:
    said, day = fact.get("said"), _day(fact.get("added", ""))
    where = f"I saw it in what you do, last {day}" if fact.get("seen") else f"You told me {day}: “{said}”" if said else f"It's in about-you.md since {day.removeprefix('on ')}"
    return f"{fact['fact'].strip(' .')}. {where}. {sure(fact)}"


def _naming(what: str, have: list[dict]) -> list[dict]:
    """The facts that share the telling words with this, the best fit first."""
    words = memory.telling(what)
    hits = sorted(((len(words & memory.telling(f["fact"])), f) for f in have), key=lambda h: -h[0])
    return [f for n, f in hits if n and n == hits[0][0]][:3]


def why(what: str, last: tuple[str, str]) -> str | None:
    """last: what you asked before this, and what Toby answered."""
    have = memory.facts()
    if what and what not in _THAT:
        found = _naming(re.sub(r"^(?:that|about|where|what|when|who|if|whether) ", "", what), have)
        return "\n".join(map(where_from, found)) if found else None  # maybe it's about the world, so the AI's turn
    asked, said = last
    if not said:
        return None
    words = memory.telling(said)
    found = [f for f in have if len(memory.telling(f["fact"]) & words) >= min(2, len(memory.telling(f["fact"]))) and memory.telling(f["fact"])][:3]
    return "\n".join(map(where_from, found)) if found else None


def _has(name: str, text: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I))


def together(name: str) -> list[str]:
    """Everything on this PC that names this person, project or thing, one line per kind."""
    out = []
    if found := [f["fact"].strip(" .") for f in memory.facts() if _has(name, f["fact"])]:
        out.append(f"I know: {'; '.join(found[-6:])}.")
    if found := [f"{dt.datetime.fromtimestamp(i['at']):%d %b %H:%M} {i['text']}" for i in reminders.saved() if _has(name, i["text"])]:
        out.append(f"Reminders: {'; '.join(found[:5])}.")
    for folder, kept in work._all().items():
        s = kept[-1] if kept else {}
        if _has(name, folder.replace("\\", "/").rsplit("/", 1)[-1]) or any(_has(name, str(s.get(k) or "")) for k in ("goal", "next", "decided")):
            parts = [f"goal: {s['goal']}" if s.get("goal") else "", f"decided: {'; '.join(s['decided'][-3:])}" if s.get("decided") else "",
                     f"next: {s['next']}" if s.get("next") else ""]
            out.append(f"Project {folder.replace(chr(92), '/').rsplit('/', 1)[-1]}, last worked on {_day(dt.date.fromtimestamp(s.get('started') or 0).isoformat())}. "
                       + ". ".join(p for p in parts if p))
    if found := [" ".join(n.lstrip("- ").split())[:100] for n in tools._notes() if _has(name, n)]:
        out.append(f"Notes: {'; '.join(found[-3:])}.")
    if found := [e["text"][:80] for e in history.past() if _has(name, e["text"])]:
        out.append(f"You asked me: {'; '.join(found[:4])}.")
    return out


def export() -> str:
    """All facts with their source and day, as a file you can read."""
    lines = ["# What Toby knows about you", "", f"Saved on {dt.date.today()}. Changing this copy changes nothing in Toby.", ""]
    by: dict[str, list[dict]] = {}
    for f in memory.facts():
        by.setdefault(f["section"], []).append(f)
    for section, found in by.items():
        lines += [f"## {section}", ""] + [f"- {f['fact']}\n  - {where_from(f).removeprefix(f['fact'].strip(' .') + '. ')}" for f in found] + [""]
    folder = tools.known_folder("documents")
    path = next(p for n in range(1, 1000) if not (p := folder / f"Toby memory {dt.date.today()}{f' ({n})' * (n > 1)}.md").exists())
    config.write_file(path, "\n".join(lines))
    return str(path)


def forget_too(about: str) -> list[dict]:
    """Earlier conversations about something you had Toby forget go too. Returns them, for bring_back()."""
    about = about.strip(" .")
    gone = [it for it in memory.chats() if _has(about, it["text"])] if about else []
    for it in gone:
        memory.forget_chats(it["text"])
    return gone


def bring_back(chats: list[dict]) -> None:
    memory._index_later(chats)


def understand(t: str, last: tuple[str, str]) -> str | None:
    """The answer to one of the lines above (normalized text), or None: the AI's turn."""
    if EXPORT.fullmatch(t):
        if private.quiet():
            return private.NO
        return f"Saved: {export()}. It has all I know about you, with where it's from." if memory.facts() else "There's nothing in it yet."
    if m := WHY.fullmatch(t):
        return None if chat.talking() and not m["what"] else why(m["what"] or "", last)
    m = ALL.fullmatch(t)
    name = re.sub(r"^(?:my|the) ", "", (m["all"] or m["name"]).strip()) if m else ""
    if not name or name in ("me", "you", "yourself", "us", "myself"):
        return None
    found = together(name)
    # "what do you know about Mars" is a question about the world, also when one note has that word
    return "\n".join(found) if found and (m["all"] or len(found) > 1 or found[0].startswith(("Project", "I know"))) else None
