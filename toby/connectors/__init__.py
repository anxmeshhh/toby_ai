"""Toby's links to other services.

  links.py     web pages opened already filled in: no login needed, you press Send
  oauth.py     signing in through your browser, and every network call
  keys.py      services you connect with a key you make on their page
  vault.py     sign-ins, kept in Windows Credential Manager (never in files)
  files.py     the words of a file that is in the cloud
  company.py   signing in with your own app at a company, and calling its services
  google.py, microsoft.py   the addresses of each company
  gmail.py, calendar.py, github.py, notion.py, slack.py, drive.py,
  outlook.py, onedrive.py, teams.py, zoom.py   what Toby can do with each service

A service's tools only exist while it is connected, and only the ones you allowed on
its consent page. The AI sees tool results, never a token.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .company import Company


@dataclass(frozen=True)
class Connector:
    name: str  # what you type: toby connect <name>
    label: str
    scopes: dict[str, str]  # each permission Toby asks for → what it means in plain words
    tools: dict[str, dict] = field(default_factory=dict)
    page: str = ""  # where you make the key, for a service that works with one (keys.py)
    check: Callable[[str], list[str]] | None = None  # tries that key; returns the scopes it's good for
    company: Company | None = None  # where you sign in, for a service that works without such a key


def spec(fn, description: str, params: dict, required: list[str], risk: str, describe, scope: str = "") -> dict:
    """One tool, in the same shape as tools.TOOLS entries.
    risk: "read" runs on its own, "write" follows your Permissions, "sensitive" always asks.
    scope: the permission it needs."""
    return {"fn": fn, "risk": risk, "scope": scope, "confirm": False, "describe": describe,
            "schema": {"type": "function", "function": {
                "name": fn.__name__, "description": description,
                "parameters": {"type": "object", "properties": params, "required": required}}}}


def saying(text) -> str:
    """For describe: the first words of what gets written. All of it is under the question (details.rows)."""
    words = " ".join(str(text or "").split())
    return f", saying \"{words[:120]}{'…' if len(words) > 120 else ''}\"" if words else ""


def every() -> list[Connector]:
    from . import calendar, drive, github, gmail, notion, onedrive, outlook, slack, teams, zoom

    return [gmail.CONNECTOR, calendar.CONNECTOR, drive.CONNECTOR, github.CONNECTOR, notion.CONNECTOR, slack.CONNECTOR,
            outlook.CONNECTOR, onedrive.CONNECTOR, teams.CONNECTOR, zoom.CONNECTOR]


def get(name: str) -> Connector:
    found = {c.name: c for c in every()}
    if name.lower() not in found:
        raise _host.ToolError(f"I can't connect to '{name}'. I know: {', '.join(found)}")
    return found[name.lower()]


def granted(name: str) -> list[str]:
    """The permissions you gave Toby for this service; empty when it isn't connected."""
    from . import vault

    return (vault.sign_in(name) or {}).get("scopes", [])


def tools() -> dict[str, dict]:
    """The connector tools Toby has right now, by name."""
    from . import links

    out = dict(links.TOOLS)
    for c in every():
        allowed = granted(c.name) if c.tools else []
        out.update({n: s for n, s in c.tools.items() if s["scope"] in allowed})
    return out


def refresh() -> None:
    """Match Toby's tools to what is connected now. Changes the table in place, on whichever
    thread connected, so anything that loops over TOOLS must loop over a copy."""
    now = tools()
    for name in {n for c in every() for n in c.tools} - now.keys():
        _host.TOOLS.pop(name, None)
    _host.TOOLS.update(now)


def connect(name: str, key: str | None = None) -> str:
    """Sign in through the browser, or with the key you pasted. Blocks until you answer, so never call it on the UI thread."""
    from . import keys

    c = get(name)
    if c.check and key is None:
        raise _host.ToolError(f"{c.label} works with a key that you make there. In a terminal, run: toby connect {c.name}")
    allowed = keys.save(c, key) if c.check else c.company.sign_in(c)
    refresh()
    return f"{c.label} is connected. Toby can now: {', '.join(c.scopes[s] for s in allowed)}."


def disconnect(name: str) -> str:
    from . import keys

    c = get(name)
    if not granted(c.name):
        return f"{c.label} wasn't connected."
    note = keys.forget(c) if c.check else c.company.sign_out(
        c, others=[o.label for o in every() if o.name != c.name and o.company is c.company and granted(o.name)])
    refresh()
    return f"{c.label} is disconnected.{note}"


# tools.py calls tools() on its last line, so it has to be loaded before the modules above are.
from .. import tools as _host  # noqa: E402
