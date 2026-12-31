"""What a task may cost: how long it works, and how much AI it uses.

Only Toby's own time counts. While it waits for your OK, or you paused it, the clock stands still.

    "find me a flight, give up after 10 minutes"       ─► the time limit
    "sort this out, use at most 5000 tokens"           ─► the AI limit
    "give up after 10 minutes" while one task runs     ─► the limit goes on that task

The limit is checked before every AI request and every step, so a step that is already running is
finished first. Toby stops by itself; the AI isn't asked whether it agrees.

Also here: which steps may be done twice, repeatable(), and which may reach something outside this PC, reaches_out().
"""

from __future__ import annotations

import contextlib
import re
import time
import urllib.parse

from . import timing

WORDS = {"a": 1, "an": 1, "half an": 0.5, "half a": 0.5, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "ten": 10, "fifteen": 15,
         "twenty": 20, "thirty": 30}
N = rf"(\d+(?:[.,]\d+)*|{'|'.join(sorted(WORDS, key=len, reverse=True))})"
MOST = r"(?:at most|no more than|a maximum of|max(?:imum)?|not more than)"
LEAD = r"[\s,;.]*(?:\b(?:and|but)\s+)?(?:\bplease\s+)?"
TIME = re.compile(rf"{LEAD}\b(?:give up(?: on (?:it|that))?(?: after| if it takes (?:more|longer) than)|stop trying after"
                  rf"|(?:spend|take|work on it for) {MOST}) {N} ?(sec(?:ond)?|min(?:ute)?|h(?:ou)?r)s?\b(?: on (?:it|that|this))?", re.I)
TOKENS = re.compile(rf"{LEAD}\b(?:(?:use|spend|with) {MOST}|give up after) {N} ?(k|thousand)? ?(?:ai )?tokens\b(?: on (?:it|that|this))?", re.I)


class GaveUp(Exception):
    """The task reached a limit you gave it. The message is Toby's answer."""


@contextlib.contextmanager
def your_turn(task):
    """Around everything that waits for you."""
    if task:
        task.waiting_since = time.time()
    try:
        with timing.part("waiting for you"):
            yield
    finally:
        if task:
            task.waited, task.waiting_since = task.waited + time.time() - task.waiting_since, 0.0


def count(task, tokens: int) -> None:
    if task:
        task.tokens += int(tokens or 0)


def worked(task) -> float:
    """Seconds Toby has spent on it."""
    if not task.started:
        return 0.0
    return max(0.0, (task.finished or task.waiting_since or time.time()) - task.started - task.waited)


def _number(text: str) -> float:
    return WORDS.get(text.lower()) or float(text.replace(",", ""))


def take(task, text: str) -> str:
    """Put the limits in this request on the task. Returns the request without them."""
    if not task:
        return text
    if m := TIME.search(text):
        task.max_seconds = _number(m[1]) * {"s": 1, "m": 60, "h": 3600}[m[2][0].lower()]
        text = text[:m.start()] + text[m.end():]
    if m := TOKENS.search(text):
        task.max_tokens = int(_number(m[1]) * (1000 if m[2] else 1))
        text = text[:m.start()] + text[m.end():]
    return re.sub(r"^(?:and|but|then)\b", "", text.strip(" ,;"), flags=re.I).strip(" ,;") if task.max_seconds or task.max_tokens else text


def move(task, other) -> None:
    other.max_seconds, other.max_tokens = task.max_seconds or other.max_seconds, task.max_tokens or other.max_tokens
    task.max_seconds = task.max_tokens = 0


def _long(seconds: float) -> str:
    n, unit = (seconds / 3600, "hour") if seconds >= 3600 else (seconds / 60, "minute") if seconds >= 60 else (seconds, "second")
    return f"{n:g} {unit}{'s' * (n != 1)}"


def words(task) -> str:
    """"10 minutes", "5,000 tokens" or both."""
    return " and ".join(w for w in (_long(task.max_seconds) if task.max_seconds else "",
                                    f"{task.max_tokens:,} tokens" if task.max_tokens else "") if w)


