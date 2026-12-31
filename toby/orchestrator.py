"""Is this message a new request, or is it about a task that's already going?

    "what are you working on?"            → status, read from the task table
    "cancel task 2" / "stop everything"   → cancel
    "wait, stop" / "stop the first one"   → cancel
    "pause everything except task 2"      → the same, for all but those
    "pause 3" / "resume the mail one"     → pause, resume
    "task 2: don't answer them"           → redirect: the note reaches the AI at its next step
    "also CC Sam", "actually skip the PDF" → the same, for the one task that's going
    "make it shorter", "change it to snow" → the same
    "and a table at the end", "not too long" → the same, right after you asked for it
    "are you done yet?"                   → how far the running task is
    "never mind"                          → cancel, when Toby didn't just ask you something
    "what did you do today?"              → a summary of the action log
    "do task 3 first"                     → priority
    "do task 4 before task 2"             → before, after, last: the order of what's waiting
    "not now", "back to work"             → out of a casual chat (chat.py)
    "just between us"                    → off the record, until "back on the record" (chat.py)
    "undo that step", "undo the last step of task 2" → undo that task's last change, and tell the AI
    "undo that"                           → undo Toby's last change (the bar does it: it may take a moment)
    anything else                         → a new task

Plain patterns, no AI call. A task is named by its number, or by words from its request
("the mail one"). If that doesn't point at exactly one task, Toby asks and changes nothing.
"""

from __future__ import annotations

import re
import textwrap
import time

from . import buddy, chat, coding, driving, polite, timers
from .core import normalize
from .tasks import Runner, Task

NUMBERS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
NUM = rf"(?:the )?task (?:number )?#?(?:\d+|{'|'.join(NUMBERS)})|#\d+"
NAMED = r"the one (?:about|with) [^:,]+|the (?:[^\s:,]+ ){1,4}?(?:one|task)"
REF = rf"(?:{NUM}|{NAMED})"

STATUS = re.compile(r"what(?: a|')?re you (?:working on|doing|up to)(?: right now| now| at the moment)?"
                    r"|what'?s running(?: right now| now)?|(?:task |tasks )?status"
                    r"|(?:show |list )(?:me )?(?:my |the |your )?(?:running |active )?tasks")
TODAY = re.compile(r"what (?:did|have) you (?:do|done|been doing|been up to)(?: for me)?(?: so far)? today")
UNDO = re.compile(r"(?:(?:oops|no|wait),? )?(?:undo(?: (?:that|it|this|the last (?:thing|one|change|action)"
                  r"|what you (?:just )?did))?|take that back|put (?:that|it) back)(?:,? please)?")
UNDO_STEP = re.compile(rf"(?:(?:oops|no|wait|actually),? )*undo (?:that|this|the|your)(?: last)? step(?: (?:of|in|for|from) (?P<a>{REF}))?")
ALL = r"everything|all|(?:all|both)(?: of)? (?:them|(?:the |my |your )?tasks)|both"
EXCEPT = re.compile(rf"(?:{ALL})(?:,? (?:except|but|other than|apart from)(?: for)? (?P<keep>.+))?")
VERB = re.compile(r"(?:(?:oh|no|wait|actually),? )*(cancel|stop|abort|pause|hold|resume|unpause|continue(?: with)?|carry on with)(?: (.+?))??"
                  r"(?:,? (?:please|now|right now|for now))?")
NTH = re.compile(r"(?:the )?(first|second|third) (?:one|task)")
FIRST = re.compile(rf"(?:do|run|start) (?P<a>{REF}|\d+) (?:first|next)|(?P<b>{REF}) (?:is (?:more )?(?:urgent|important)|first)"
                   rf"|prioriti[sz]e (?P<c>{REF}|\d+)")
MOVE = re.compile(rf"(?:do|run|start|put|move) (?P<a>{REF}|\d+) (?:(?P<how>before|ahead of|after|behind) (?P<b>{REF}|\d+)"
                  r"|last|(?:to|at) the end)")
