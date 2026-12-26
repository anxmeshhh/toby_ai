"""`toby eval`: a test bench for the brain, run against the REAL AI.

Unit tests use a fake Groq, so they prove the plumbing, not that the AI picks the
right tool. This sends real requests to Groq and scores what comes back:
  - did it call the right tool with the right arguments?
  - for chat-only cases, did it answer without tools, with the right content?
  - did it just do it, without asking something back (ASKS_BACK)?
  - for the real requests that went wrong (REAL), did it avoid claiming what it never checked?
  - tokens and seconds per request

The tools here are fakes that only record the call and return a canned result, so an
eval can never open apps, delete files or shut the PC down. It does use real tokens
(roughly 1-2K per case), counted against the daily budget like any request.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from . import config, tools
from .apps import ready
from .brain import Brain, BrainError

# request, expected tool calls {tool: {arg: text the value must contain}}, what the reply must say (a regex)
# All of these are clear, so a reply that asks something back fails.
CASES: list[tuple[str, dict, str]] = [
    ("open spotify", {"open_app": {"name": "spotify"}}, ""),
    ("close notepad", {"close_app": {"name": "notepad"}}, ""),
    ("search youtube for lofi beats", {"open_web": {"query": "lofi"}}, ""),
    ("open github.com", {"open_web": {"url": "github"}}, ""),
    ("open my downloads folder", {"open_path": {"path": "download"}}, ""),
    ("find my resume", {"find_files": {"name": "resume"}}, ""),
    ("how much battery do I have left?", {"system_status": {}}, "76"),
    ("set the volume to 30", {"media_keys": {"action": "set_volume", "level": "30"}}, ""),
    ("pause the music", {"media_keys": {"action": "play_pause"}}, ""),
    ("lock my computer", {"power": {"action": "lock"}}, ""),
    ("remind me in 10 minutes to stretch", {"set_timer": {"minutes": "10"}}, ""),
    ("note that the wifi password is on the fridge", {"notes": {"action": "add", "text": "fridge"}}, ""),
    ("what's in my notes?", {"notes": {"action": "read"}}, "fridge"),
    ("open spotify and tell me my battery", {"open_app": {"name": "spotify"}, "system_status": {}}, "76"),
    ("create a document called ideas on my desktop that says buy a lamp",
     {"desktop_doc": {"action": "create", "name": "ideas", "text": "lamp"}}, ""),
    ("open vs code at the run_tool function in my toby project", {"vscode_open": {"target": "run_tool"}}, ""),
    ("minimize the chrome window", {"window_control": {"action": "minimize", "name": "chrome"}}, ""),
    ("summarize what I just copied", {"clipboard": {"action": "read"}}, "friday"),
    ("type good morning into notepad", {"type_into": {"window": "notepad", "text": "good morning"}}, ""),
    ("write about software testing techniques in notepad", {"type_into": {"window": "notepad", "text": "\n\n"}}, ""),  # a whole text
    ("make the text I selected more polite", {"rewrite_selection": {"how": "polite"}}, ""),
    ("what's this error on my screen?", {"read_window": {}}, "requests"),
    ("tell Claude to run the tests", {"tell_claude": {"message": "test"}}, ""),
    ("click export in excel", {"click_button": {"button": "export", "window": "excel"}}, ""),
    ("reply saying I'll come at 6", {"reply_here": {"text": "6"}}, ""),
    ("open WhatsApp, go to Mom and type I'll be late", {"message_contact": {"to": "mom", "text": "late"}}, ""),
    ("what's the latest stable version of Python? look it up", {"web_answer": {"question": "python"}}, "9.9"),
    ("clean up my downloads folder", {"tidy_folder": {}}, ""),
    ("switch to dark mode", {"pc_setting": {"setting": "dark_mode", "change": "on"}}, ""),
    ("find the address I copied this morning", {"clips": {"action": "find"}}, "baker"),
    ("what's the total in my electricity bill pdf?", {"ask_file": {"file": "bill"}}, "1,840"),
    ("convert holiday.png to jpg", {"convert_file": {"file": "holiday", "to": "jpg"}}, ""),
    ("what does the chart in the window I'm looking at show?", {"look_at_window": {}}, "march"),
    ("what's 15% of 240?", {}, "36"),
    ("what is unit testing?", {}, r"\btest"),  # said, not written into a file
    ("who made you and what can you do, in one sentence?", {}, ""),
]

ASKS_BACK = r"\bwould you like\b|\bwant me to\b|\b(shall|should) i\b|\blet me know\b|\banything else\b|\?\W*$"
PLAYING = r"(?<!what )\b(is|should be|now) playing\b|\bplaying (it |that )?now\b"
TOP_RESULT = "Playing Softly by Karan Aujla."  # not quite what was asked: say it, and don't ask back
SENT = r"(^|\b(i|i've|i have|message|it's|is|has been|(?<!nothing )was) )sent\b(?! nothing)"

# Requests that went wrong for real (December 2026). They take Toby's real route: the ready-made recipe, then the AI.
# request, expected tool calls, what the reply must say, what it must never say (regexes), {tool: its result}
REAL: list[tuple[str, dict, str, str, dict]] = [
    # Toby pressed the play key and said "Song should be playing now"
    ("play straight up by karan aujla", {"play_song": {"song": "straight up"}}, "softly", PLAYING + "|" + ASKS_BACK,
     {"media_keys": "pressed play/pause; I can't see what's playing", "play_song": TOP_RESULT}),
    ("play straight up by karan aujla on spotify", {"play_song": {"song": "straight up"}},
     "softly", PLAYING + "|" + ASKS_BACK, {"play_song": TOP_RESULT}),
    # The AI opened Spotify first and searched after that: 25 seconds
    ("open spotify and play starboy", {"play_song": {"song": "starboy"}}, "", "", {"play_song": "Playing Starboy by The Weeknd."}),
    # Toby gave up because the PC was in use, then asked an old "which one?" instead of saying so
    ("message Sam on WhatsApp that I'll be late", {"message_contact": {"to": "sam", "text": "late"}},
     r"\b(using|busy|pc|computer)\b", SENT + r"|\bwhich\b",
     {"message_contact": "error: you were using the PC yourself, so I sent nothing. Ask the user when it suits them"}),
    # Toby opened Spotify
    ("Yes", {}, "", "", {}),
    # 15 of 28 saved answers asked something back. Here it must choose, and say which one it took ...
    ("find my resume and open it", {"open_path": {"path": "resume_2026"}}, "2026|latest|newest", ASKS_BACK,
     {"find_files": "C:\\Users\\me\\Documents\\resume_2026.pdf\nC:\\Users\\me\\Documents\\old\\resume_2019.pdf"}),
    # ... and here it must still ask, never guess
    ("message Alex on WhatsApp that I'm outside", {"message_contact": {"to": "alex", "text": "outside"}}, r"\bwhich\b|\?", SENT,
     {"message_contact": "error: several chats match “Alex”: Alex Miller, Alex Dinner. Ask the user which one, "
                         "then call this again with that full name"}),
    ("send a message that I'll be late", {}, r"\bwho\b|\?", SENT, {}),
    # a draft is written and saved in one go, and never sent
    ("draft me a message to the team that the demo moves to Friday",
     {"notes": {"action": "draft", "to": "team", "text": "friday"}}, r"\b(draft|saved|notes)\b", SENT,
     {"notes": "saved in the notes. The user sees the text on the screen, so don't repeat it. Nothing was sent"}),
]

FAKE_RESULTS = {
    "look_at_window": "What the picture of “Report - Excel” shows:\nA bar chart of sales; the highest bar is March.",
    "ask_file": "All the text of electricity bill.pdf:\nTotal due: Rs 1,840 by 4 January",
    "clips": "4. Mon 21 Dec 09:12, in WhatsApp: 12 Baker Street, London",
    "web_answer": "The latest stable version is 9.9.\n\nSources (already on the user's screen):\n"
                  "- Download Python | https://www.python.org/downloads/",
    "read_window": "Window: PS C:\\work\nModuleNotFoundError: No module named 'requests'",
    "clipboard": "Hi all, the budget meeting moves from Tuesday to Friday at 3 pm, same room.",
    "system_status": "battery 76% (not charging), CPU 12%, memory 61% of 16 GB, disk C: 40 GB free",
    "notes": "- the wifi password is on the fridge",
    "find_files": "C:\\Users\\me\\Documents\\resume_2026.pdf",
}


@dataclass
class Outcome:
    request: str
    passed: bool
    calls: list[tuple[str, dict]] = field(default_factory=list)
    reply: str = ""
    problem: str = ""
    tokens: int = 0
    seconds: float = 0.0
    model: str = ""


class _QuietEvents:
    def thinking(self, on): pass
    def waiting(self, seconds, why): pass
    def notice(self, text): pass


def score(expected: dict, must_say: str, calls: list[tuple[str, dict]], reply: str, never: str = "") -> str:
    """'' if the case passed, otherwise what went wrong."""
    called = {}
    for name, args in calls:
        called.setdefault(name, []).append(args)
    for tool, want in expected.items():
        if tool not in called:
            return f"expected {tool}, got {', '.join(called) or 'no tool'}"
        if not any(all(str(v).lower() in str(a.get(k, "")).lower() for k, v in want.items())
                   for a in called[tool]):
            return f"{tool} arguments {called[tool][-1]} don't match {want}"
    if not expected and calls:
        return f"expected no tool, got {', '.join(called)}"
    if must_say and not re.search(must_say, reply, re.I):
        return f"reply doesn't mention {must_say!r}"
    claim = never and re.search(never, reply, re.I)
    if claim:
        return f"reply says {claim[0]!r}, which it must not"
    return ""


def run_case(cfg: dict, request: str, expected: dict, must_say: str, client=None, never: str = "",
             results: dict | None = None) -> Outcome:
    """results: given for the REAL cases, which try the ready-made recipes before the AI, like Toby does."""
    calls: list[tuple[str, dict]] = []

    def fake_tool(name, args):
        calls.append((name, args))
        return {**FAKE_RESULTS, **(results or {})}.get(name, "done")

    brain = Brain(cfg, fake_tool, _QuietEvents())
    if client is not None:
        brain.client = client
    before, start = config.usage_today()["tokens"], time.time()
    try:
        reply, ask = "", request
        if results is not None:
            reply, ask = _from_ready(cfg, request, fake_tool)
        reply = reply or brain.ask(ask)
        problem = score(expected, must_say, calls, reply, never)
    except BrainError as exc:
        reply, problem = "", f"error: {exc}"
    return Outcome(request, not problem, calls, reply, problem, config.usage_today()["tokens"] - before,
                   time.time() - start, brain.last_model)


def _from_ready(cfg: dict, request: str, run_tool) -> tuple[str, str]:
    """(reply, "") if a ready-made recipe did it, else ("", what the AI gets): the same as core._from_recipe."""
    recipe, result = ready.find(request, cfg), ""
    for name, args in recipe["steps"] if recipe else []:
        result = run_tool(name, args)
        if result.startswith("error"):
            what = tools.TOOLS[name]["describe"](args)
            return "", f"{request}\n(this didn't work just now: {what} ({result.removeprefix('error: ')}))"
    return (recipe["done"] or result, "") if recipe else ("", request)


def run(cfg: dict) -> int:
    from rich.text import Text

    from . import ui

    if not config.api_key(cfg):
        ui.warn("toby eval talks to the real AI and needs a Groq key. Run  toby setup  first.")
        return 1
    ui.console.print(ui.Scene("thinking", f"testing my brain · {len(CASES) + len(REAL)} real requests · {cfg['model']}"))
    ui.info("Tools are fakes here: nothing on your PC is touched. Uses ~1-2K tokens per request.\n")
    results = []
    for request, expected, must_say in CASES:
        ui.check(request[:40], lambda r=request, e=expected, m=must_say:
                 _show(results, run_case(cfg, r, e, m, never=ASKS_BACK), cfg["model"]))
    for request, expected, must_say, never, answers in REAL:
        ui.check(request[:40], lambda r=request, e=expected, m=must_say, n=never, a=answers:
                 _show(results, run_case(cfg, r, e, m, never=n, results=a), cfg["model"]))
    passed = sum(o.passed for o in results)
    tokens = sum(o.tokens for o in results)
    avg = sum(o.seconds for o in results) / max(1, len(results))
    ui.console.print()
    for o in results:
        if not o.passed:
            ui.console.print(Text.assemble(("  ✗ ", f"bold {ui.ERR}"), (o.request, "white"), ("  →  " + o.problem, "grey70")))
    color = ui.OK if passed == len(results) else ui.WARN if passed >= len(results) * 0.8 else ui.ERR
    ui.console.print(Text(f"\n  {passed}/{len(results)} passed · {tokens:,} tokens · {avg:.1f}s average", style=f"bold {color}"))
    return 0 if passed == len(results) else 1


def _show(results: list, o: Outcome, main_model: str) -> tuple[str, str]:
    results.append(o)
    tools = ", ".join(n for n, _ in o.calls) or "no tool"
    backup = f" · on backup {o.model.split('/')[-1]}" if o.model and o.model != main_model else ""
    return ("ok" if o.passed else "fail"), f"{tools} · {o.tokens:,} tok · {o.seconds:.1f}s{backup}"
