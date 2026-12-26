"""Toby's memory: short facts about you, kept on this PC in memory.json.

    "remember that my project folder is D:\\work"   → saved (locally, no AI needed)
    "what do you know about me?"                    → listed
    "forget my project folder"                      → removed

Every AI request includes the remembered facts in the system prompt, so "open my
project" just works. That's the only way they leave the PC. The file is plain JSON;
you can read or edit it yourself.

Each fact is in a box: work, personal, or any (""). Toby guesses it from the words, and you can change it on
the MEMORY page. A request gets work and any; if it's about something personal, personal and any. A casual
chat is the other way round. So your health or family don't end up in a work answer by accident.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import threading

from . import config, semantic

MEMORY_FILE = config.HOME / "memory.json"
MAX_FACTS = 100
PROMPT_CHARS = 1500  # cap on how much memory goes into each AI request


def facts() -> list[dict]:
    try:
        data = json.loads(MEMORY_FILE.read_text("utf-8"))
        return [f for f in data if isinstance(f, dict) and f.get("fact")]
    except (OSError, ValueError):
        return []


def _save(items: list[dict]) -> None:
    config.ensure_home()
    MEMORY_FILE.write_text(json.dumps(items[-MAX_FACTS:], indent=2, ensure_ascii=False), "utf-8")


# shortcut: plain English words; a small AI label per fact if the guesses turn out to be wrong too often
WORK = re.compile(r"\b(?:work(?:ing|s|ed)?|jobs?|office|boss|manager|colleagues?|cowork\w*|clients?|customers?|meetings?|projects?"
                  r"|deadlines?|reports?|teams?|invoices?|compan(?:y|ies)|sprints?|repos?|code|coding|presentations?|slides"
                  r"|stud(?:y|ying|ies)|exams?|class(?:es)?|courses?|school|college|university|homework|assignments?|thesis)\b", re.I)
PERSONAL = re.compile(r"\b(?:famil(?:y|ies)|mom|mum|mother|dad|father|parents?|sisters?|brothers?|sons?|daughters?|kids?|child(?:ren)?"
                      r"|wife|husband|spouse|girlfriend|boyfriend|dating|relationships?|friends?|birthdays?|anniversar(?:y|ies)|wedding"
                      r"|doctors?|dentist|hospital|surgery|therap\w*|medicines?|medication|pills?|ill|sick|health|allerg\w*|diet|gym"
                      r"|pregnan\w*|depress\w*|anxiety|holidays?|vacation|hobb(?:y|ies)|pets?|cats?|dogs?|gifts?|loans?|debts?)\b", re.I)
BOXES = ("", "work", "personal")


def box(fact: dict) -> str:
    """Which box a fact is in: your choice, else a guess. Both kinds of words: personal, the careful side."""
    if fact.get("box") in BOXES:
        return fact["box"]
    return "personal" if PERSONAL.search(fact["fact"]) else "work" if WORK.search(fact["fact"]) else ""


def boxes(text: str, chat: bool = False) -> set[str]:
    """The boxes that may be used for this request, or for these lines of a chat."""
    about = {name for name, words in (("work", WORK), ("personal", PERSONAL)) if words.search(text)}
    return {""} | (about or {"personal" if chat else "work"})


def next_box(fact: str) -> None:
    """You clicked the box on the MEMORY page: any → work → personal → any."""
    items = facts()
    for f in items:
        if f["fact"] == fact:
            f["box"] = BOXES[(BOXES.index(box(f)) + 1) % len(BOXES)]
    _save(items)


MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november",
          "december"]
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def day_in(text: str) -> str:
    """The one day a fact is about ("my exam is on Friday"), as 2026-12-25, or "". Not "every Friday"."""
    t, today = text.lower(), dt.date.today()
    if re.search(r"\b(?:every|each|always|usually|last|since|was|were)\b|\bon \w+days\b", t):
        return ""
    if re.search(r"\btomorrow\b", t):
        return (today + dt.timedelta(days=1)).isoformat()
    if re.search(r"\b(?:is|are) (?:today|tonight)\b", t):
        return today.isoformat()
    m = re.search(rf"\b(?:on|this|next|is) ({'|'.join(DAYS)})\b", t)
    if m:
        return (today + dt.timedelta(days=(DAYS.index(m[1]) - today.weekday() - 1) % 7 + 1)).isoformat()
    months = "|".join(MONTHS)
    m = re.search(rf"\b(?P<m>{months}) (?P<d>\d\d?)(?:st|nd|rd|th)?\b|\b(?P<d2>\d\d?)(?:st|nd|rd|th)?(?: of)? (?P<m2>{months})\b", t)
    if not m:
        return ""
    try:
        day = dt.date(today.year, MONTHS.index(m["m"] or m["m2"]) + 1, int(m["d"] or m["d2"]))
        return (day if day >= today else day.replace(year=today.year + 1)).isoformat()
    except ValueError:  # "February 30"
        return ""


def remember(fact: str, said: str = "") -> bool:
    """Save a fact, with the words of yours it came from. Returns False if it was already known (or empty)."""
    fact = " ".join(fact.split()).strip(" .")
    if not fact:
        return False
    items = facts()
    if any(f["fact"].lower() == fact.lower() for f in items):
        return False
    items.append({"fact": fact, "added": dt.date.today().isoformat(), "said": " ".join(said.split())[:300]})
    if day_in(fact):
        items[-1]["on"] = day_in(fact)  # chat.py asks about it that day, and how it went after
    _save(items)
    _index_add([fact], [{"kind": "fact", "added": items[-1]["added"]}])
    return True


FOLLOW_UP = 3  # days after the day in a fact in which Toby may still ask how it went


def to_follow_up() -> dict | None:
    """A fact whose day has just passed, if Toby hasn't asked how it went yet."""
    today = dt.date.today()
    since = (today - dt.timedelta(days=FOLLOW_UP)).isoformat()
    return next((f for f in facts() if since <= f.get("on", "") < today.isoformat() and not f.get("asked")), None)