# "task 2: note". Speech-to-text may drop the punctuation, so "task 2 don't…" works too.
NOTE = re.compile(rf"(?:for )?(?:(?P<a>{REF})\s*[:,;–—-]\s*|(?P<b>{NUM}) (?=(?:don't|do not|just|only|instead|skip)\b))(?P<note>.+)",
                  re.S)
DROP = re.compile(r"(?:(?:oh|no|wait|sorry|actually|and),? )*(?:skip|leave out|drop|don't|do not|never mind|no need|without|not )\b")
ADD = re.compile(r"(?:(?:oh|wait|and),? )*(?:also|plus|add|include|as well)\b|.*\b(?:too|as well|also)$", re.S)
# A change that doesn't name the task. "Also open Spotify" is a new request: it isn't about the task's own work.
ABOUT_IT = r"(?:b?cc|include|add|mention|attach|copy|put|write|say) .+|(?:.* )?(?:it|them|that|there)(?: .*)?"
ASIDE = re.compile(rf"(?:(?:oh|wait|and),? )*(?:(?:also|plus),? (?:{ABOUT_IT})|(?:{ABOUT_IT}) (?:too|as well|also)|b?cc .+)"
                   r"|(?:(?:oh|no|wait),? )*(?:actually|i meant|on second thought|no,? wait),? .+"
                   r"|(?:(?:oh|no|wait),? )*(?:skip|leave out|never mind) the .+"
                   r"|(?:(?:oh|no|wait),? )*(?:skip|leave out|(?:don't|do not) (?:include|add|attach|mention|send|b?cc)) .+"
                   r"|(?:(?:oh|no|wait),? )*(?:use|send|write|say|put) .+ instead|(?:make it|change it (?:in)?to) .+"
                   r"|keep it (?:(?:very|more|nice and) )?(?:short|brief|simple|formal|casual|friendly|polite|under|below)\b.*", re.S)
# "also message Mom that I'll be late": a job of its own, not an extra for the task that's going. "Also open it" isn't
OWN_JOB = re.compile(r"(?:(?:oh|no|wait|and|also|plus|actually),? )*(?:remind me|add an? (?:\S+ )?(?:reminder|timer|alarm)"
                     r"|send (?!them|him|her)(?:\S+ )?an? (?:message|text|e?-?mail)"
                     r"|(?:message|msg|text|whatsapp|e?-?mail|call|tell(?! me)|find(?: me)?|open|play)"
                     r"(?! (?:it|them|him|her|that|this|those|these|the (?:\S+ )?ones?)\b))\b"
                     r"(?!.*(?:\binstead|\bthere$|\bwhen (?:it|you|that)\b)).+", re.S)
# Half sentences: they only make sense about what you asked last, so only while that is still going
MORE = re.compile(r"(?:(?:oh|wait),? )*(?:and|plus|with) (?:an?|the|some|more|less|no|in|at|on|for|\d+) .+"
                  r"|(?:(?:oh|wait|and),? )*(?:one|another) (?:more|last) thing[:,]? .+|(?:but )?(?:not (?:too|so|that) |keep the |leave the ).+"
                  r"|(?:(?:oh|no|wait),? )*use (?:the|an?) .+|(?:the|its) .+ should (?:be|say|have) .+|(?:only )?\S+ \S+ (?:is|are) enough"
                  r"|(?:aur|and) .+ (?:bhi )?(?:daal|jod|add|likh)(?: kar)? (?:do|de|dena)", re.S)
CAN_YOU = re.compile(r"(?:hey |hi )?(?:toby,? )?(?:can|could|would|will) you\b.*\b(?:also|add|include|mention)\b", re.I | re.S)
PROGRESS = re.compile(r"(?:are you|is it|is that)(?: all)? (?:done|ready|finished)(?: yet| now| already)?|how far are you(?: with (?:it|that))?"
                      r"|how (?:long|much longer)(?: (?:will|does) (?:it|that|this) take| left| to go)?|what'?s left|ho gaya(?: kya)?")
