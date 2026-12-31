"""Plan preview: a job with several risky steps shows them first and asks once.

An OK covers what you saw and nothing else, because a mail or page Toby reads halfway could
try to change the plan. Each step's OK works once, and:
  - a sensitive step (send, run a command) must be exactly the one shown
  - other steps may only fill in what the list said was "decided later"
  - a step that picks its window or chat when it runs (`prepare`) always asks for itself: only then
    can you see where it goes
Anything else asks again, as if there were no plan.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import dataclass, field

from . import buddy, carry, details, tools

MOST = 10  # steps; a longer list can't really be read before saying yes
_ids = itertools.count(1)


@dataclass
class Step:
    tool: str
    args: dict
    what: str  # Toby's own words for it, never the AI's
    later: list[str]  # needed details the AI doesn't know yet
    status: str = "next"  # next, running, done, failed, skipped
    cut: bool = False  # the list had no room for all of it when it asked, so you didn't see it all
    ok: details.OK | None = None  # your yes to it


@dataclass
class Plan:
    steps: list[Step]
    each: bool = False  # you chose "ask each step": the list only shows progress
    id: int = field(default_factory=lambda: next(_ids))

    def toggle_skip(self, step: Step) -> None:
        if step.status in ("next", "skipped"):
            step.status = "next" if step.status == "skipped" else "skipped"

    def skip_all(self) -> None:
        for s in self.steps:
            if s.status == "next":
                s.status = "skipped"

    def find(self, name: str, args: dict, task=None) -> tuple[Step | None, bool]:
        """(the step this call belongs to, whether your OK covers it)."""
        mine = [s for s in self.steps if s.tool == name]
        waiting = [s for s in mine if s.status == "next"]
        for group in (waiting, [s for s in mine if s.status == "skipped"]):
            for s in group:
                if _fits(s, args):
                    exact = args == s.args and not s.cut or tools.risk_of(name, args) != "sensitive"
                    yes = exact and s.ok and s.ok.holds(task, s.tool, s.args)
                    return s, bool(yes) and not self.each and s.status == "next" and not tools.TOOLS[name].get("prepare")
        # not quite a listed step: the next one of its kind, without its OK, or one you skipped
        return next(iter(waiting or [s for s in mine if s.status == "skipped"]), None), False


def _fits(step: Step, args: dict) -> bool:
    return all(k in args and args[k] == v for k, v in step.args.items()) and \
        args.keys() - step.args.keys() <= set(step.later)


def build(raw: list, cfg: dict) -> Plan:
    """The AI's steps, checked like real calls. Raises ToolError with what to fix."""
    if not isinstance(raw, list) or not raw:
        raise tools.ToolError("steps must be a list like [{\"tool\": \"open_app\", \"args\": {\"name\": \"word\"}}]")
    if len(raw) > MOST:
        raise tools.ToolError(f"at most {MOST} steps; plan the first part of the job")
    steps = []
    for n, item in enumerate(raw, 1):
        name = item.get("tool") if isinstance(item, dict) else None
        spec = tools.TOOLS.get(name) if isinstance(name, str) and name != "plan" else None
        if not spec:
            raise tools.ToolError(f"step {n}: there is no tool called {name}")
        if tools.permission(name, cfg) == "off":
            raise tools.ToolError(f"step {n}: the user turned off {name} in Permissions; plan without it")
        args = item.get("args") or {}
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = None
        if not isinstance(args, dict):
            raise tools.ToolError(f"step {n}: args must be an object")
        args, problems = tools.check_args(name, tools.clean_args(name, args))
        carried = [k for k, v in args.items() if carry.marked(v)]  # you'll see what it is when he asks
        later = [p.removesuffix(" is required") for p in problems if p.endswith(" is required")] + carried
        if len(later) - len(carried) < len(problems):
            raise tools.ToolError(f"step {n}: {'; '.join(p for p in problems if not p.endswith(' is required'))}")
        args = {k: v for k, v in args.items() if k not in later}
        try:
            what = " ".join(spec["describe"](args).split())
        except Exception:  # a description that needs a detail we don't have yet
            what = name.replace("_", " ")
        if later:
            what += f" ({', '.join(later)} decided later" + (
                "; I'll ask again then)" if tools.risk_of(name, args) == "sensitive" else ")")
        if spec.get("prepare") and tools.needs_ok(name, args, cfg):
            what += " (I'll ask again then)"
        steps.append(Step(name, args, what, later))
    return Plan(steps)


def asking(plan: Plan, cfg: dict) -> int:
    """How many questions one OK for the plan would save."""
    return sum(tools.needs_ok(s.tool, s.args, cfg) and not tools.TOOLS[s.tool].get("prepare") for s in plan.steps)


FINAL = " (can't be undone)"


def final(name: str, args: dict) -> bool:
    """A step with no way back, so the question should say so."""
    risk = tools.risk_of(name, args)
    if risk == "read" or name in buddy.CAN_UNDO and (name, args.get("action")) not in buddy.NO_WAY_BACK:
        return False
    return risk == "sensitive" or name not in buddy.SOMETIMES


def question(plan: Plan, warning: str = "") -> str:
    listed = "; ".join(f"{n}) {s.what}{FINAL if final(s.tool, s.args) else ''}"
                       for n, s in enumerate(plan.steps, 1))
    return f"Toby wants to: do these {len(plan.steps)} steps: {listed}.{warning} Allow?"


@tools.tool("Call this first when a job needs 2 or more steps that change or send something: the user sees all the steps "
            "and approves once. Then do them with exactly these args.",
            {"steps": {"type": "array", "items": {"type": "object", "properties": {
                "tool": {"type": "string"}, "args": {"type": "object"}}},
                "description": "Every step in order; leave out args you don't know yet"}}, ["steps"],
            describe=lambda a: "planning the steps", risk="read")
def plan(steps: list) -> str:
    raise tools.ToolError("plans only work inside a task")  # core.Assistant shows the plan and asks
