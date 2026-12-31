"""Google: your own Google app (its ID and secret), signing in, and calling the APIs.

Kept where: the app's ID in %USERPROFILE%\\.toby\\oauth_clients.json (it isn't secret); the
app's secret and each refresh token in Credential Manager; access tokens (1 hour) in memory.
"""

from __future__ import annotations

import json
import threading
import time
from urllib.parse import urlencode

from .. import config, driving, tools
from . import Connector, oauth, vault

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SECRET = "google-client-secret"
ID_ENDING = ".apps.googleusercontent.com"

_access: dict[str, tuple[str, float]] = {}  # refresh token → (access token, when it expires)
_lock = threading.Lock()


def client_id() -> str:
    return config._read_json(config.CLIENTS_FILE, {}).get("google", "")


def save_client(app_id: str, secret: str) -> None:
    app_id, secret = app_id.strip(), secret.strip()
    if not app_id.endswith(ID_ENDING):
        raise tools.ToolError(f"that isn't a Google client ID; it ends with {ID_ENDING}")
    if not secret:
        raise tools.ToolError("Google needs the client secret too; it's next to the client ID")
    vault.put(SECRET, secret)
    config.write_file(config.CLIENTS_FILE, json.dumps({**config._read_json(config.CLIENTS_FILE, {}), "google": app_id}))


def sign_in(c: Connector) -> list[str]:
    """Ask for this service's permissions and save the sign-in. Returns the ones you allowed."""
    if not client_id():
        raise tools.ToolError(f"Toby needs your own Google app first. In a terminal, run: toby connect {c.name}")
    got = oauth.sign_in(AUTH_URL, TOKEN_URL, client_id(), vault.get(SECRET), list(c.scopes),
                        access_type="offline", prompt="consent")  # offline: so it lasts longer than an hour
    said_yes = got.get("scope", "").split()
    allowed = [s for s in c.scopes if s in said_yes]  # Google lets you untick some
    if not allowed:
        raise tools.ToolError("no permission was ticked on Google's page, so there's nothing Toby can do")
    if not got.get("refresh_token"):
        raise tools.ToolError("Google didn't send a lasting sign-in. Try connecting again")
    vault.put(c.name, json.dumps({"refresh_token": got["refresh_token"], "scopes": allowed}))
    return allowed


def sign_out(c: Connector, others: list[str]) -> str:
    """Forget the sign-in here, and cancel it at Google. Returns a note for the user, or ''.
    Cancelling ends the whole app's access, so it waits until no other service needs it."""
    refresh_token = vault.sign_in(c.name)["refresh_token"]
    vault.delete(c.name)
    _access.pop(refresh_token, None)
    if others:
        return f" Google still lists Toby, because {' and '.join(others)} uses the same sign-in app."
    try:
        oauth.token(REVOKE_URL, token=refresh_token)
    except (tools.ToolError, ConnectionError):
        return " I couldn't cancel it at Google too; you can at https://myaccount.google.com/connections"
    return ""


def access_token(name: str) -> str:
    with _lock:
        saved = vault.sign_in(name)  # looked up every time, so `toby disconnect` works at once
        if not saved:
            raise tools.ToolError(f"{name} isn't connected. The user can run: toby connect {name}")
        refresh_token = saved["refresh_token"]
        cached, expires = _access.get(refresh_token, ("", 0.0))
        if time.time() < expires:
            return cached
        try:
            got = oauth.token(TOKEN_URL, grant_type="refresh_token", refresh_token=refresh_token,
                              client_id=client_id(), client_secret=vault.get(SECRET))
        except oauth.ApiError as exc:
            if exc.code != "invalid_grant":
                raise
            vault.delete(name)  # Google ended it: show it as not connected
            from . import refresh

            refresh()
            raise tools.ToolError(f"Google ended the {name} sign-in (for apps in testing that's after 7 days). "
                                  f"The user can run: toby connect {name}") from None
        _access[refresh_token] = got["access_token"], time.time() + int(got.get("expires_in", 3600)) - 60
        return got["access_token"]


def api(name: str, method: str, url: str, params: dict | None = None, body: dict | bytes | None = None,
        kind: str = "application/json", **more) -> dict | bytes:
    """Call a Google API as the connected user. kind: of a body in bytes. more: for oauth.fetch."""
    if params:
        url += "?" + urlencode(params, doseq=True)
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    for attempt in (1, 2):
        headers = {"Authorization": f"Bearer {access_token(name)}", "Content-Type": kind}
        if method != "GET":
            driving.check("sent nothing to Google", hold=False)
        try:
            return oauth.fetch(method, url, headers, data, safe=method == "GET", **more)
        except oauth.ApiError as exc:
            if exc.status != 401 or attempt == 2:  # 401: refused, nothing was done; try a fresh token once
                raise
            _access.clear()
    raise AssertionError("unreachable")