NEVER_MIND = re.compile(r"(?:(?:oh|ok|okay|no|ah),? )*(?:never ?mind(?: (?:it|that))?|forget (?:about )?it)")
QUESTION = re.compile(r"(?:.*\b(?:actually|also|plus|and|wait),? )?(?:what|who|when|where|why|how|which|is|are|was|do|does|did"
                      r"|can|could|will|would|should)(?:'s|'re)? (?!not\b)")
# the music, a timer, or the PC itself: "make it louder", "make it full screen"
MEDIA = re.compile(r"\b(?:music|songs?|tracks?|playlist|video|sound|audio|volume|timers?|reminders?|alarms?)\b"
                   r"|\bmake it (?:(?:a|bit|little|much|way|more|less|even|too) )*(?:quiet|loud|soft|bright|dark|dim|big|small|full|stop|play|pause)")
KINDS = {"abort": "cancel", "stop": "cancel", "hold": "pause", "unpause": "resume", "continue": "resume",
         "continue with": "resume", "carry on with": "resume"}

_offered: list[Task] = []  # the tasks in the last "Which task do you mean?": "the second one" counts in those


def route(text: str, runner: Runner) -> tuple[str, str | None]:
    """(kind, reply). kind "new" means: submit it as a task, nothing was steered; "undo": call buddy.undo(), and
    "undo <id>": undo that change. Those have no reply yet (None)."""
    t = normalize(text).replace("’", "'")
    live = [x for x in runner.active() if not x.cancelled.is_set()]
    offered = [x for x in _offered if x in live] or live
    _offered.clear()
    private = chat.off_record()
    said = chat.record(t) or chat.answer(t) or chat.leave(t)
    if said:
        return "private" if private or chat.off_record() else "chat", said
    if private:  # nothing else is a command now
        return "new", None
    if STATUS.fullmatch(t):
        return "status", status(live)
    if live and PROGRESS.fullmatch(t) and not chat.talking():
        return "status", " ".join(filter(None, [status(live), *map(_progress, live)]))
    if live and NEVER_MIND.fullmatch(t) and not (chat.talking() or buddy.current() or buddy.question_open()):
        return _steer("cancel", "it", live, runner)
    if TODAY.fullmatch(t):
        return "today", buddy.today()
    if UNDO.fullmatch(t):
        return "undo", None
    m = UNDO_STEP.fullmatch(t)
    if m and (live or m["a"]):
        return _undo_step(m["a"] or "it", live)
    if m:
        return "undo", None

    m = FIRST.fullmatch(t)
    if m:
        return _steer("priority", m["a"] or m["b"] or m["c"], live, runner)
    m = MOVE.fullmatch(t)
    if m:
        if not m["how"]:
            return _steer("last", m["a"], live, runner)
        other = _find("ask", m["b"], live, live)
        how = "before" if m["how"] in ("before", "ahead of") else "after"
        return _steer(how, m["a"], live, runner, other[0]) if isinstance(other, list) else other
    m = NOTE.fullmatch(t)
    if m:
        verb = VERB.fullmatch(m["note"])
        if verb and verb[2] in (None, "it", "that"):  # "task 2: stop"
            return _steer(KINDS.get(verb[1], verb[1]), m["a"] or m["b"], live, runner)
        if UNDO.fullmatch(m["note"]) or UNDO_STEP.fullmatch(m["note"]):
            return _undo_step(m["a"] or m["b"], live)
        if STATUS.fullmatch(m["note"]):
            return "status", status(live)
        note = polite.front(text)[m.start("note"):].rstrip(" .!?")  # as you wrote it, to the end: it may hold a message
        return _steer("redirect", m["a"] or m["b"], live, runner, note)
    m = VERB.fullmatch(t)
    if m:
        if not m[2] and m[1] in ("stop", "abort") and len(live) > 1 and driving.now() and driving.stop():
            return "cancel", "Stopped."  # you see Toby type or click, so you mean that; "which one?" would come too late
        ref = m[2] or "it"
        nth = NTH.fullmatch(ref)
        at = ("first", "second", "third").index(nth[1]) if nth else 0
        if nth and at < len(offered) and not any(_matches(ref, x) for x in live):
            ref = f"task {offered[at].id}"
        return _steer(KINDS.get(m[1], m[1]), ref, live, runner)
    yours = [x for x in live if not x.work]  # a rule's steps are fixed: there's nothing in it to change
    just_asked = len(yours) == 1 and yours[0] is runner.tasks[-1]
    if yours and (ASIDE.fullmatch(t) or just_asked and MORE.fullmatch(t)) and not (
            OWN_JOB.fullmatch(t) or timers.understand(t) or text.rstrip().endswith("?") and not CAN_YOU.match(text)
                                             or QUESTION.match(t) or MEDIA.search(t) or chat.talking()
                                             or time.time() - coding.asked_at() < coding.DRAFT_SECONDS):  # it's about that prompt
        note = polite.front(text).rstrip(" .!?")
        if len(yours) == 1:
            return "redirect", _act("redirect", yours, runner, note)
        return "ask", (f"Which task is that for? {'; '.join(_label(x) for x in yours)}. "
                       f"Say it like \"task {yours[0].id}: {note}\".")
    return "new", None


