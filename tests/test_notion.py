"""Notion with a key: a pretend Notion, no network, no real key."""

import json

import pytest
from test_github import KEY, no, web  # noqa: F401  (web: a fixture)

from toby import carry, connectors, tools, trust, verify
from toby.connectors import notion

PAGE = "1f0a" * 8
DASHED = "1f0a1f0a-1f0a-1f0a-1f0a-1f0a1f0a1f0a"


def titled(title, **more):
    return {"object": "page", "id": DASHED, "last_edited_time": "2026-12-30T08:00:00Z",
            "properties": {"Name": {"type": "title", "title": [{"plain_text": title}]}}, **more}


@pytest.fixture
def pages(web, vault):  # noqa: F811
    vault["toby", "notion"] = json.dumps({"refresh_token": KEY, "scopes": list(notion.CONNECTOR.scopes)})
    connectors.refresh()
    web.answers = {f"GET /v1/pages/{PAGE}": titled("Reading list")}
    return web


def test_connect_with_a_key(web, vault):  # noqa: F811
    assert "notion_read" not in tools.TOOLS
    assert "find and read the pages you share with it" in connectors.connect("notion", KEY)
    assert web.calls == [("GET", "/v1/users/me", None, True)] and "notion_read" in tools.TOOLS


def test_search(pages, assistant, events):
    pages.answers["POST /v1/search"] = {"results": [titled("Reading list"), {"object": "data_source", "id": "d1", "title": [{"plain_text": "Films"}]},
                                                    {"object": "page", "id": "p"}]}
    assert assistant.run_tool("notion_search", {"query": "list"}).splitlines() == [
        f"id={DASHED} | page | Reading list | changed 2026-12-30", "id=d1 | database | Films | changed ", "id=p | page | (no title) | changed "]
    assert pages.calls == [("POST", "/v1/search", {"page_size": 15, "query": "list"}, True)] and "confirm" not in events.kinds()
    assistant.run_tool("notion_search", {})
    assert pages.calls[-1][2] == {"page_size": 15, "sort": {"timestamp": "last_edited_time", "direction": "descending"}}
    pages.answers.clear()
    assert "only searches titles" in assistant.run_tool("notion_search", {"query": "x"})


@pytest.mark.parametrize("name", [PAGE, DASHED, f"https://www.notion.so/Reading-list-{PAGE}?pvs=4", f"https://app.notion.com/p/Reading-list-{PAGE}#x"])
def test_read(pages, assistant, name):
    pages.answers[f"GET /v1/pages/{PAGE}/markdown"] = {"markdown": "# To read\n- Dune\n", "truncated": True}
    said = assistant._ai_step("notion_read", {"page": name})
    assert "Reading list\n\n# To read\n- Dune\n(The page goes on" in said
    assert carry.get(1).value == "# To read\n- Dune" and carry.get(1).label == "Reading list"
    assert trust.has_read([{"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "notion_read", "arguments": "{}"}}]}])


@pytest.mark.parametrize("page", ["reading list", "../users/me", f"{PAGE}/../../users"])
def test_only_a_page(pages, assistant, page):
    for name, more in (("notion_read", {}), ("notion_add", {"text": "x"}), ("notion_page", {"title": "x"})):
        assert "isn't a Notion page" in assistant.run_tool(name, {"page": page, **more})
    assert pages.calls == []


def test_a_new_page_asks_with_the_name_of_the_page_it_goes_in(pages, assistant, events):
    args = {"title": "January", "page": DASHED, "text": "One\nTwo"}
    events.allow = False
    assert "declined" in assistant.run_tool("notion_page", args) and [c[0] for c in pages.calls] == ["GET"]
    assert 'make the page "January" in “Reading list” in Notion, saying "One Two"' in events.log[-1][1]
    events.allow = True
    pages.answers.update({"POST /v1/pages": {"id": "new", "url": "https://www.notion.so/January"}, "GET /v1/pages/new": {"in_trash": False}})
    assert assistant.run_tool("notion_page", args) == 'made the page "January" in "Reading list": https://www.notion.so/January'
    assert pages.calls[-2] == ("POST", "/v1/pages", {
        "parent": {"type": "page_id", "page_id": PAGE}, "properties": {"title": {"title": [{"text": {"content": "January"}}]}},
        "children": [{"type": "paragraph", "paragraph": {"rich_text": [{"text": {"content": "One\nTwo"}}]}}]}, False)


def test_adding_goes_in_letter_for_letter_or_not_at_all(pages, assistant, events):
    text = "".join(f"line {n}\n" for n in range(900))
    pages.answers.update({f"PATCH /v1/blocks/{PAGE}/children": {"results": [{"id": "b1"}]}, "GET /v1/blocks/b1": {"in_trash": False}})
    assert assistant.run_tool("notion_add", {"page": PAGE, "text": text}) == 'added to the end of "Reading list"'
    assert "add to “Reading list” in Notion" in events.log[0][1]
    writes = [c for c in pages.calls if c[0] == "PATCH"]
    pieces = [p["text"]["content"] for p in writes[0][2]["children"][0]["paragraph"]["rich_text"]]
    assert len(writes) == 1 and "".join(pieces) == text and max(map(len, pieces)) == notion.PIECE
    assert "too long" in assistant.run_tool("notion_add", {"page": PAGE, "text": "x" * (notion.PIECE * 100 + 1)})
    assert "no text" in assistant.run_tool("notion_add", {"page": PAGE, "text": "  "}) and len([c for c in pages.calls if c[0] == "PATCH"]) == 1


def test_what_is_not_there_afterwards_is_said(pages, assistant):
    pages.answers.update({f"PATCH /v1/blocks/{PAGE}/children": {"results": [{"id": "b1"}]}, "GET /v1/blocks/b1": no(404)})
    assert assistant.run_tool("notion_add", {"page": PAGE, "text": "hi"}).startswith(f"error: {verify.MISSED}")


def test_a_page_the_key_may_not_see_asks_nothing(pages, assistant, events):
    pages.answers[f"GET /v1/pages/{PAGE}"] = no(404)
    assert assistant.run_tool("notion_add", {"page": PAGE, "text": "hi"}).startswith("error") and "confirm" not in events.kinds()


@pytest.mark.parametrize("name", ["notion_page", "notion_add"])
def test_writing_always_asks(pages, name, cfg):
    assert tools.risk_of(name, {}) == "sensitive"
    with pytest.raises(ValueError, match="sensitive"):
        tools.set_permission(name, "auto", cfg)
