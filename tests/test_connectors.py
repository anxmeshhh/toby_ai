"""Signing in to services: a fake browser and a fake Google, no network, no real Credential Manager."""

import base64
import hashlib
import io
import json
import threading
import urllib.request
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

import pytest

from toby import claims, cli, config, connectors, limits, private, tools, trust
from toby.connectors import company, gmail, google, oauth
from toby.connectors import vault as vault_mod

APP_ID = "123-abc.apps.googleusercontent.com"
READ = gmail.READ


class FakeGoogle:
    """The token endpoint. Checks PKCE like the real one: the verifier must match the challenge."""

    def __init__(self):
        self.asked: list[dict] = []
        self.challenge = ""
        self.error = None  # (status, body)
        self.scopes = " ".join(gmail.CONNECTOR.scopes)

    def __call__(self, request, timeout=None):
        form = {k: v[0] for k, v in parse_qs((request.data or b"").decode()).items()}
        self.asked.append({"url": request.full_url, **form})
        if self.error:
            raise HTTPError(request.full_url, self.error[0], "no", {}, io.BytesIO(json.dumps(self.error[1]).encode()))
        if "code_verifier" in form:
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == self.challenge
        return io.BytesIO(json.dumps({"access_token": f"access-{len(self.asked)}", "expires_in": 3600,
                                      "refresh_token": "refresh-1", "scope": self.scopes}).encode())


@pytest.fixture
def fake_google(monkeypatch):
    fake = FakeGoogle()
    monkeypatch.setattr(oauth, "urlopen", fake)
    google.GOOGLE.save_client(APP_ID, "app-secret")
    return fake


@pytest.fixture
def browser(monkeypatch, fake_google):
    """The user on the consent page. Set .answer to change what they (or an attacker) send back."""
    class Browser:
        answer = staticmethod(lambda q: {"code": "one-time-code", "state": q["state"]})
        asked: dict = {}
        replies: list = []

        def open(self, url):
            self.asked = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
            fake_google.challenge = self.asked["code_challenge"]
            self.replies = []

            def user():
                back = self.asked["redirect_uri"].rstrip("/") + "/"
                for path in ("favicon.ico", "?" + "&".join(f"{k}={v}" for k, v in self.answer(self.asked).items())):
                    try:
                        with urllib.request.urlopen(back + path, timeout=10) as r:
                            self.replies.append((r.status, r.read().decode()))
                    except HTTPError as exc:
                        self.replies.append((exc.code, exc.read().decode()))

            self.thread = threading.Thread(target=user, daemon=True)
            self.thread.start()

    b = Browser()
    monkeypatch.setattr(private.webbrowser, "open", b.open)
    return b


def test_pkce_matches_the_standard():
    verifier, challenge = oauth.pkce()
    assert 43 <= len(verifier) <= 128 and verifier != oauth.pkce()[0]
    assert challenge == base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


def test_connect_from_start_to_finish(browser, fake_google, vault):
    said = connectors.connect("gmail")
    browser.thread.join(5)
    assert "Gmail is connected" in said and "read and search your mail" in said
    q = browser.asked
    assert q["client_id"] == APP_ID and q["code_challenge_method"] == "S256" and q["access_type"] == "offline"
    assert q["redirect_uri"].startswith("http://127.0.0.1:") and set(q["scope"].split()) == set(gmail.CONNECTOR.scopes)
    assert [status for status, _ in browser.replies] == [404, 200]  # the icon, then the real answer
    sent = fake_google.asked[0]
    assert sent["code"] == "one-time-code" and sent["client_secret"] == "app-secret"
    assert sent["redirect_uri"] == q["redirect_uri"]
    assert json.loads(vault["toby", "gmail"])["refresh_token"] == "refresh-1"
    assert connectors.granted("gmail") == list(gmail.CONNECTOR.scopes) and not connectors.granted("calendar")


def test_secrets_never_reach_a_file(browser):
    connectors.connect("gmail")
    on_disk = "".join(p.read_text("utf-8", "replace") for p in config.HOME.rglob("*") if p.is_file())
    assert APP_ID in on_disk
    assert not any(s in on_disk for s in ("app-secret", "refresh-1", "access-", "one-time-code"))


@pytest.mark.parametrize("answer, problem", [
    (lambda q: {"code": "stolen", "state": "wrong"}, "didn't match"),
    (lambda q: {"code": "stolen"}, "didn't match"),
    (lambda q: {"error": "access_denied", "state": q["state"]}, "said no"),
])
def test_bad_answers_connect_nothing(browser, fake_google, vault, answer, problem):
    browser.answer = answer
    with pytest.raises(tools.ToolError, match=problem):
        connectors.connect("gmail")
    assert fake_google.asked == [] and ("toby", "gmail") not in vault  # the code was never used


def test_nobody_answers(monkeypatch, fake_google):
    monkeypatch.setattr(oauth, "WAIT", -1)
    monkeypatch.setattr(private.webbrowser, "open", lambda url: True)
    with pytest.raises(tools.ToolError, match="nobody answered"):
        connectors.connect("gmail")


