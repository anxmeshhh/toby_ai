"""Services you connect with a key you make yourself on their page: GitHub, Notion, Slack.

You paste the key in the terminal (toby connect github). It goes to Windows Credential Manager, where a sign-in goes too
(vault.py), and from there only to that service, in a header. It's never shown, logged, written to a file or given to the AI.
"""

from __future__ import annotations

import json
from urllib.parse import urlencode

from .. import driving, tools
from . import Connector, oauth, vault


def save(c: Connector, key: str) -> list[str]:
    """Try the key and keep it if the service takes it. Returns what it may do."""
    key = key.strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise tools.ToolError(f"that isn't a key. Make one at {c.page}")
    allowed = c.check(key)
    vault.put(c.name, json.dumps({"refresh_token": key, "scopes": allowed}))  # the name vault.py knows a lasting sign-in by
    return allowed


def forget(c: Connector) -> str:
    vault.delete(c.name)
    return f" The key still works for whoever has it: delete it at {c.page}"


def api(c: Connector, method: str, url: str, params: dict | None = None, body: dict | None = None, key: str = "",
        headers: dict | None = None, reads: bool = False):
    """Call the service as you. key: one that isn't saved yet. reads: a POST that only looks something up."""
    saved = key or (vault.sign_in(c.name) or {}).get("refresh_token")  # looked up every time, so `toby disconnect` works at once
    if not saved:
        raise tools.ToolError(f"{c.label} isn't connected. The user can run: toby connect {c.name}")
    if params:
        url += "?" + urlencode(params)
    reads = reads or method == "GET"
    if not reads:
        driving.check(f"sent nothing to {c.label}", hold=False)
    try:
        return oauth.fetch(method, url, {"Authorization": f"Bearer {saved}", "Content-Type": "application/json", "User-Agent": "Toby", **(headers or {})},
                           json.dumps(body).encode() if body is not None else None, safe=reads)
    except oauth.ApiError as exc:
        if exc.status != 401:
            raise
        raise refused(c, key) from None


def refused(c: Connector, key: str = "") -> tools.ToolError:
    """The service doesn't take the key. A saved one was deleted there, or its time is over: then it shows as not connected."""
    if key:
        return tools.ToolError(f"{c.label} doesn't know this key. Copy it again, or make a new one at {c.page}")
    from . import refresh

    vault.delete(c.name)
    refresh()
    return tools.ToolError(f"{c.label} doesn't take the key any more: it was deleted, or its time is over. "
                           f"The user can run: toby connect {c.name}")