def check(task) -> None:
    """Raises GaveUp once the task has used up a limit."""
    # shortcut: the last AI answer may go over the token limit, estimate the next one's size if that matters
    if not task:
        return
    if task.max_seconds and worked(task) >= task.max_seconds:
        after = _long(task.max_seconds)
    elif task.max_tokens and task.tokens >= task.max_tokens:
        after = f"{task.tokens:,} tokens"
    else:
        return
    done = [s[0] for s in task.steps if s[1]]
    raise GaveUp(f"I gave up after {after}, as you asked. " + (f"Done so far: {'; '.join(done)}." if done else "Nothing is done yet."))


def near(task) -> bool:
    """Most of a limit is used up."""
    return bool(task.max_seconds and worked(task) > 0.8 * task.max_seconds or task.max_tokens and task.tokens > 0.8 * task.max_tokens)


# ---- what may be done twice ------------------------------------------------------------------------

# Doing these again ends the same and tells nobody anything. A new skill isn't here, so it's never repeated by itself.
# None: always. Else only these actions of it.
REPEATABLE: dict[str, set[str] | None] = {
    **dict.fromkeys(("open_app", "open_web", "open_path", "vscode_open", "find_files", "search_knowledge", "system_status", "ask_file",
                     "read_window", "web_answer", "play_song", "plan", "gmail_search", "gmail_read", "calendar_agenda", "calendar_free", "hold_part",
                     "github_find", "github_read", "notion_search", "notion_read", "slack_find", "slack_read",
                     "drive_find", "drive_read",
                     "outlook_search", "outlook_read", "outlook_agenda", "onedrive_find", "onedrive_read", "teams_find", "teams_read", "zoom_meetings")),
    "web_page": {"open", "scroll"}, "media_keys": {"set_volume", "whats_playing"}, "clipboard": {"read"}, "memory": {"list"}, "notes": {"read", "find"},
    "set_timer": {"list"}, "clips": {"find", "list_snippets"}, "window_setup": {"list"}, "automation": {"list"}, "living_doc": {"list"},
    "window_control": {"focus", "minimize", "maximize", "restore", "snap_left", "snap_right"}, "power": {"lock"}}
# These change something, but only on this PC. Whatever isn't here or above may reach the outside, or can't be taken back
ON_THIS_PC = {"desktop_doc", "convert_file", "tidy_folder", "notes", "memory", "set_timer", "clipboard", "clips", "pc_setting", "window_control",
              "window_setup", "close_app", "rewrite_selection", "media_keys", "focus", "automation", "living_doc", "watch", "compose",
              "claude_prompt", "open_claude"}


def repeatable(name: str, args: dict) -> bool:
    """Whether this step may be tried again without asking you."""
    from . import tools

    if name == "run_command":
        return tools.only_looks(args.get("command", ""))
    actions = REPEATABLE.get(name, set())
    return name in tools.TOOLS and tools.risk_of(name, args) == "read" and (actions is None or args.get("action") in actions)


RETRIES = 2  # extra tries when the network failed


def try_again(task, name: str, args: dict, tried: int) -> bool:
    """After a lost connection: whether to try this step again. Waits a moment first, or until you stop the task."""
    wait = 0.5 * 2 ** tried
    if tried >= RETRIES or not repeatable(name, args) or task and task.max_seconds and worked(task) + wait >= task.max_seconds:
        return False
    if not task:
        time.sleep(wait)
        return True
    task.retries += 1
    return not task.cancelled.wait(wait)


def other_way(name: str, args: dict, cfg: dict) -> str:
    """For the AI, after a step failed: another way to what you asked for. Never one you turned off; each step still asks by
    its own rules. "" when there is none."""
    from . import tools

    if name != "play_song" or tools.permission("open_web", cfg) == "off":
        return ""
    link = "https://open.spotify.com/search/" + urllib.parse.quote(str(args.get("song", "")), safe="")
    return (f". Another way: offer to open the song's page in Spotify's web player with open_web, url {link}. The user presses play there: "
            "a page that is open isn't playing, so never say it plays")


def reaches_out(name: str, args: dict) -> bool:
    """Whether this step may reach someone or something outside this PC, or can't be taken back. When in doubt: yes."""
    from . import tools

    if repeatable(name, args) or name in ON_THIS_PC:
        return False
    if name == "type_into":
        return tools.risk_of(name, args) == "sensitive"  # with Enter, or in a terminal
    return not (name == "reply_here" and args.get("send") is False)


# How the skills say that something may have gone out all the same
MAYBE = re.compile(r"may or may not|don't send it again", re.I)