def followed_up(fact: str) -> None:
    """Toby asked how it went: once is enough."""
    items = facts()
    for f in items:
        if f["fact"] == fact:
            f["asked"] = True
    _save(items)


def forget(about: str, exact: bool = False) -> list[str]:
    """Remove every fact that mentions `about` (exact: only that very fact). Returns what was removed."""
    about = " ".join(about.split()).strip(" .").lower()
    items = facts()
    gone = [f["fact"] for f in items
            if about and (about == f["fact"].lower() if exact else about in f["fact"].lower())]
    if gone:
        _save([f for f in items if f["fact"] not in gone])
        if semantic.available():
            _index_remove(lambda it: not (it.get("kind") == "fact" and it["text"] in gone))
    return gone


def delete(fact: str) -> list[dict]:
    """Remove exactly this fact. Returns what was removed, for put_back()."""
    gone = [f for f in facts() if f["fact"] == fact]
    forget(fact, exact=True)
    return gone


def change(number: int, new: str) -> tuple[str, str] | None:
    """Correct fact `number` (1 = oldest, as on the MEMORY page). Returns (old, new), or None if that can't be done."""
    items, new = facts(), " ".join(new.split()).strip(" .")
    if not new or not 1 <= number <= len(items) or any(f["fact"].lower() == new.lower() for f in items):
        return None
    old = items[number - 1]["fact"]
    items[number - 1]["fact"] = new
    items[number - 1].pop("on", None)
    items[number - 1].pop("asked", None)
    if day_in(new):
        items[number - 1]["on"] = day_in(new)
    _save(items)
    if semantic.available():
        _index_remove(lambda it: not (it.get("kind") == "fact" and it["text"] == old))
    _index_add([new], [{"kind": "fact", "added": items[number - 1].get("added", "")}])
    return old, new


def put_back(gone: list[dict]) -> None:
    """Undo a delete: the facts come back with their date and your words, where they were by date."""
    items = facts()
    gone = [g for g in gone if g["fact"] not in {f["fact"] for f in items}]
    if gone:
        _save(sorted(items + gone, key=lambda f: f.get("added", "")))
        _index_add([g["fact"] for g in gone], [{"kind": "fact", "added": g.get("added", "")} for g in gone])


def _index_add(texts: list[str], metas: list[dict]) -> None:
    """Also store it for search by meaning (optional: skipped if unavailable)."""
    if not semantic.available():
        return
    try:
        semantic.index("memory").add(texts, metas)
    except semantic.SemanticUnavailable:  # the model is busy: you don't wait for that
        with _late_lock:
            _late.extend({"text": t, **m} for t, m in zip(texts, metas))
        threading.Thread(target=_add_late, daemon=True, name="toby-remember").start()


