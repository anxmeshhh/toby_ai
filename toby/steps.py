"""What each task has done so far, step by step, so a problem can't hide in a long list.

A step is a list on its task: [what, ok, why]. ok is None while it runs; why says what went wrong.
The bar adds the steps that run (overlay.action_start and action_end), and core adds the ones that never could.
"""

from __future__ import annotations

from . import private

SAID_NO = "you said no"


def never_ran(task, what: str, why: str) -> None:
    """A step that was refused, or couldn't start."""
    if task:
        task.steps.append([what, False, why])


def why(step: list) -> str:
    return step[2] if len(step) > 2 else ""


def refused(step: list) -> bool:
    """It wasn't tried, because you didn't want it: you said no, or you're in private mode."""
    return why(step) == SAID_NO or why(step).startswith(private.SORRY)


def problems(task) -> list[list]:
    """Steps that didn't work, unless the same step worked later or you didn't want it."""
    return [s for i, s in enumerate(task.steps) if s[1] is False and not refused(s)
            and not any(later[0] == s[0] and later[1] for later in task.steps[i + 1:])]


def shown(task, most: int) -> tuple[list[list], int]:
    """(the steps to show, in order; how many are left out). Problems go first, then the newest:
    a card with room for five steps never shows five that worked and leaves out the one that didn't."""
    bad = problems(task)
    by_need = sorted(range(len(task.steps)), key=lambda i: (any(task.steps[i] is b for b in bad), i), reverse=True)
    keep = sorted(by_need[:most])
    return [task.steps[i] for i in keep], len(task.steps) - len(keep)


def trouble(task) -> str:
    """"1 step didn't work", or ""."""
    n = len(problems(task))
    return f"{n} step{'s' * (n != 1)} didn't work" if n else ""
