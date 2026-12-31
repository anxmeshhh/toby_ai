"""Answers from the web, with links: "what's the latest Python version?"

Groq's own browser search does the searching and reading, with the key Toby already has. What comes
back is other people's text, so the AI gets it as data, like any tool result.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from . import carry, tools

MOST_LINKS = 4
ANSWER_CHARS = 1800
_LINK = re.compile(r"^- (.*) \| (https?://\S+)$", re.M)


def _pages(message) -> Iterator[tuple[str, str]]:
    """(title, address) of the pages Groq opened, then of those it only found."""
    ran = getattr(message, "executed_tools", None) or []
    ran = [t if isinstance(t, dict) else t.model_dump() for t in ran]
    for page in [p for t in ran for p in t.get("browser_results") or []] + \
                [p for t in ran for p in (t.get("search_results") or {}).get("results") or []]:
        yield page.get("title") or "", page.get("url") or ""


def answer_with_links(message) -> str:
    """The AI's message as a tool result: the answer, then its sources."""
    text = re.sub(r"\s*【[^】]*】", "", message.content or "").strip()  # its own footnote marks mean nothing to you
    found = {}
    for title, url in _pages(message):
        if re.fullmatch(r"https?://[^\s|]+", url):
            found.setdefault(url, " ".join(title.replace("|", " ").split())[:80] or url[:80])
    for url in re.findall(r"https?://[^\s|)\]>\"']+", text):
        url = url.rstrip(".,;")
        found.setdefault(url, url[:80])
    if not text:
        raise tools.ToolError("the web search came back empty")
    lines = [f"- {title} | {url}" for url, title in list(found.items())[:MOST_LINKS]]
    return text[:ANSWER_CHARS] + ("\n\nSources (already on the user's screen):\n" + "\n".join(lines) if lines else
                                  "\n\nNo links came back, so tell the user you can't show where this is from.")


def links(result: str) -> list[tuple[str, str]]:
    """(title, address) of each source in web_answer's result."""
    return _LINK.findall(result.rpartition("\n\nSources (")[2]) if "\n\nSources (" in result else []


@tools.tool("Look something up on the web and get an answer with sources: news, prices, opening hours, facts that change.",
            {"question": tools._str("The full question, without private details")}, ["question"],
            describe=lambda a: f"searching the web for '{a.get('question', '')}'", risk="read")
def web_answer(question: str) -> str:
    if not question.strip():
        raise tools.ToolError("what should I look up?")
    said = answer_with_links(tools.look_up(question))
    carry.offer("text", re.split(r"\n\n(?:Sources \(|No links came back)", said)[0], question, "the web")
    return said
