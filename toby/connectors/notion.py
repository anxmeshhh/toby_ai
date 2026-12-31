"""Notion through its official API, with a key you make there. It sees the pages that key may see, and nothing else.

Others can write in your pages, so what these tools return is text from others (trust.py). Writing asks you every time and
adds only: nothing here changes or deletes what a page has.
"""

from __future__ import annotations

import re

from .. import carry, tools, verify
from . import Connector, keys, oauth, spec

API = "https://api.notion.com/v1/"
HEADERS = {"Notion-Version": "2026-12-01"}
READ, WRITE = "read", "write"
PIECE = 2000  # letters Notion takes in one piece of text, and 100 pieces in one block


def _api(method: str, path: str, body: dict | None = None, key: str = "", reads: bool = False) -> dict:
    return keys.api(CONNECTOR, method, API + path, None, body, key, HEADERS, reads)


def _check(key: str) -> list[str]:
    _api("GET", "users/me", key=key)  # Notion doesn't say what a key may do: a step it may not do says so itself
    return [READ, WRITE]


def _id(page: str) -> str:
    """The id of a page, from its id or its web address."""
    m = re.search(r"([0-9a-f]{32})(?:[?#].*)?$", page.strip().replace("-", ""), re.I | re.A)
    if not m:
        raise tools.ToolError(f"'{page}' isn't a Notion page. notion_search gives the ids")
    return m[1].lower()


def _title(thing: dict) -> str:
    parts = thing.get("title") or next((p["title"] for p in thing.get("properties", {}).values() if p.get("type") == "title"), [])
    return "".join(t.get("plain_text", "") for t in parts).strip() or "(no title)"


def notion_search(query: str = "") -> str:
    body = {"page_size": 15, **({"query": query} if query.strip() else {"sort": {"timestamp": "last_edited_time", "direction": "descending"}})}
    found = _api("POST", "search", body, reads=True).get("results", [])
    return "\n".join(f"id={t['id']} | {'page' if t['object'] == 'page' else 'database'} | {_title(t)[:90]} | changed {t.get('last_edited_time', '')[:10]}"
                     for t in found) or "nothing found. Notion only searches titles, and only the pages this key may see"


def notion_read(page: str) -> str:
    page = _id(page)
    title, got = _title(_api("GET", f"pages/{page}")), _api("GET", f"pages/{page}/markdown")
    text = got.get("markdown", "").strip()
    if text:
        carry.offer("text", text, title, "Notion")
    return f"{title}\n\n{text or '(no text)'}" + ("\n(The page goes on: Notion gave only a part of it.)" if got.get("truncated") else "")


def _prepare(a: dict) -> dict:
    """Look the page up before he asks: you say yes to its name, not to a number."""
    page = _id(a["page"])
    return {**a, "page": page, "where": _title(_api("GET", f"pages/{page}"))}


def _block(text: str) -> list[dict]:
    """The text as one block, letter for letter: all of it goes in with one request, or none."""
    pieces = [text[n:n + PIECE] for n in range(0, len(text), PIECE)]
    if len(pieces) > 100:
        raise tools.ToolError("that text is too long for one go. Add it in parts")
    return [{"type": "paragraph", "paragraph": {"rich_text": [{"text": {"content": p}} for p in pieces]}}] if pieces else []


def _is_there(path: str) -> bool:
    try:
        return not _api("GET", path).get("in_trash")
    except oauth.ApiError as exc:
        if exc.status == 404:
            return False
        raise  # e.g. offline: can't tell


def notion_page(title: str, page: str, text: str = "", where: str = "") -> str:
    made = _api("POST", "pages", {"parent": {"type": "page_id", "page_id": page}, "children": _block(text),
                                  "properties": {"title": {"title": [{"text": {"content": title}}]}}})
    if made.get("id"):
        verify.later(lambda: _is_there(f"pages/{made['id']}"))
    return f"made the page \"{title}\" in \"{where}\": {made.get('url', '')}"


def notion_add(page: str, text: str, where: str = "") -> str:
    if not text.strip():
        raise tools.ToolError("there's no text to add")
    made = _api("PATCH", f"blocks/{page}/children", {"children": _block(text)}).get("results") or [{}]
    if made[0].get("id"):
        verify.later(lambda: _is_there(f"blocks/{made[0]['id']}"))
    return f"added to the end of \"{where}\""


def _words(text) -> str:
    words = " ".join(str(text or "").split())
    return f", saying \"{words[:120]}{'…' if len(words) > 120 else ''}\"" if words else ""


_TEXT = {"type": "string"}
_PAGE = {**_TEXT, "description": "Page id"}
CONNECTOR = Connector(
    "notion", "Notion", {READ: "find and read the pages you share with it", WRITE: "make pages and add text, after asking you"},
    {"notion_search": spec(notion_search, "Find the user's Notion pages by title. Gives ids.", {"query": {**_TEXT, "description": "Default: newest"}}, [],
                           "read", lambda a: f"looking for '{a['query']}' in Notion" if a.get("query") else "looking at your Notion pages", READ),
     "notion_read": spec(notion_read, "Read one Notion page.", {"page": _PAGE}, ["page"], "read", lambda a: "reading a Notion page", READ),
     "notion_page": {**spec(
         notion_page, "Make a new Notion page inside another one.",
         {"title": _TEXT, "page": {**_TEXT, "description": "Id of the page it goes in"}, "text": _TEXT}, ["title", "page"], "sensitive",
         lambda a: f"make the page \"{a.get('title', '')}\" in “{a.get('where') or 'a page'}” in Notion{_words(a.get('text'))}", WRITE), "prepare": _prepare},
     "notion_add": {**spec(
         notion_add, "Add text to the end of a Notion page.", {"page": _PAGE, "text": _TEXT}, ["page", "text"], "sensitive",
         lambda a: f"add to “{a.get('where') or 'a page'}” in Notion{_words(a.get('text'))}", WRITE), "prepare": _prepare}},
    page="https://app.notion.com/developers/connections", check=_check)
