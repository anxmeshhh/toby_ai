"""GitHub through its official REST API, with a key (personal access token) you make there.

Issues and comments are written by anyone: what these tools return is text from others (trust.py). Whatever posts asks
you every time, for on a public repo the whole world can read it.
"""

from __future__ import annotations

import re

from .. import carry, tools, verify
from . import Connector, keys, oauth, spec

API = "https://api.github.com"
HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"}
READ, NEWS, WRITE = "read", "notifications", "write"
KINDS = ("issues", "pulls", "notifications", "repos", "code")
LAST = 5  # comments that he reads
_REPO = r"(?!\.+/)[\w.-]+/(?!\.+(?:$|[/#]))[\w.-]+"


def _api(method: str, path: str, params: dict | None = None, body: dict | None = None, key: str = ""):
    return keys.api(CONNECTOR, method, API + path, params, body, key, HEADERS)


def _check(key: str) -> list[str]:
    """What this key may do. GitHub only says so for one of the two kinds of keys, so he tries."""
    _api("GET", "/user", key=key)
    try:
        _api("GET", "/notifications", {"per_page": 1}, key=key)
    except oauth.ApiError as exc:
        if exc.status not in (403, 404):
            raise
        return [READ, WRITE]
    return [READ, NEWS, WRITE]


def _repo(text: str) -> str:
    text = re.sub(r"^(?:https?://)?(?:www\.)?github\.com/", "", text.strip(), flags=re.I).removesuffix(".git").rstrip("/")
    if not re.fullmatch(_REPO, text, re.A):
        raise tools.ToolError(f"write the repo as owner/name, not '{text}'. github_find with repos lists the user's own")
    return text


def _issue(text: str) -> tuple[str, int]:
    """("owner/name", 12) from "owner/name#12" or its web address."""
    m = re.fullmatch(rf"(?:(?:https?://)?(?:www\.)?github\.com/)?({_REPO})(?:#|/issues/|/pull/)(\d+)(?:[/?#].*)?", text.strip(), re.I | re.A)
    if not m:
        raise tools.ToolError(f"write it as owner/name#12, not '{text}'")
    return m[1], int(m[2])


def _line(i: dict) -> str:
    repo = i.get("repository_url", "").removeprefix(f"{API}/repos/")
    return f"{repo}#{i['number']} | {i['state']} | {_who(i)} | {i['title'][:90]} | changed {i.get('updated_at', '')[:10]}"


def _who(thing: dict) -> str:
    return (thing.get("user") or {}).get("login", "someone")


def github_find(what: str = "issues", query: str = "") -> str:
    if what == "notifications":
        if NEWS not in _granted():
            raise tools.ToolError("this GitHub key may not see notifications: GitHub only allows that with a key of the kind "
                                  "\"Tokens (classic)\". The user can make one and run: toby connect github")
        out = [f"{n['reason'].replace('_', ' ')} | {n['repository']['full_name']} | {n['subject']['type']} | {n['subject']['title'][:90]}"
               + _number(n) for n in _api("GET", "/notifications", {"per_page": 20})]
    elif what == "repos":
        out = [f"{r['full_name']} | {'private' if r['private'] else 'public'} | {(r.get('description') or '')[:80]}"
               for r in _api("GET", "/user/repos", {"sort": "updated", "per_page": 20})]
    elif what == "code":
        if not query.strip():
            raise tools.ToolError("need words to search the code for, in query")
        out = [f"{f['repository']['full_name']} | {f['path']} | {f['html_url']}"
               for f in _api("GET", "/search/code", {"q": query, "per_page": 10}).get("items", [])]
    else:
        yours = "is:open author:@me" if what == "pulls" else "is:open involves:@me"
        found = _api("GET", "/search/issues", {"q": f"is:{'pr' if what == 'pulls' else 'issue'} {query.strip() or yours}", "sort": "updated", "per_page": 15})
        out = [_line(i) for i in found.get("items", [])]
        if found.get("total_count", 0) > len(out):
            out.append(f"({found['total_count']} in all)")
    return "\n".join(out) or "nothing found"


def _number(n: dict) -> str:
    """" | owner/name#12" for a notification about an issue or a pull request."""
    m = re.search(r"/(?:issues|pulls)/(\d+)$", n["subject"].get("url") or "")
    return f" | {n['repository']['full_name']}#{m[1]}" if m else ""


