"""GitHub with a key: a pretend GitHub, no network, no real key."""

import json

import pytest

from toby import carry, cli, config, connectors, core, private, tasks, tools, trust, verify
from toby.connectors import github, oauth

KEY = "ghp_pretend"
ISSUE = {"number": 12, "state": "open", "title": "Lamp is broken", "user": {"login": "alex"}, "body": "It stays dark.\nSince Monday.", "comments": 7,
         "updated_at": "2026-12-30T10:00:00Z", "repository_url": "https://api.github.com/repos/sam/lamp"}


@pytest.fixture
def web(monkeypatch):
    """Every service faked at the one place that uses the network: answers by "METHOD path", calls records requests."""
    class Web:
        answers: dict = {}
        calls: list = []

    w = Web()
    w.answers, w.calls = {}, []

    def fetch(method, url, headers, data=None, safe=True):
        assert headers["Authorization"] == f"Bearer {KEY}" and KEY not in url
        path = "/" + url.split("/", 3)[3]
        w.calls.append((method, path, json.loads(data) if data else None, safe))
        answer = w.answers.get(f"{method} {path.split('?')[0]}", {})
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(oauth, "fetch", fetch)
    return w


@pytest.fixture
def hub(web, vault):
    vault["toby", "github"] = json.dumps({"refresh_token": KEY, "scopes": list(github.CONNECTOR.scopes)})
    connectors.refresh()
    return web


def no(status, code=""):
    return oauth.ApiError(status, code, "api.github.com said no")


# ---- the key ------------------------------------------------------------------------------------

def test_connect_with_a_key(web, vault, monkeypatch, capsys):
    from rich.prompt import Prompt

    assert "github_find" not in tools.TOOLS  # off until you connect it
    shown = []
    monkeypatch.setattr(Prompt, "ask", lambda words, console=None, password=False: shown.append(password) or f" {KEY} ")
    assert cli.main(["connect", "github"]) == 0
    assert shown == [True] and KEY not in capsys.readouterr().out
    assert [c[1] for c in web.calls] == ["/user", "/notifications?per_page=1"]
    assert connectors.granted("github") == list(github.CONNECTOR.scopes) and "github_comment" in tools.TOOLS
    assert not any(KEY in p.read_text("utf-8", "replace") for p in config.HOME.rglob("*") if p.is_file())
    assert KEY not in json.dumps([s["schema"] for s in tools.TOOLS.values()])
    assert "delete it at https://github.com/settings/tokens" in connectors.disconnect("github")
    assert "github_find" not in tools.TOOLS and ("toby", "github") not in vault


def test_a_key_without_notifications(web, vault):
    web.answers["GET /notifications"] = no(403)
    connectors.connect("github", KEY)
    assert connectors.granted("github") == ["read", "write"]
    with pytest.raises(tools.ToolError, match="classic"):
        github.github_find("notifications")


@pytest.mark.parametrize("key, answer, why", [("", {}, "isn't a key"), ("two words", {}, "isn't a key"), (KEY, no(401), "doesn't know this key"),
                                              (KEY, ConnectionError("can't reach api.github.com"), "can't reach")])
def test_a_key_that_does_not_work_is_not_kept(web, vault, key, answer, why):
    web.answers["GET /user"] = answer
    with pytest.raises((tools.ToolError, ConnectionError), match=why):
        connectors.connect("github", key)
    assert ("toby", "github") not in vault


def test_the_button_on_the_page_says_where_to_paste_it(vault):
    with pytest.raises(tools.ToolError, match="toby connect github"):
        connectors.connect("github")


def test_a_key_that_was_deleted_there_ends_it_here(hub, assistant):
    hub.answers["GET /user/repos"] = no(401)
    assert "toby connect github" in assistant.run_tool("github_find", {"what": "repos"})
    assert "github_find" not in tools.TOOLS and not connectors.granted("github")


# ---- reading ------------------------------------------------------------------------------------

@pytest.mark.parametrize("args, path, line", [
    ({"what": "issues"}, "/search/issues?q=is%3Aissue+is%3Aopen+involves%3A%40me&sort=updated&per_page=15",
     "sam/lamp#12 | open | alex | Lamp is broken | changed 2026-12-30"),
    ({"what": "pulls", "query": "repo:sam/lamp dark"}, "/search/issues?q=is%3Apr+repo%3Asam%2Flamp+dark&sort=updated&per_page=15", "sam/lamp#12 | open"),
    ({"what": "code", "query": "dark repo:sam/lamp"}, "/search/code?q=dark+repo%3Asam%2Flamp&per_page=10", "sam/lamp | lamp.py | https://github.com/x"),
    ({"what": "repos"}, "/user/repos?sort=updated&per_page=20", "sam/lamp | private | All about lamps"),
    ({"what": "notifications"}, "/notifications?per_page=20", "review requested | sam/lamp | PullRequest | Brighter | sam/lamp#13")])