# shortcut: only in memory, so stopping Toby in those seconds loses them; write them to disk if that ever happens
_late: list[dict] = []  # what the index gets as soon as the model has time
_late_lock = threading.Lock()
_adding = threading.Lock()  # one thread at a time empties it


def _add_late() -> None:
    with _adding:
        while _late:
            item = _late[0]
            try:
                semantic.index("memory").add([item["text"]], [{k: v for k, v in item.items() if k != "text"}],
                                             background=True, wanted=lambda item=item: any(i is item for i in _late))
            except semantic.SemanticUnavailable:  # it can't load at all
                _late.clear()
                return
            with _late_lock:
                _late[:] = [i for i in _late if i is not item]


def _index_remove(keep_if) -> int:
    """Forget every item for which keep_if(item) is False, also those that aren't in the index yet."""
    with _late_lock:
        before = len(_late)
        _late[:] = [i for i in _late if keep_if(i)]
        early = before - len(_late)
    return early + semantic.index("memory").remove(keep_if)


def remember_chat(said: str, reply: str, others: bool = False) -> None:
    """Keep a finished exchange so it can be recalled by meaning later.
    others: the answer may have text from others in it, like a mail (trust.py)."""
    _index_add([f"You said: {said}\nToby answered: {reply}"],
               [{"kind": "chat", "added": dt.date.today().isoformat(), **({"others": True} if others else {})}])


def chats() -> list[dict]:
    """The earlier conversations Toby can recall, oldest first."""
    if not semantic.available():
        return []
    return [it for it in list(semantic.index("memory").items) if it.get("kind") == "chat"]


def forget_chats(text: str = "") -> int:
    """Delete one earlier conversation, or all of them. For good. Returns how many went."""
    if not semantic.available():
        return 0
    return _index_remove(lambda it: it.get("kind") != "chat" or bool(text) and it["text"] != text)


# shortcut: common English wordings; have the AI label its own answer if stale ones still get through
ASKS = re.compile(r"\?(?=[\s\"”')]|$)|\blet me know (?:if|which|whether|when|what)\b|\b(?:shall|should) I\b|\bif you(?:'d| would) like\b", re.I)
FAILED = re.compile(r"\b(?:(?:could|can|did|do|was|were|is|are)(?:n't| not)|cannot|unable|fail(?:ed|s)?|cancel+ed|declined|sorry|gave up)\b", re.I)


def stale(chat: str) -> bool:
    """An old exchange that only confuses a new request: Toby asked something, or it failed or was cancelled."""
    said, _, reply = chat.replace("’", "'").partition("\nToby answered: ")
    return bool(ASKS.search(reply) or FAILED.search(reply)
                or re.fullmatch(r"You said: (?:yes|yeah|yep|no|nope|ok|okay|sure)\W*", said, re.I))


RELATED_MIN = 0.64  # bge-small: related items score 0.66+, unrelated ones reach ~0.62


def related(query: str, k: int = 3, min_score: float | None = None, only: set[str] | None = None) -> list[dict]:
    """Facts and past chats that mean something close to `query`, without the stale ones. only: the boxes that may be used."""
    if not semantic.available():
        return []
    now = {f["fact"]: box(f) for f in facts()}  # a conversation has no choice of yours, so its words decide

    def may(it: dict) -> bool:
        if it.get("kind") == "chat" and stale(it["text"]):
            return False
        return only is None or (now.get(it["text"]) if it.get("kind") == "fact" else box({"fact": it["text"]})) in only

    try:
        found = semantic.index("memory").search(query, k=k, min_score=RELATED_MIN if min_score is None else min_score,
                                                 where=may)
        return [it for _, it in found]
    except semantic.SemanticUnavailable:
        return []


def for_prompt(only: set[str] | None = None) -> str:
    """The newest facts that fit in PROMPT_CHARS, as lines for the system prompt. only: from these boxes."""
    lines, size = [], 0
    for f in reversed([f for f in facts() if only is None or box(f) in only]):
        if size + len(f["fact"]) > PROMPT_CHARS:
            break
        lines.append(f"- {f['fact']}")
        size += len(f["fact"]) + 3
    return "\n".join(reversed(lines))
