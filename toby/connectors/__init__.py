"""Toby's links to other services.

links.py builds web pages that are already filled in: no login needed, you press Send.
"""

from __future__ import annotations


def spec(fn, description: str, params: dict, required: list[str], risk: str, describe) -> dict:
    """One tool, in the same shape as tools.TOOLS entries.
    risk: "read" runs on its own, "write" follows your Permissions, "sensitive" always asks."""
    return {"fn": fn, "risk": risk, "confirm": False, "describe": describe,
            "schema": {"type": "function", "function": {
                "name": fn.__name__, "description": description,
                "parameters": {"type": "object", "properties": params, "required": required}}}}


def tools() -> dict[str, dict]:
    """The connector tools Toby has right now, by name."""
    from . import links

    return dict(links.TOOLS)


# tools.py calls tools() on its last line, so it has to be loaded before links.py is.
from .. import tools as _host  # noqa: E402, F401