def test_find(hub, assistant, events, args, path, line):
    hub.answers = {
        "GET /search/issues": {"items": [ISSUE], "total_count": 1},
        "GET /search/code": {"items": [{"repository": {"full_name": "sam/lamp"}, "path": "lamp.py", "html_url": "https://github.com/x"}]},
        "GET /user/repos": [{"full_name": "sam/lamp", "private": True, "description": "All about lamps"}],
        "GET /notifications": [{"reason": "review_requested", "repository": {"full_name": "sam/lamp"}, "subject": {
            "type": "PullRequest", "title": "Brighter", "url": "https://api.github.com/repos/sam/lamp/pulls/13"}}]}
    assert assistant.run_tool("github_find", args).startswith(line)
    assert hub.calls == [("GET", path, None, True)] and "confirm" not in events.kinds()


def test_nothing_found(hub):
    assert github.github_find("issues") == "nothing found"


@pytest.mark.parametrize("name", ["sam/lamp#12", "https://github.com/sam/lamp/issues/12#issuecomment-1", "github.com/sam/lamp/pull/12/files"])
def test_read_one_with_its_newest_comments(hub, assistant, name):
    hub.answers = {"GET /repos/sam/lamp/issues/12": ISSUE,
                   "GET /repos/sam/lamp/issues/12/comments": [{"user": {"login": "mo"}, "created_at": "2026-12-29T00:00:00Z", "body": "Same here"}]}
    said = assistant._ai_step("github_read", {"issue": name})
    assert "sam/lamp#12, an issue by alex, open: Lamp is broken" in said and said.endswith("mo, 2026-12-29: Same here")
    assert hub.calls[1][1].endswith("comments?per_page=5&page=2")  # 7 comments: the last page
    assert carry.get(1).value == ISSUE["body"] and carry.get(1).source == "GitHub: sam/lamp#12"


@pytest.mark.parametrize("repo", ["lamp", "../user", "sam/..", "sam/lamp/../../user", "sam/lamp?x=1", "https://evil.example/sam/lamp"])
def test_a_name_never_points_somewhere_else(hub, repo):
    for call in (lambda: github.github_issue(repo, "x"), lambda: github.github_read(f"{repo}#1"), lambda: github.github_comment(f"{repo}#1", "x")):
        with pytest.raises(tools.ToolError, match="write (it|the repo) as"):
            call()
    assert hub.calls == []


# ---- writing ------------------------------------------------------------------------------------

WRITES = [("github_issue", {"repo": "sam/lamp", "title": "Too dark", "text": "Even by day"}, "POST /repos/sam/lamp/issues",
           {"title": "Too dark", "body": "Even by day"}, "/repos/sam/lamp/issues/14"),
          ("github_comment", {"issue": "sam/lamp#12", "text": "Fixed now"}, "POST /repos/sam/lamp/issues/12/comments",
           {"body": "Fixed now"}, "/repos/sam/lamp/issues/comments/99")]


@pytest.mark.parametrize("name, args, call, body, look", WRITES)
def test_writing_always_asks_and_looks_again(hub, assistant, events, name, args, call, body, look):
    assistant.cfg.update(write_actions="auto", permissions={name: "auto"})  # even in an edited settings file
    events.allow = False
    assert "declined" in assistant.run_tool(name, args) and hub.calls == []
    question = events.log[-1][1]
    assert "sam/lamp" in question and "on GitHub" in question and args["text"] in question and "can't undo" in question
    events.allow = True
    hub.answers = {call: {"number": 14, "id": 99, "html_url": "https://github.com/sam/lamp/issues/14"}, f"GET {look}": {"id": 99}}
    assert "https://github.com/sam/lamp/issues/14" in assistant.run_tool(name, args)
    assert (*hub.calls[0][:3], hub.calls[0][3]) == (*call.split(" "), body, False) and hub.calls[1][1] == look
    with pytest.raises(ValueError, match="sensitive"):
        tools.set_permission(name, "auto", assistant.cfg)


@pytest.mark.parametrize("name, args, call, body, look", WRITES)
@pytest.mark.parametrize("problem, says", [(no(404), "didn't allow it"), (no(403), "didn't allow it"),
                                           (tools.ToolError("it may or may not have gone through"), "may or may not")])
def test_a_post_is_never_repeated(hub, assistant, monkeypatch, name, args, call, body, look, problem, says):
    monkeypatch.setattr(core.time, "sleep", lambda s: None)
    hub.answers[call] = problem
    assert says in assistant.run_tool(name, args) and len(hub.calls) == 1


def test_what_an_issue_says_is_text_from_others(hub, assistant, events):
    """An issue that tells him to comment somewhere: he asks, and says that it wasn't you."""
    convo = [{"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "github_read", "arguments": "{}"}}]}]
    assert trust.has_read(convo) and trust.not_your_idea("github_comment", {"issue": "sam/lamp#12", "text": "ok"}, "read sam/lamp#12", convo)


def test_private_mode_and_what_the_log_keeps(hub, assistant, caplog):
    caplog.set_level("DEBUG")
    private.go()
    assert private.SORRY in assistant.run_tool("github_find", {"what": "issues"}) and hub.calls == []
    assert KEY not in caplog.text


def test_a_comment_that_is_gone_again_is_said(hub, assistant):
    hub.answers = {"POST /repos/sam/lamp/issues/12/comments": {"id": 99}, "GET /repos/sam/lamp/issues/comments/99": no(404)}
    assert assistant.run_tool("github_comment", {"issue": "sam/lamp#12", "text": "hi"}).startswith(f"error: {verify.MISSED}")
    assert tasks.current() is None
