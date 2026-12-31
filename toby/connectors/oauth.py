"""Signing in through the browser (OAuth 2.0 for desktop apps), standard library only.

  1. Toby starts a tiny web server on this PC only (127.0.0.1, a random free port).
  2. Your browser opens the service's own consent page. Toby never sees your password.
  3. You allow it, and the service sends the browser back to that server with a one-time code.
  4. Toby swaps the code for tokens.

Two locks on the way: `state` proves the answer belongs to our question, and PKCE proves
that whoever swaps the code is the one who asked for it, so a stolen code is useless.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .. import private, tools

BIGGEST = 50_000_000  # bytes of one answer
WAIT = 300  # seconds you have to answer the consent page
PAGE = ("<!doctype html><meta charset=utf-8><title>Toby</title><body style='font:18px Segoe UI;background:#05080c;"
        "color:#cdebf2;padding:15vh 10vw'><h1>{}</h1><p>You can close this tab and go back to Toby.")


class ApiError(tools.ToolError):
    """The service answered with an error. `code` is its own short name for it."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code = status, code


class _Redirects(HTTPRedirectHandler):
    """Going on to where an answer points: Python itself would take the sign-in along to any host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urlsplit(req.full_url), urlsplit(newurl)
        if not getattr(req, "safe", True):
            raise _unsure(old.hostname)
        if old.scheme == "https" and new.scheme != "https":
            raise tools.ToolError(f"{old.hostname} sent me on to an address without encryption, so I stopped")
        going = super().redirect_request(req, fp, code, msg, headers, newurl)
        if going and _place(old) != _place(new):
            going.remove_header("Authorization")
        return going


def _place(url) -> tuple:
    return url.scheme, url.hostname, url.port or {"https": 443, "http": 80}.get(url.scheme)


def _unsure(host: str | None) -> tools.ToolError:
    return tools.ToolError(f"lost the connection to {host}, so it may or may not have gone through. Check before trying again")


urlopen = build_opener(_Redirects).open


def fetch(method: str, url: str, headers: dict | None = None, data: bytes | None = None, safe: bool = True,
          raw: bool = False) -> dict | bytes:
    """The one place connectors use the network. Returns the JSON answer, or with raw the bytes of a file.
    safe: doing it twice is harmless, so a lost connection may be retried."""
    request = Request(url, data, headers or {}, method=method)
    request.safe = safe  # for _Redirects
    try:
        with private.out(f"a request to {urlsplit(url).hostname}"), urlopen(request, timeout=30) as answer:
            got = answer.read(BIGGEST + 1)
    except private.Private as exc:
        raise tools.ToolError(str(exc)) from None
    except HTTPError as exc:
        raise _api_error(exc) from None
    except (OSError, HTTPException):
        host = urlsplit(url).hostname
        if safe:
            raise ConnectionError(f"can't reach {host}; check the internet connection") from None
        raise _unsure(host) from None
    if len(got) > BIGGEST:
        raise tools.ToolError(f"that's over {BIGGEST // 1_000_000} MB, too big for me")
    if raw:
        return got
    try:
        return json.loads(got) if got else {}
    except ValueError:
        raise tools.ToolError(f"{urlsplit(url).hostname} sent an answer I can't read") from None


def _api_error(exc: HTTPError) -> ApiError:
    try:
        body = json.loads(exc.read())
        err = body.get("error") or body.get("code", "")
        if isinstance(err, dict):  # APIs: {"error": {"status", "message"}}
            code, message = str(err.get("status") or err.get("code", "")), str(err.get("message", ""))  # Microsoft has only the code
        else:  # sign-in: {"error", "error_description"}, GitHub: {"message"}, Notion: {"code", "message"}
            code, message = str(err), str(body.get("error_description") or body.get("message", ""))
    except (OSError, ValueError, AttributeError, HTTPException):
        code = message = ""
    return ApiError(exc.code, code, f"{urlsplit(exc.url or '').hostname or 'the service'} said no "
                                    f"({exc.code}): {(message or code or 'no reason given')[:300]}")


def pkce() -> tuple[str, str]:
    """(verifier, challenge): we send the challenge first and reveal the verifier later."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def token(token_url: str, **form: str) -> dict:
    """Ask the token endpoint: swap a code, or a refresh token, for an access token."""
    data = urlencode({k: v for k, v in form.items() if v}).encode()
    return fetch("POST", token_url, {"Content-Type": "application/x-www-form-urlencoded"}, data)


def sign_in(auth_url: str, token_url: str, client_id: str, client_secret: str, scopes: list[str],
            back: str = "http://127.0.0.1:{}/", **extra: str) -> dict:
    """The whole browser round trip. Returns the token endpoint's answer. back: this PC's address, as the service knows it."""
    verifier, challenge = pkce()
    state = secrets.token_urlsafe(24)
    got: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        timeout = 3  # browsers open spare connections and say nothing; don't wait on those

        def do_GET(self):
            url = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path != "/" or not ("code" in q or "error" in q):
                self.send_error(404)  # e.g. the browser asking for an icon
                return
            if not secrets.compare_digest(q.get("state", "").encode(), state.encode()):
                got["problem"] = "the answer didn't match my request, so I ignored it. Try connecting again"
            elif "error" in q:
                got["problem"] = ("you said no on the consent page" if q["error"] == "access_denied"
                                  else f"the sign-in page reported: {q['error'][:100]}")
            else:
                got["code"] = q["code"]
            page = PAGE.format("Got it." if "code" in got else "That didn't work.").encode()
            self.send_response(200 if "code" in got else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, *_):  # the default would print the code
            pass

    with TCPServer(("127.0.0.1", 0), Handler) as server:
        server.timeout = 1
        redirect = back.format(server.server_address[1])
        page = auth_url + "?" + urlencode({
            "client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": " ".join(scopes),
            "state": state, "code_challenge": challenge, "code_challenge_method": "S256", **extra}, quote_via=quote)
        if private.browse(page) is False:
            raise tools.ToolError("couldn't open the browser")
        deadline = time.monotonic() + WAIT
        while not got:
            if time.monotonic() > deadline:
                raise tools.ToolError(f"nobody answered the consent page in {WAIT // 60} minutes")
            server.handle_request()
    if "problem" in got:
        raise tools.ToolError(got["problem"])
    return token(token_url, grant_type="authorization_code", code=got["code"], redirect_uri=redirect,
                 client_id=client_id, client_secret=client_secret, code_verifier=verifier)