def test_only_the_permissions_you_ticked(browser, fake_google):
    fake_google.scopes = READ
    connectors.connect("gmail")
    assert connectors.granted("gmail") == [READ]
    fake_google.scopes = "openid"
    with pytest.raises(tools.ToolError, match="no permission was ticked"):
        connectors.connect("gmail")


def test_tools_appear_only_while_connected_and_allowed(browser, fake_google, monkeypatch):
    fn = lambda: "ok"
    fn.__name__ = "gmail_peek"
    peek = connectors.spec(fn, "peek", {}, [], "read", lambda a: "peeking", READ)
    monkeypatch.setitem(gmail.CONNECTOR.tools, "gmail_peek", peek)
    monkeypatch.setitem(gmail.CONNECTOR.tools, "gmail_other", {**peek, "scope": gmail.WRITE})
    connectors.refresh()
    assert "gmail_peek" not in tools.TOOLS and "compose" in tools.TOOLS
    fake_google.scopes = READ
    connectors.connect("gmail")
    assert "gmail_peek" in tools.TOOLS and "gmail_other" not in tools.TOOLS and "open_app" in tools.TOOLS
    connectors.disconnect("gmail")
    assert "gmail_peek" not in tools.TOOLS


def sign_in(vault, name="gmail"):
    vault["toby", name] = json.dumps({"refresh_token": f"refresh-{name}", "scopes": [READ]})


def test_a_table_held_from_before_sees_new_tools(vault):
    held = tools.TOOLS
    sign_in(vault)
    connectors.refresh()
    assert "gmail_search" in held and "gmail_send" not in held  # only reading was allowed
    vault.clear()
    connectors.refresh()
    assert "gmail_search" not in held and held is tools.TOOLS


def test_connecting_while_toby_reads_its_tools_breaks_nothing(vault, cfg):
    import sys

    saved = json.dumps({"refresh_token": "r", "scopes": list(gmail.CONNECTOR.scopes)})
    stop = threading.Event()

    def flip():
        while not stop.is_set():
            vault["toby", "gmail"] = saved
            connectors.refresh()
            vault.pop(("toby", "gmail"))
            connectors.refresh()

    pace = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)  # switch threads as often as possible
    worker = threading.Thread(target=flip, daemon=True)
    worker.start()
    try:
        for _ in range(1500):
            assert tools.schemas(cfg)
    finally:
        stop.set()
        worker.join(5)
        sys.setswitchinterval(pace)


def test_access_token_is_reused_then_renewed(fake_google, vault, monkeypatch):
    sign_in(vault)
    first = google.GOOGLE.access_token("gmail")
    assert google.GOOGLE.access_token("gmail") == first and len(fake_google.asked) == 1
    assert fake_google.asked[0]["grant_type"] == "refresh_token"
    monkeypatch.setattr(company.time, "time", lambda t=company.time.time(): t + 3600)
    assert google.GOOGLE.access_token("gmail") != first