def _granted() -> list[str]:
    from . import granted

    return granted("github")


def github_read(issue: str) -> str:
    repo, number = _issue(issue)
    path = f"/repos/{repo}/issues/{number}"
    i = _api("GET", path)
    pull, count, body = i.get("pull_request"), i.get("comments", 0), (i.get("body") or "").strip()
    state = "merged" if pull and pull.get("merged_at") else i["state"]
    # they come oldest first, so the newest are on the last page
    newest = _api("GET", f"{path}/comments", {"per_page": LAST, "page": (count + LAST - 1) // LAST}) if count else []
    if body:
        carry.offer("text", body, i["title"], f"GitHub: {repo}#{number}")
    out = [f"{repo}#{number}, {'a pull request' if pull else 'an issue'} by {_who(i)}, {state}: {i['title']}", body or "(no text)"]
    if count > len(newest):
        out.append(f"({count} comments. The last ones:)")
    return "\n\n".join([*out, *(f"{_who(c)}, {c['created_at'][:10]}: {c.get('body') or ''}" for c in newest)])


def _is_there(path: str) -> bool:
    try:
        return bool(_api("GET", path).get("id"))
    except oauth.ApiError as exc:
        if exc.status in (404, 410):
            return False
        raise  # e.g. offline: can't tell


def _post(path: str, body: dict, repo: str) -> dict:
    try:
        return _api("POST", path, body=body)
    except oauth.ApiError as exc:
        if exc.status in (403, 404):  # GitHub also says "not found" for what a key may not do
            raise tools.ToolError(f"GitHub didn't allow it: there is no such place in {repo}, or the key may not write there") from None
        raise


def github_issue(repo: str, title: str, text: str = "") -> str:
    repo = _repo(repo)
    made = _post(f"/repos/{repo}/issues", {"title": title, "body": text}, repo)
    if made.get("number"):
        verify.later(lambda: _is_there(f"/repos/{repo}/issues/{made['number']}"))
    return f"made {repo}#{made.get('number', '?')}: {made.get('html_url', '')}"


def github_comment(issue: str, text: str) -> str:
    repo, number = _issue(issue)
    if not text.strip():
        raise tools.ToolError("a comment needs a text")
    made = _post(f"/repos/{repo}/issues/{number}/comments", {"body": text}, repo)
    if made.get("id"):
        verify.later(lambda: _is_there(f"/repos/{repo}/issues/comments/{made['id']}"))
    return f"commented on {repo}#{number}: {made.get('html_url', '')}"


def _words(text) -> str:
    words = " ".join(str(text or "").split())
    return f", saying \"{words[:120]}{'…' if len(words) > 120 else ''}\"" if words else ""


_TEXT = {"type": "string"}
_ISSUE = {**_TEXT, "description": "owner/name#12"}
CONNECTOR = Connector(
    "github", "GitHub", {READ: "read your issues, pull requests and code", NEWS: "see your notifications",
                         WRITE: "make issues and write comments, after asking you"},
    {"github_find": spec(
        github_find, "List or search the user's GitHub: issues, pull requests, notifications, repos, code. Without a query: their own open ones.",
        {"what": {**_TEXT, "enum": list(KINDS)},
         "query": {**_TEXT, "description": "GitHub search, e.g. 'repo:owner/name is:open crash' or 'is:open review-requested:@me'"}}, ["what"], "read",
        lambda a: f"looking for {a.get('what', 'issues')} on GitHub", READ),
     "github_read": spec(github_read, "Read one GitHub issue or pull request and its newest comments.", {"issue": _ISSUE}, ["issue"], "read",
                         lambda a: f"reading {a.get('issue', 'an issue')} on GitHub", READ),
     "github_issue": spec(github_issue, "Make a new GitHub issue.", {"repo": {**_TEXT, "description": "owner/name"}, "title": _TEXT, "text": _TEXT},
                          ["repo", "title"], "sensitive",
                          lambda a: f"make the issue \"{a.get('title', '')}\" in {a.get('repo', '')} on GitHub{_words(a.get('text'))}", WRITE),
     "github_comment": spec(github_comment, "Comment on a GitHub issue or pull request.", {"issue": _ISSUE, "text": _TEXT}, ["issue", "text"], "sensitive",
                            lambda a: f"comment on {a.get('issue', '')} on GitHub{_words(a.get('text'))}", WRITE)},
    page="https://github.com/settings/tokens", check=_check)
