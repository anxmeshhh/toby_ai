"""Toby's memory: what he knows about you, in about-you.md in his folder on this PC.

    "remember that my project folder is D:\\work"   → saved (locally, no AI needed)
    "what do you know about me?"                    → listed
    "forget my project folder"                      → removed

The file is made to be read and changed by you: a few headings, and one line per fact. What you change in it counts
at once. Toby only ever touches the one line he adds, changes or removes, so your own headings and order stay.
What you don't need to see (when, your own words, the box) is in about-you.json, by the text of the line. A line
without that is a normal fact. What you delete, there or by asking Toby, he doesn't learn by himself again; that list
has only fingerprints (_key), so what you had him forget isn't written down anywhere.

AI requests include remembered facts in the system prompt, so "open my project" just works. That's the only way they
leave the PC.

Each fact is in a box: work, personal, or any (""). Toby guesses it from the words, and you can change it on
the MEMORY page. A request gets work and any; if it's about something personal, personal and any. A casual
chat is the other way round. So your health or family don't end up in a work answer by accident.
"""

from __future__ import annotations

import codecs
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import threading
import time
from types import SimpleNamespace

from . import config, private, semantic

MEMORY_FILE = config.HOME / "about-you.md"
DETAILS_FILE = config.HOME / "about-you.json"
OLD_FILE = config.HOME / "memory.json"  # before about-you.md; moved over once
MAX_FACTS = 300  # from here on Toby learns nothing more by himself; he never drops a line of yours
PROMPT_CHARS = 1500  # cap on how much memory goes into each AI request
SECTIONS = ("Basics", "Work and projects", "People", "Likes and dislikes", "Habits", "How Toby should be")
TITLE = "About you"
NEW_FILE = [f"# {TITLE}", "", "What Toby knows about you. Change, add or delete any line: it counts as soon as you save.",
            *(line for name in SECTIONS for line in ("", f"## {name}"))]
SAVING = 2  # seconds in which an empty file means that your editor is just saving it

_lock = threading.RLock()  # around every look at the two files


# ---- the file -------------------------------------------------------------------------------------

def _parse(lines: list[str]) -> list[tuple[int, str, str]]:
    """(line number, section, fact) of every fact. Under a heading a line counts without its dash too."""
    section, found, seen = "", [], set()
    for n, line in enumerate(lines):
        line = " ".join(line.split())
        if heading := re.fullmatch(r"#+ (.+)", line):
            name = heading[1].strip("# ")
            section = "" if name.lower() == TITLE.lower() else next((s for s in SECTIONS if s.lower() == name.lower()), name)
            continue
        dash = re.match(r"[-*+] (?=.)", line)
        fact = line[2:] if dash else line if section and re.search(r"\w", line) and not line.startswith("<!--") else ""
        if fact and fact.lower() not in seen:
            seen.add(fact.lower())
            found.append((n, section or SECTIONS[0], fact))
    return found