def _steer(kind: str, ref: str, live: list[Task], runner: Runner, note: str | Task = "") -> tuple[str, str | None]:
    """note: what changes, or the task to go before or after."""
    # "resume it" can only mean a paused task, "pause it" only one that isn't
    fits = [t for t in live if kind not in ("pause", "resume") or _paused(t) == (kind == "resume")]
    every = EXCEPT.fullmatch(ref)
    if every:
        if not live:
            return kind, "Nothing running right now."
        for part in re.split(r",? and |, ", every["keep"]) if every["keep"] else ():
            keep = _find("ask", part, live, live)
            if not isinstance(keep, list):  # not sure what to spare: change nothing
                return keep
            fits = [t for t in fits if t is not keep[0]]
        if every["keep"] and not fits:
            return kind, "There's nothing else to " + kind + "."
        return kind, _act(kind, fits, runner, note)
    found = _find(kind, ref, live, fits)
    return (kind, _act(kind, found, runner, note)) if isinstance(found, list) else found


def _find(kind: str, ref: str, live: list[Task], fits: list[Task]) -> list[Task] | tuple[str, str | None]:
    """The one task `ref` means, in a list; or the answer when it isn't exactly one."""
    number = re.fullmatch(r"(?:(?:the )?task (?:number )?)?#?(\d+|[a-z]+)", ref)
    task_id = number and (int(number[1]) if number[1].isdecimal() else "task " in ref and NUMBERS.get(number[1]))
    if task_id:
        found = [t for t in live if t.id == task_id]
        if not found:
            return kind, f"Task {task_id} isn't running. {status(live)}" if live else f"Task {task_id} isn't running."
        return found

    if ref in ("it", "that", "this"):
        if not live:  # "stop" also silences the voice, so it never needs the AI
            return (kind, "Nothing running right now.") if kind == "cancel" else ("new", None)
        found = fits or live
    else:
        named = re.fullmatch(NAMED, ref) or ref.startswith("task ")
        # "stop the download" may name a task; "cancel my meeting" and "pause the music" are requests
        if not live or not (named or (ref.startswith("the ") and not MEDIA.search(ref))):
            return "new", None
        found = [t for t in fits if _matches(ref, t)] or [t for t in live if _matches(ref, t)]
        if not found and not named:
            return "new", None
    if len(found) != 1:
        _offered[:] = found or live
        return "ask", (f"Which task do you mean? {'; '.join(_label(t) for t in found or live)}. "
                       "Say its number, like \"cancel task 2\".")
    return found