def test_ended_sign_in_shows_as_disconnected(fake_google, vault):
    sign_in(vault)
    fake_google.error = (400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."})
    with pytest.raises(tools.ToolError, match="toby connect gmail"):
        google.GOOGLE.access_token("gmail")
    assert not connectors.granted("gmail")


def test_disconnect_cancels_at_google_only_when_nothing_else_needs_it(fake_google, vault):
    sign_in(vault)
    sign_in(vault, "calendar")
    assert "Google Calendar uses the same" in connectors.disconnect("gmail")
    assert fake_google.asked == [] and not connectors.granted("gmail") and connectors.granted("calendar")
    assert connectors.disconnect("calendar") == "Google Calendar is disconnected."
    assert fake_google.asked == [{"url": google.GOOGLE.revoke_url, "token": "refresh-calendar"}]
    assert "wasn't connected" in connectors.disconnect("calendar")


def test_disconnect_works_offline(vault, monkeypatch):
    sign_in(vault)
    monkeypatch.setattr(oauth, "urlopen", lambda *a, **k: (_ for _ in ()).throw(URLError("offline")))
    assert "myaccount.google.com" in connectors.disconnect("gmail") and not connectors.granted("gmail")


def test_lost_connection_is_only_retryable_when_safe(monkeypatch):
    monkeypatch.setattr(oauth, "urlopen", lambda *a, **k: (_ for _ in ()).throw(TimeoutError()))
    with pytest.raises(ConnectionError):
        oauth.fetch("GET", "https://x.test/")
    with pytest.raises(tools.ToolError, match="may or may not"):
        oauth.fetch("POST", "https://x.test/", safe=False)


@pytest.fixture
def servers(monkeypatch):
    """Two pretend servers on this PC. .go: where the first one points to; .got: (server, method, path, sign-in) of each request."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Two:
        go, got, urls = "", [], []

    two = Two()
    two.got, two.urls, running = [], [], []

    def handler(n):
        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                two.got.append((n, self.command, self.path, self.headers.get("Authorization")))
                on = self.path == "/start"
                self.send_response(302 if on else 200)
                if on:
                    self.send_header("Location", two.go)
                self.send_header("Content-Length", "0" if on else "2")
                self.end_headers()
                self.wfile.write(b"" if on else b"{}")

            do_GET = do_POST = answer

            def log_message(self, *_):
                pass

        return Handler

    for n in (1, 2):
        server = HTTPServer(("127.0.0.1", 0), handler(n))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        running.append(server)
        two.urls.append(f"http://127.0.0.1:{server.server_address[1]}")
    monkeypatch.setattr(oauth, "urlopen", oauth.build_opener(oauth._Redirects).open)  # the real one: only to this PC
    yield two
    for server in running:
        server.shutdown()
        server.server_close()


def test_a_redirect_to_another_host_doesnt_get_the_sign_in(servers):
    sign, (one, two) = {"Authorization": "Bearer secret"}, servers.urls
    servers.go = f"{two}/file"
    assert oauth.fetch("GET", f"{one}/start", sign) == {}
    assert servers.got == [(1, "GET", "/start", "Bearer secret"), (2, "GET", "/file", None)]
    servers.got.clear()
    servers.go = "/there"  # the same place keeps it
    assert oauth.fetch("GET", f"{one}/start", sign) == {}
    assert servers.got[1] == (1, "GET", "/there", "Bearer secret")
    servers.got.clear()
    with pytest.raises(tools.ToolError, match="may or may not"):
        oauth.fetch("POST", f"{one}/start", sign, b"{}", safe=False)
    assert len(servers.got) == 1


def test_a_redirect_never_leaves_encryption():
    asked = oauth.Request("https://x.test/a", headers={"Authorization": "Bearer secret"})
    with pytest.raises(tools.ToolError, match="without encryption"):
        oauth._Redirects().redirect_request(asked, None, 302, "Found", {}, "http://x.test/a")
    for url, kept in (("https://x.test:443/b", True), ("https://x.test:444/b", False), ("https://y.test/a", False)):
        assert oauth._Redirects().redirect_request(asked, None, 302, "Found", {}, url).has_header("Authorization") is kept


def test_api_renews_a_refused_token_once(vault, monkeypatch):
    sign_in(vault)
    used = []
    monkeypatch.setattr(company.Company, "access_token", lambda self, name: f"t{len(used)}")

    def fetch(method, url, headers, data, safe):
        used.append(headers["Authorization"])
        if len(used) == 1:
            raise oauth.ApiError(401, "UNAUTHENTICATED", "expired")
        return {"url": url, "safe": safe}

    monkeypatch.setattr(oauth, "fetch", fetch)
    assert google.api("gmail", "GET", "https://x.test/a", {"q": "a b"}) == {"url": "https://x.test/a?q=a+b",
                                                                           "safe": True}
    assert used == ["Bearer t0", "Bearer t1"]


def test_every_tool_of_a_service_has_its_place_everywhere(monkeypatch):
    """What it needs beside its own file: text from others is known as that, and only reading is tried again by itself."""
    for c in connectors.every():
        monkeypatch.setattr(tools, "TOOLS", {**tools.TOOLS, **c.tools})
        for name, spec in c.tools.items():
            reads = spec["risk"] == "read"
            assert spec["scope"] in c.scopes and private.refuses(name, {}) == "" and name not in private.HERE
            assert (name in trust.READS_OTHERS or name == "calendar_free") is reads and limits.repeatable(name, {}) is reads
            assert claims.of(name, {}) == (set() if reads else {f"account {name.split('_')[0]}"}) and limits.reaches_out(name, {}) is not reads


def test_a_broken_credential_manager_means_not_connected(monkeypatch):
    from keyring.errors import KeyringError

    monkeypatch.setattr(vault_mod.keyring, "get_password", lambda *a: (_ for _ in ()).throw(KeyringError("locked")))
    assert connectors.granted("gmail") == []


# ---- toby connect / disconnect / connections --------------------------------------------

def test_cli_first_time_asks_for_your_google_app(browser, vault, monkeypatch, capsys):
    from rich.prompt import Prompt

    config.CLIENTS_FILE.unlink()
    vault.clear()
    typed = iter([f" {APP_ID} ", "new-secret"])
    monkeypatch.setattr(Prompt, "ask", lambda *a, **k: next(typed))
    assert cli.main(["connect", "gmail"]) == 0
    assert google.GOOGLE.client_id() == APP_ID and vault["toby", google.GOOGLE.secret] == "new-secret"
    out = capsys.readouterr().out
    assert "Gmail is connected" in out and "new-secret" not in out
    assert cli.main(["connections"]) == 0
    out = capsys.readouterr().out
    assert "connected · Toby can read" in out and "toby connect calendar" in out
    assert cli.main(["disconnect", "gmail"]) == 0 and not connectors.granted("gmail")


def test_cli_problems_are_explained(monkeypatch, capsys):
    from rich.prompt import Prompt

    assert cli.main(["connect", "myspace"]) == 1
    assert "gmail, calendar" in capsys.readouterr().out
    monkeypatch.setattr(Prompt, "ask", lambda *a, **k: "not-an-id")
    assert cli.main(["connect", "gmail"]) == 1
    assert "isn't a Google client ID" in capsys.readouterr().out and not google.GOOGLE.client_id()