def _read_file() -> list[str]:
    """The lines of about-you.md, in whatever encoding your editor saved it. Raises OSError when it can't be read now."""
    try:
        raw = MEMORY_FILE.read_bytes()
    except FileNotFoundError:
        return []
    try:
        text = raw.decode("utf-16" if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    if not text.strip() and time.time() - MEMORY_FILE.stat().st_mtime < SAVING:
        raise PermissionError("about-you.md is being saved")
    return text.splitlines()


def _load() -> SimpleNamespace:
    """Both files as one: .lines, .about ({fact: details}, oldest first), .gone (fingerprints). What you changed in the
    file by hand since the last look is worked in, and named in .new and .deleted."""
    lines = _read_file()
    try:  # locked for a moment is not the same as empty: that would lose every date and what you deleted
        details = json.loads(DETAILS_FILE.read_text("utf-8"))
    except (FileNotFoundError, ValueError):
        details = {}
    details = details if isinstance(details, dict) else {}
    about, here = dict(details.get("facts", {})), [fact for _, _, fact in _parse(lines)]
    doc = SimpleNamespace(lines=lines, read=list(lines), about=about, gone=list(details.get("gone", [])), new=[f for f in here if f not in about],
                          deleted=[f for f in about if f not in here])
    _forgotten(doc, doc.deleted)
    for fact in doc.new:
        _known(doc, fact, _details(fact))
    if OLD_FILE.exists():
        _move_over(doc)
    elif lines and (doc.new or doc.deleted):  # no file at all: only the next write makes that final
        _store(doc)
    return doc


def _store(doc: SimpleNamespace) -> None:
    if doc.lines != doc.read:  # untouched when only the details changed, so your editor has nothing to reload
        if _read_file() != doc.read:  # you saved it just now: _edit() starts again from what is there
            raise PermissionError("about-you.md was changed meanwhile")
        config.write_file(MEMORY_FILE, "\n".join(doc.lines).rstrip() + "\n")
        doc.read = _read_file()
    config.write_file(DETAILS_FILE, json.dumps({"facts": doc.about, "gone": doc.gone[-1000:]}, indent=1, ensure_ascii=False))
    if (doc.new or doc.deleted) and semantic.available():
        deleted, new = set(doc.deleted), set(doc.new)
        _index_remove(lambda it: not (it.get("kind") == "fact" and it["text"] in deleted | new))
        _index_later([{"text": f, "kind": "fact", "added": doc.about[f].get("added", "")} for f in doc.new if f in doc.about])
    doc.new, doc.deleted = [], []


def _edit(change):
    """change(doc) works on what is in the files right now; when it returns something, that is saved. Returns the same."""
    for left in range(10 * SAVING + 5, -1, -1):
        try:
            with _lock:
                doc = _load()
                result = change(doc)
                if result:
                    _store(doc)
                return result
        except OSError:  # your editor has it open for a moment
            if not left:
                raise
        time.sleep(0.1)


def _move_over(doc: SimpleNamespace) -> None:
    """memory.json from before: every fact gets its line, and only when all of them are there does the old file go.
    A damaged one is never thrown away: it's put aside, and Toby says so."""
    try:
        if time.time() - OLD_FILE.stat().st_mtime < SAVING:  # maybe half written: look again later
            return
        found = json.loads(OLD_FILE.read_text("utf-8"))
    except OSError:
        return
    except ValueError:
        found = None
    old = [f for f in found if isinstance(f, dict) and f.get("fact")] if isinstance(found, list) else []
    for f in old:
        fact = " ".join(str(f["fact"]).split())
        if fact and not _find(doc, fact) and _key(fact) not in doc.gone:
            _add_line(doc, fact)
            _known(doc, fact, {k: v for k, v in f.items() if k != "fact"})
    _store(doc)
    there = {fact.lower() for _, _, fact in _parse(_read_file())}
    if isinstance(found, list) and len(old) == len(found) and all(
            " ".join(str(f["fact"]).split()).lower() in there or _key(str(f["fact"])) in doc.gone for f in old):
        OLD_FILE.unlink()
        return
    from . import buddy

    aside = OLD_FILE.with_name(f"memory-damaged-{int(time.time())}.json")
    OLD_FILE.rename(aside)
    buddy.notify(f"My old memory file is damaged, so I couldn't take over everything. I kept it as {aside.name}, next to about-you.md.",
                 "memory", asked=True)


def _find(doc: SimpleNamespace, fact: str) -> str:
    """The fact in the file that says the same, as it is written there, or ""."""
    return next((f for _, _, f in _parse(doc.lines) if f.lower().strip(" .") == fact.lower().strip(" .")), "")


def dont_learn(fact: str) -> None:
    """Toby asks about this once: without your yes he doesn't bring it up again, also after a restart."""
    def change(doc):
        doc.gone.append(_key(fact))
        return True

    _edit(change)


def _add_line(doc: SimpleNamespace, fact: str, section: str = "") -> None:
    """At the end of its section."""
    if not any(line.strip() for line in doc.lines):
        doc.lines = list(NEW_FILE)
    section = section or section_for(fact)
    heads = [(n, re.sub(r"^#+ ", "", line.strip()).strip("# ").lower()) for n, line in enumerate(doc.lines)
             if re.match(r"\s*#+ ", line)]
    at = next((i for i, (_, name) in enumerate(heads) if name == section.lower()), None)
    if at is None:
        doc.lines += ["", f"## {section}", f"- {fact}"]
        return
    end = heads[at + 1][0] if at + 1 < len(heads) else len(doc.lines)
    while not doc.lines[end - 1].strip():
        end -= 1
    doc.lines.insert(end, f"- {fact}")


def _drop_lines(doc: SimpleNamespace, gone: list[str]) -> None:
    low = {g.lower() for g in gone}
    doc.lines = [line for n, line in enumerate(doc.lines) if not any(f.lower() in low for _, _, f in _parse(["## x", line]))]
    _forgotten(doc, gone)


# shortcut: other words for the same thing ("moved to Pune", "lives in Pune") have another fingerprint; compare meanings if
# Toby learns deleted things again too often
_SMALL = set("a an and are am at be been has have he her his i in is it its me my of on our she that the their they this to "
             "was we were with you your".split())


def _key(fact: str) -> str:
    """The fingerprint of a fact: the same for "I live in Pune" and "Lives in Pune."."""
    words = {w.rstrip("s")[:6] for w in re.findall(r"\w+", fact.lower()) if w not in _SMALL}
    return hashlib.sha1(" ".join(sorted(words)).encode()).hexdigest()


def _forgotten(doc: SimpleNamespace, facts_: list[str]) -> None:
    if not facts_:  # nearly always, and the HUD looks for every frame
        return
    for fact in facts_:
        seen = doc.about.pop(fact, {}).get("seen")
        doc.gone += [f"seen:{seen}"] if seen else []
    still = {_key(f) for _, _, f in _parse(doc.lines)}  # you only changed how it's written
    doc.gone += [k for k in dict.fromkeys(map(_key, facts_)) if k not in still and k not in doc.gone]


def _known(doc: SimpleNamespace, fact: str, details: dict) -> None:
    doc.about[fact] = details
    doc.gone = [k for k in doc.gone if k not in (_key(fact), f"seen:{details.get('seen')}")]


def _details(fact: str, said: str = "") -> dict:
    found = {"added": dt.date.today().isoformat()}
    if said:
        found["said"] = " ".join(said.split())[:300]
    if day_in(fact):
        found["on"] = day_in(fact)  # chat.py asks about it that day, and how it went after
    return found


def facts() -> list[dict]:
    """Everything Toby knows about you, oldest first: {"fact", "section", "added", and maybe "said", "box", "on", "asked", "seen"}."""
    try:
        with _lock:
            doc = _load()
    except OSError:
        return []
    where = {fact: section for _, section, fact in _parse(doc.lines)}
    return [{"fact": fact, "section": where[fact], **details} for fact, details in doc.about.items() if fact in where]


def sections() -> dict[str, list[str]]:
    """What is under each heading of the file, also the empty ones; headings you made yourself come last."""
    found = {name: [] for name in SECTIONS}
    for f in facts():
        found.setdefault(f["section"], []).append(f["fact"])
    return found


def open_file() -> None:
    """Open about-you.md in your own editor; Notepad when no app is set up for .md files."""
    if not MEMORY_FILE.exists():
        config.write_file(MEMORY_FILE, "\n".join(NEW_FILE) + "\n")
    try:
        os.startfile(MEMORY_FILE)
    except OSError:
        subprocess.Popen(["notepad.exe", str(MEMORY_FILE)])


def unwanted(fact: str) -> bool:
    """You deleted this before, so Toby doesn't learn it again by himself. "Remember that …" always works."""
    try:
        with _lock:
            return _key(fact) in _load().gone
    except OSError:  # he can't tell now, so he doesn't learn it
        return True


# shortcut: plain English words; a small AI label per fact if the guesses turn out to be wrong too often
WORK = re.compile(r"\b(?:work(?:ing|s|ed)?|jobs?|office|boss|manager|colleagues?|cowork\w*|clients?|customers?|meetings?|projects?"
                  r"|deadlines?|reports?|teams?|invoices?|compan(?:y|ies)|sprints?|repos?|code|coding|presentations?|slides"
                  r"|stud(?:y|ying|ies)|exams?|class(?:es)?|courses?|school|college|university|homework|assignments?|thesis)\b", re.I)
PERSONAL = re.compile(r"\b(?:famil(?:y|ies)|mom|mum|mother|dad|father|parents?|sisters?|brothers?|sons?|daughters?|kids?|child(?:ren)?"
                      r"|wife|husband|spouse|girlfriend|boyfriend|dating|relationships?|friends?|birthdays?|anniversar(?:y|ies)|wedding"
                      r"|doctors?|dentist|hospital|surgery|therap\w*|medicines?|medication|pills?|ill|sick|health|allerg\w*|diet|gym"
                      r"|pregnan\w*|depress\w*|anxiety|holidays?|vacation|hobb(?:y|ies)|pets?|cats?|dogs?|gifts?|loans?|debts?)\b", re.I)
BOXES = ("", "work", "personal")
# Where a fact goes, the first that fits. shortcut: plain English words; you can move a line yourself, and it stays there
_WHERE = (("How Toby should be", re.compile(r"\btoby\b|\bcall (?:me|you)\b|\b(?:short|long|brief|quick)(?:er)? answers?\b"
                                            r"|\b(?:speak|talk) (?:to (?:me|you)|slow|fast|soft)", re.I)),
          ("Likes and dislikes", re.compile(r"\b(?:i|you)(?: (?:really|also|still|do|don'?t|do not))* (?:like|love|enjoy|hate|dislike|prefer)\b"
                                            r"|\bfavou?rite\b|\ballergic\b|\b(?:can'?t|cannot) stand\b", re.I)),
          ("People", re.compile(r"\b(?:mom|mum|mother|dad|father|parents?|sisters?|brothers?|sons?|daughters?|kids?|child(?:ren)?|wife|husband"
                                r"|spouse|(?:girl|boy)?friends?|partner|uncle|aunt|cousins?|grand\w+|boss|manager|colleagues?|cowork\w*"
                                r"|neighbou?rs?|teachers?|landlord|flatmates?|roommates?)\b", re.I)),
          ("Habits", re.compile(r"\b(?:every|each|always|usually|often|mostly|never|daily|weekly)\b|\bon \w+days\b", re.I)),
          ("Work and projects", WORK))


def section_for(fact: str) -> str:
    return next((name for name, words in _WHERE if words.search(fact)), SECTIONS[0])


def box(fact: dict) -> str:
    """Which box a fact is in: your choice, else a guess. Both kinds of words: personal, the careful side."""
    if fact.get("box") in BOXES:
        return fact["box"]
    return "personal" if PERSONAL.search(fact["fact"]) else "work" if WORK.search(fact["fact"]) else ""


def boxes(text: str, chat: bool = False) -> set[str]:
    """The boxes that may be used for this request, or for these lines of a chat."""
    return {""} | (_about(text) or {"personal" if chat else "work"})


def _about(text: str) -> set[str]:
    return {name for name, words in (("work", WORK), ("personal", PERSONAL)) if words.search(text)}


def next_box(fact: str) -> None:
    """You clicked the box on the MEMORY page: any → work → personal → any."""
    def change(doc):
        if fact in doc.about:
            now = box({"fact": fact, **doc.about[fact]})
            doc.about[fact]["box"] = BOXES[(BOXES.index(now) + 1) % len(BOXES)]
            return True

    _edit(change)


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


def remember(fact: str, said: str = "", section: str = "") -> bool:
    """Save a fact, with the words of yours it came from. Returns False if it was already known (or empty).
    section: one of SECTIONS; without it, the one that fits the words best."""
    fact = " ".join(fact.split()).strip(" .")
    if not fact or private.quiet():
        return False

    def add(doc):
        if _find(doc, fact):
            return False
        _add_line(doc, fact, section if section in SECTIONS else "")
        _known(doc, fact, _details(fact, said))
        return True

    if not _edit(add):
        return False
    _index_add([fact], [{"kind": "fact", "added": dt.date.today().isoformat()}])
    return True


def learn(said: str) -> None:
    """Your own words, from a request or a chat, for the next quiet moment (learn.py). Never text by others."""
    from . import learn

    learn.heard(said)


def observe(kind: str, fact: str, section: str) -> bool:
    """What you often do (learn.habits): one line per kind, that follows what changes. True when the line is new.
    Once you delete or change it yourself, it's yours, and Toby leaves that kind alone."""
    if private.quiet():
        return False
    before = []

    def put(doc):
        old = next((f for f, d in doc.about.items() if d.get("seen") == kind), "")
        if f"seen:{kind}" in doc.gone or _find(doc, fact):
            return None
        before.append(old)
        if old:
            doc.lines = [f"- {fact}" if any(f == old for _, _, f in _parse(["## x", line])) else line for line in doc.lines]
            doc.about.pop(old)
        else:
            _add_line(doc, fact, section)
        _known(doc, fact, {"added": dt.date.today().isoformat(), "seen": kind})
        return True

    if not _edit(put):
        return False
    if before[-1] and semantic.available():
        _index_remove(lambda it: not (it.get("kind") == "fact" and it["text"] == before[-1]))
    _index_add([fact], [{"kind": "fact", "added": dt.date.today().isoformat()}])
    return not before[-1]


FOLLOW_UP = 3  # days after the day in a fact in which Toby may still ask how it went


def to_follow_up() -> dict | None:
    """A fact whose day has just passed, if Toby hasn't asked how it went yet."""
    today = dt.date.today()
    since = (today - dt.timedelta(days=FOLLOW_UP)).isoformat()
    return next((f for f in facts() if since <= f.get("on", "") < today.isoformat() and not f.get("asked")), None)


def followed_up(fact: str) -> None:
    """Toby asked how it went: once is enough."""
    def change(doc):
        if fact in doc.about:
            doc.about[fact]["asked"] = True
            return True

    _edit(change)


def forget(about: str, exact: bool = False) -> list[str]:
    """Remove every fact that mentions `about`, in whole words: "cat" isn't in "vacation" (exact: only that very fact).
    Returns what was removed."""
    about = " ".join(about.split()).strip(" .").lower()
    words = re.compile(rf"(?<!\w){re.escape(about)}(?!\w)")

    def drop(doc):
        gone = [f for f in doc.about if about and (about == f.lower().strip(" .") if exact else words.search(f.lower()))]
        _drop_lines(doc, gone)
        return gone

    gone = _edit(drop)
    if gone and semantic.available():
        _index_remove(lambda it: not (it.get("kind") == "fact" and it["text"] in gone))
    return gone


def delete(fact: str) -> list[dict]:
    """Remove exactly this fact. Returns what was removed, for put_back()."""
    gone = [f for f in facts() if f["fact"] == fact]
    forget(fact, exact=True)
    return gone


def change(number: int, new: str, said: str = "") -> tuple[str, str] | None:
    """Correct fact `number` (1 = oldest, as on the MEMORY page). Returns (old, new), or None if that can't be done.
    said: your words, when it's news and not a correction: then it counts from today."""
    new = " ".join(new.split()).strip(" .")

    def fix(doc):
        have = [f for f in doc.about if _find(doc, f)]
        if not new or not 1 <= number <= len(have) or _find(doc, new):
            return None
        old = have[number - 1]
        for n, _, fact in _parse(doc.lines):
            if fact == old:
                doc.lines[n] = f"- {new}"
        kept = {k: v for k, v in doc.about[old].items() if k not in ("on", "asked", "seen")}
        if day_in(new):
            kept["on"] = day_in(new)
        if said:
            kept.update(_details(new, said))
        about = {new if f == old else f: kept if f == old else d for f, d in doc.about.items()}
        _forgotten(doc, [old])
        doc.about = about
        _known(doc, new, kept)
        return old, new, kept.get("added", "")

    fixed = _edit(fix)
    if not fixed:
        return None
    old, new, added = fixed
    if semantic.available():
        _index_remove(lambda it: not (it.get("kind") == "fact" and it["text"] == old))
    _index_add([new], [{"kind": "fact", "added": added}])
    return old, new


# shortcut: only for where you live; the AI finds the other lines that aren't true any more (learn.py)
_LIVES = re.compile(r"\b(?:I|[Yy]ou)\b[\w' ]{0,12}?\b(?:live in|living in|moved to) (?:the )?[A-Z]")


def outdated(new: str) -> str:
    """The fact that isn't true any more because of this one: "I moved to Pune" and "You live in Goa". "" if there is none."""
    old = [f["fact"] for f in facts() if _LIVES.search(f["fact"])] if _LIVES.search(new) else []
    return old[0] if len(old) == 1 else ""


def replace(old: str, new: str, said: str):
    """The new fact takes the line of the old one. Returns a function that undoes it, or None if that can't be done."""
    have = facts()
    number = next((n for n, f in enumerate(have, 1) if f["fact"].lower().strip(" .") == old.lower().strip(" .")), 0)
    done = change(number, new, said)
    return (lambda: (forget(done[1], exact=True), put_back([have[number - 1]]))) if done else None


def put_back(gone: list[dict]) -> None:
    """Undo a delete: the facts come back with their date and your words, where they were by date."""
    def add(doc):
        back = [g for g in gone if not _find(doc, g["fact"])]
        for g in back:
            _add_line(doc, g["fact"], g.get("section", ""))
            _known(doc, g["fact"], {k: v for k, v in g.items() if k not in ("fact", "section")})
        doc.about = dict(sorted(doc.about.items(), key=lambda f: f[1].get("added", "")))
        return back

    back = _edit(add)
    _index_add([g["fact"] for g in back], [{"kind": "fact", "added": g.get("added", "")} for g in back])


def _index_add(texts: list[str], metas: list[dict]) -> None:
    """Also store it for search by meaning (optional: skipped if unavailable)."""
    if not semantic.available():
        return
    try:
        semantic.index("memory").add(texts, metas)
    except semantic.SemanticUnavailable:  # the model is busy: you don't wait for that
        _index_later([{"text": t, **m} for t, m in zip(texts, metas)])


def _index_later(items: list[dict]) -> None:
    if items:
        with _late_lock:
            _late.extend(items)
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
    if private.quiet():
        return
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


def related(query: str, k: int = 3, min_score: float | None = None, only: set[str] | None = None,
            kind: str = "") -> list[dict]:
    """Facts and past chats that mean something close to `query`, without the stale ones. only: the boxes that may be used.
    kind: just "fact" or "chat"."""
    if not semantic.available():
        return []
    now = {f["fact"]: box(f) for f in facts()}  # a conversation has no choice of yours, so its words decide

    def may(it: dict) -> bool:
        if kind and it.get("kind") != kind:
            return False
        if it.get("kind") == "chat" and stale(it["text"]):
            return False
        if it.get("kind") == "fact" and it["text"] not in now:
            return False
        return only is None or (now[it["text"]] if it.get("kind") == "fact" else box({"fact": it["text"]})) in only

    try:
        found = semantic.index("memory").search(query, k=k, min_score=RELATED_MIN if min_score is None else min_score,
                                                 where=may)
        return [it for _, it in found]
    except semantic.SemanticUnavailable:
        return []


COMMON = set("about after again also always because before being could does doing down each ever every from good have having here "
             "into just know like likes made make many more most much need only other over please really same should some such take "
             "than that their them then there these they thing things this those time today very want well were what when where "
             "which while will with would your yours called".split())


def telling(text: str) -> set[str]:
    """The words that say what a text is about, cut short so "projects" is "project"."""
    return {w[:6] for w in re.findall(r"\w{3,}", text.lower())} - {w[:6] for w in COMMON} - {"you", "and", "the", "are", "for", "was"}


ALWAYS = ("Basics", "How Toby should be")  # who you are and what you want of him: worth it with every request
_JOBS = {"open", "play", "show", "find", "send", "write", "tell", "close", "search"}  # what Toby does, not what it's about


def for_prompt(only: set[str] | None = None, query: str = "") -> str:
    """The newest facts that fit in PROMPT_CHARS, as lines for the system prompt. only: from these boxes.
    query: only the facts that go with this request, by their words, meaning or box, and those of ALWAYS."""
    have = [f for f in facts() if only is None or box(f) in only]
    if query:
        near, words = {it["text"] for it in related(query, k=12, only=only, kind="fact")}, telling(query) - _JOBS
        about = _about(query)  # "who should see the report?" is about work, so about your boss too
        fits = [f for f in have if f["fact"] in near or telling(f["fact"]) & words or box(f) in about]
        # without search by meaning Toby can't tell, so then the others come too, as far as there is room
        have = [f for f in have if f not in fits and (f["section"] in ALWAYS or not semantic.available())] + fits
    lines, size = [], 0
    for f in reversed(have):
        if size + len(f["fact"]) > PROMPT_CHARS:
            break
        over = f.get("on") and f["on"] < dt.date.today().isoformat()  # "my exam is on Friday", two weeks later
        lines.append(f"- {f['fact']}" + (f" (that was for {f['on']}, so it's over)" if over else ""))
        size += len(f["fact"]) + 3
    return "\n".join(reversed(lines))
