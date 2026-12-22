"""Working with Claude Code: talk to a session that's running, or start a new one.

    "tell Claude to run the tests"                    → typed into the terminal running it
    "start Claude in toby ai and ask for a review"    → a new terminal window

Both always ask first: Claude Code can change files and run commands.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import tools, uia, winapi
from .tools import ToolError

# Claude Code puts its name or the topic in the terminal's title, after ✳ or a spinner.
CLAUDE_TITLE = re.compile(r"\s*[✳\u2800-\u28ff]|.*\bclaude\b", re.I)
SHELL_PROMPT = re.compile(r"(PS )?[a-z]:\\[^>\n]*>|.*\$", re.I)  # Claude has exited: a message would run as a command
MENU = re.compile(r"❯\s*\d+\.|esc to cancel", re.I)  # Claude is asking something: Enter would answer it


def claude_windows() -> list[winapi.Window]:
    return [w for w in winapi.windows() if CLAUDE_TITLE.match(w.title) and (
        w.exe.lower() in tools.TERMINALS or winapi.window_class(w.hwnd) in tools.CONSOLE_CLASSES)]


def _squash(text: str) -> str:
    return re.sub(r"\W+", "", text)  # a terminal wraps lines and draws boxes


def _message(text: str) -> str:
    """One line: a new line sends the message in some terminals."""
    text = " ".join(tools._typable(text).split())
    if not _squash(text):
        raise ToolError("there is no message to send")
    if len(text) > tools.SHOWN_IN_FULL:
        raise ToolError(f"keep the message under {tools.SHOWN_IN_FULL} characters, so the approval can show all of it")
    if text.startswith("!"):
        raise ToolError("a message starting with ! would run as a command, so I won't send it")
    return text


def as_argument(text: str) -> str:
    """Safe to pass to `claude` through PowerShell, which doesn't escape a double quote or an
    ending backslash: text after one would be read as extra options."""
    return text.replace('"', "'").lstrip("- ").rstrip("\\ ")


def start_session(folder: Path, message: str) -> None:
    """Open a terminal window with Claude Code working on `message`."""
    subprocess.Popen(["powershell", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", "claude $env:TOBY_MESSAGE"],
                     cwd=folder, env={**os.environ, "TOBY_MESSAGE": message},
                     creationflags=subprocess.CREATE_NEW_CONSOLE)


def need_claude() -> None:
    if not shutil.which("claude"):
        raise ToolError("Claude Code doesn't seem to be installed")


def _prepare(a: dict) -> dict:
    text = _message(a["message"])
    if a.get("new_session"):
        need_claude()
        folder = tools._find_project(a["folder"]) if a.get("folder") else None
        if not folder:
            raise ToolError(f"couldn't find a folder called '{a['folder']}'" if a.get("folder") else
                            "which project folder should the new session work in?")
        if not _squash(text := as_argument(text)):
            raise ToolError("there is no message to send")
        return {**a, "message": text, "folder": str(folder), "win": None}
    found = [w for w in claude_windows() if a.get("session", "").lower() in w.title.lower()]
    if not found:
        raise ToolError("I can't find a terminal window running Claude Code. I can start a new session in a project folder")
    if len(found) > 1:
        raise ToolError("Claude Code is running in several windows; ask which one: "
                        + "; ".join(f"“{w.title}”" for w in found))
    return {**a, "message": text, "win": found[0]}


def _line(a: dict) -> str:
    if a.get("new_session"):
        return f"starting Claude Code in {a.get('folder', '')} and telling it “{a.get('message', '')}”"
    return f"telling Claude Code in “{a['win'].title if a.get('win') else 'its terminal'}”: “{a.get('message', '')}”"


@tools.tool("Send a message to the user's running Claude Code session ('tell Claude to run the tests'), or start a new "
            "session in a project folder.",
            {"message": tools._str("Exact message"), "session": tools._str("Part of its window title, if several run"),
             "new_session": {"type": "boolean"}, "folder": tools._str("Project, for a new session")}, ["message"],
            describe=_line, risk="sensitive", prepare=_prepare)
def tell_claude(message: str, session: str = "", new_session: bool = False, folder: str = "",
                win: winapi.Window | None = None) -> str:
    if new_session:
        start_session(Path(folder), message)
        return f"Started Claude Code in {Path(folder).name}."
    with tools._hands:
        def same_session(problem: str) -> None:
            if tools._letters(winapi.title(win.hwnd)) != tools._letters(win.title):  # another tab is showing
                raise ToolError(f"that window shows something else now, so I {problem}")

        same_session("typed nothing")
        screen = uia.read(win.hwnd)
        last = screen.strip().splitlines()[-1:]
        if not last:
            raise ToolError("I can't see what that terminal shows, so I typed nothing")
        if SHELL_PROMPT.fullmatch(last[0].strip()):
            raise ToolError("Claude Code isn't running there any more, so I typed nothing")
        if MENU.search("\n".join(screen.splitlines()[-40:])):
            raise ToolError("Claude Code is waiting for your answer to a question there. Answer that first")
        tools.type_text(win, message)
        wanted = _squash(message)
        for _ in range(20):
            if _squash(uia.read(win.hwnd)).count(wanted) > _squash(screen).count(wanted):
                break
            time.sleep(0.1)
        else:
            raise ToolError("I typed it, but can't see it in Claude's message box, so I didn't press Enter")
        same_session("typed it but didn't send it")
        tools._still_in_front(win, "typed it but didn't send it")
        winapi.press("enter")
    return "Sent to Claude Code."
