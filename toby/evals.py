"""`toby eval`: a test bench for the brain, run against the REAL AI.

Unit tests use a fake Groq, so they prove the plumbing, not that the AI picks the
right tool. This sends real requests to Groq and scores what comes back:
  - did it call the right tool with the right arguments?
  - for chat-only cases, did it answer without tools, with the right content?
  - tokens and seconds per request

The tools here are fakes that only record the call and return a canned result, so an
eval can never open apps, delete files or shut the PC down. It does use real tokens
(roughly 1-2K per case), counted against the daily budget like any request.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from . import config
from .brain import Brain, BrainError

# request, expected tool calls {tool: {arg: text the value must contain}}, text the reply must contain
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
    ("who made you and what can you do, in one sentence?", {}, ""),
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


def score(expected: dict, must_say: str, calls: list[tuple[str, dict]], reply: str) -> str:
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
    if must_say and must_say.lower() not in reply.lower():
        return f"reply doesn't mention {must_say!r}"
    return ""


def run_case(cfg: dict, request: str, expected: dict, must_say: str, client=None) -> Outcome:
    calls: list[tuple[str, dict]] = []

    def fake_tool(name, args):
        calls.append((name, args))
        return FAKE_RESULTS.get(name, "done")

    brain = Brain(cfg, fake_tool, _QuietEvents())
    if client is not None:
        brain.client = client
    before, start = config.usage_today()["tokens"], time.time()
    try:
        reply = brain.ask(request)
        problem = score(expected, must_say, calls, reply)
    except BrainError as exc:
        reply, problem = "", f"error: {exc}"
    return Outcome(request, not problem, calls, reply, problem, config.usage_today()["tokens"] - before,
                   time.time() - start, brain.last_model)


def run(cfg: dict) -> int:
    from rich.text import Text

    from . import ui

    if not config.api_key(cfg):
        ui.warn("toby eval talks to the real AI and needs a Groq key. Run  toby setup  first.")
        return 1
    ui.console.print(ui.Scene("thinking", f"testing my brain · {len(CASES)} real requests · {cfg['model']}"))
    ui.info("Tools are fakes here: nothing on your PC is touched. Uses ~1-2K tokens per request.\n")
    results = []
    for request, expected, must_say in CASES:
        ui.check(request[:40], lambda r=request, e=expected, m=must_say:
                 _show(results, run_case(cfg, r, e, m), cfg["model"]))
    passed = sum(o.passed for o in results)
    tokens = sum(o.tokens for o in results)
    avg = sum(o.seconds for o in results) / max(1, len(results))
    ui.console.print()
    for o in results:
        if not o.passed:
            ui.console.print(Text.assemble(("  ✗ ", "bold #ff6b6b"), (o.request, "white"), ("  →  " + o.problem, "grey70")))
    color = "#5fd787" if passed == len(results) else "#f5b45b" if passed >= len(results) * 0.8 else "#ff6b6b"
    ui.console.print(Text(f"\n  {passed}/{len(results)} passed · {tokens:,} tokens · {avg:.1f}s average", style=f"bold {color}"))
    return 0 if passed == len(results) else 1


def _show(results: list, o: Outcome, main_model: str) -> tuple[str, str]:
    results.append(o)
    tools = ", ".join(n for n, _ in o.calls) or "no tool"
    backup = f" · on backup {o.model.split('/')[-1]}" if o.model and o.model != main_model else ""
    return ("ok" if o.passed else "fail"), f"{tools} · {o.tokens:,} tok · {o.seconds:.1f}s{backup}"