def _act(kind: str, found: list[Task], runner: Runner, note: str | Task) -> str:
    if kind == "priority":
        t = found[0]
        woke = _paused(t)
        runner.first(t.id)
        if t.started:
            return f"{'Carrying on with' if woke else 'Already on it:'} {_label(t)}."
        return f"I'll do this one next: {_label(t)}."
    if kind in ("before", "after", "last"):
        t, other = found[0], note or None
        if runner.move(t.id, other and other.id, kind == "after"):
            return f"Okay, {_label(t)}, goes {f'{kind} {_label(other)}' if other else 'last'}."
        if t is other:
            return "That's the same task."
        started = t if t.started else other
        return f"{_label(started).capitalize()}, has already started, so I left the order as it was."
    if kind == "redirect":
        t = found[0]
        return f"Okay, changing {_label(t)}." if runner.redirect(t.id, note, _kind(note)) else f"Task {t.id} isn't running."
    # what's in line goes first, or each task you stop would let the next one start
    order = sorted(found, key=lambda t: bool(t.started)) if kind == "cancel" else found
    hit = {t.id for t in order if not (kind == "pause" and _paused(t)) and getattr(runner, kind)(t.id)}
    done = [t for t in found if t.id in hit]
    if not done:
        return {"pause": "That's already paused.", "resume": "That isn't paused."}.get(kind, "That isn't running.")
    word = {"cancel": "Cancelled", "pause": "Paused", "resume": "Carrying on with"}[kind]
    return f"{word} {'; '.join(_label(t) for t in done)}."


def _undo_step(ref: str, live: list[Task]) -> tuple[str, str | None]:
    found = _find("ask", ref, live, [t for t in live if buddy.last_change(t.did)])
    if not isinstance(found, list):
        return found
    action = buddy.last_change(found[0].did)
    return (f"undo {action}", None) if action else ("undo", f"There's nothing to undo in {_label(found[0])}.")


def undone(action_id: str, what: str, runner: Runner) -> None:
    """You undid something a running task did: the AI must know, or it builds on it or does it again."""
    for t in runner.active():
        if action_id in t.did:
            runner.redirect(t.id, f"I undid this: {what}. Don't do it again", "drop")


def _kind(note: str) -> str:
    """Does this change add something, drop something, or put one thing in place of another?"""
    t = normalize(note).replace("’", "'")
    if ADD.match(t):
        return "add"
    # "don't answer them, just summarise" and "skip the PDF, send a link instead" say what to do instead
    return "drop" if DROP.match(t) and not re.search(r"\binstead\b|,? (?:just|but|only) ", t) else "change"


def status(live: list[Task]) -> str:
    """The task table in one or two spoken sentences."""
    groups: dict[str, list[str]] = {"Working on": [], "Needs your OK": [], "Paused": [], "Queued": []}
    for t in live:
        name = ("Needs your OK" if t.status == "waiting" else "Paused" if _paused(t)
                else "Queued" if t.status == "queued" else "Working on")
        groups[name].append(_label(t) + (f" (waiting for task {t.behind})" if t.behind else ""))
    return " ".join(f"{name}{'' if name == 'Working on' else ':'} {'; '.join(items)}."
                    for name, items in groups.items() if items) or "Nothing running right now."


def _progress(t: Task) -> str:
    """How far it is: "3 steps done, now typing into Notepad, 2 to go."."""
    done, now = sum(bool(s[1]) for s in t.steps), next((s[0] for s in reversed(t.steps) if s[1] is None), "")
    left = sum(s.status == "next" for s in t.plan.steps) if t.plan else 0
    said = [f"{done} step{'s' * (done != 1)} done" if done else "", f"now {now}" if now else "", f"{left} to go" if left else ""]
    return f"Task {t.id}: {', '.join(filter(None, said))}." if any(said) else ""


def _paused(t: Task) -> bool:
    return not t.resume.is_set()  # a running task keeps its status until its next step


def _label(t: Task) -> str:
    return f"task {t.id}, {textwrap.shorten(t.text, 50, placeholder='…').rstrip('.!?')}"


def _words(text: str) -> list[str]:
    text = re.sub(r"\be-?mail", "mail", text.lower())
    return [w.rstrip("s") for w in re.findall(r"\w+", text)]


def _matches(ref: str, task: Task) -> bool:
    """Every word of "the mail summary one" is in the task's request ("doc" also finds "document")."""
    wanted = [w for w in _words(ref) if w not in ("the", "one", "task", "about", "with", "my", "a")]
    have = _words(task.text)
    return bool(wanted) and all(any(h == w or min(len(h), len(w)) >= 3 and (h.startswith(w) or w.startswith(h))
                                    for h in have) for w in wanted)
