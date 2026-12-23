"""What exactly will happen if you say yes: who, which text, how much, and what gets pressed.

The question itself is one sentence, and long texts are cut in it. rows() gives everything,
straight from the arguments the step will run with, so what you read is what happens.
"""

from __future__ import annotations

import re

from . import tools

LABELS = {"to": "To", "cc": "Cc", "bcc": "Bcc", "chat": "To", "body": "Text", "message": "Text", "draft": "Already in the box"}
BUTTONS = {"gmail_send": "Send", "tell_claude": "Send", "run_command": "Run, in PowerShell",
           "power": {"shutdown": "Shut down", "restart": "Restart", "sign_out": "Sign out", "sleep": "Sleep"}}
SPOKEN_FOR = {"press_enter", "send"}  # the Button row says it
NUMBER = r"\d(?:[\d.,]*\d)?"
MONEY = re.compile(rf"(?<!\w)(?:₹|Rs\.?|INR|\$|USD|€|EUR|£|GBP)\s*{NUMBER}|{NUMBER}\s*(?:€|EUR\b|USD\b|rupees|dollars|euros?|pounds)")


def rows(name: str, args: dict) -> list[tuple[str, str]]:
    """[(label, value)], complete: nothing is cut here. For a step that can be undone, only what
    the question doesn't already say."""
    given = {k: v for k, v in args.items() if k not in SPOKEN_FOR}
    win = given.pop("win", None)
    if win:
        given["window"] = win.title
    if name == "reply_here":
        unsure = f"{given.pop('chat', '')} (you said so; I can't see which chat is open)"
        given = {"to": given.pop("to", "") or unsure, **given}  # who comes first
    if name.startswith("gmail_"):
        from .connectors import gmail

        given.update({k: ", ".join(gmail._addresses(str(given[k]))) or given[k] for k in ("to", "cc", "bcc") if given.get(k)})
    out = []
    for key, value in given.items():
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            value = "\n".join(value)
        if isinstance(value, bool) or not isinstance(value, (str, int, float)) or value == "":
            continue
        out.append((LABELS.get(key, key.replace("_", " ").capitalize()), str(value)))
    money = list(dict.fromkeys(m[0].strip() for label, value in out if label in ("Text", "Subject") for m in MONEY.finditer(value)))
    if money:
        out.append(("Amount", ", ".join(money)))
    button = BUTTONS.get(name, "")
    if isinstance(button, dict):
        button = button.get(args.get("action"), "")
    if name == "type_into" and args.get("press_enter"):
        button = "Enter, which sends it in most apps"
    if name == "reply_here" and args.get("send") is not False:
        button = "Send"
    if button:
        out.append(("Button", button))
    if tools.risk_of(name, args) != "sensitive":
        said = tools.TOOLS[name]["describe"](args).lower()
        out = [(label, value) for label, value in out if value.lower() not in said]
    return out
