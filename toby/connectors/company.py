"""Signing in at a company through your own app there, and calling its services: Google, Microsoft, Zoom.

Kept where: the app's ID in %USERPROFILE%\\.toby\\oauth_clients.json (it isn't secret); the app's secret (only Google
gives one) and each refresh token in Credential Manager; access tokens (1 hour) in memory.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlencode

from .. import config, driving, tools
from . import Connector, oauth, vault

_access: dict[str, tuple[str, float]] = {}  # sign-in → (access token, when it expires)
_lock = threading.RLock()


def _which(saved: dict) -> str:
    """What stays the same for one sign-in: Microsoft and Zoom give a new refresh token each time."""
    return saved.get("id") or saved["refresh_token"]


@dataclass(frozen=True)
class Company:
    name: str
    label: str
    auth_url: str
    token_url: str
    manage: str  # the page where you take Toby's access away yourself
    id_looks: str  # what an app's ID looks like, as a pattern
    id_hint: str
    secret: str = ""  # its app's secret goes by this name in Credential Manager; "" when there is none
    revoke_url: str = ""
    always: tuple[str, ...] = ()  # permissions every sign-in needs
    extra: dict[str, str] = field(default_factory=dict)  # for the consent page
    back: str = "http://127.0.0.1:{}/"  # where the browser comes back to on this PC, with any port
    why_over: str = ""

    def client_id(self) -> str:
        return config._read_json(config.CLIENTS_FILE, {}).get(self.name, "")

    def save_client(self, app_id: str, secret: str = "") -> None:
        app_id, secret = app_id.strip(), secret.strip()
        if not re.fullmatch(self.id_looks, app_id):
            raise tools.ToolError(f"that isn't a {self.label} client ID; {self.id_hint}")
        if self.secret:
            if not secret:
                raise tools.ToolError(f"{self.label} needs the client secret too; it's next to the client ID")
            vault.put(self.secret, secret)
        config.write_file(config.CLIENTS_FILE, json.dumps({**config._read_json(config.CLIENTS_FILE, {}), self.name: app_id}))

    def _app(self) -> dict[str, str]:
        return {"client_id": self.client_id(), "client_secret": vault.get(self.secret) if self.secret else ""}

    def sign_in(self, c: Connector) -> list[str]:
        """Ask for this service's permissions and save the sign-in. Returns the ones you allowed."""
        if not self.client_id():
            raise tools.ToolError(f"Toby needs your own {self.label} app first. In a terminal, run: toby connect {c.name}")
        got = oauth.sign_in(self.auth_url, self.token_url, **self._app(), scopes=[*self.always, *c.scopes], back=self.back, **self.extra)
        said_yes = {s.rsplit("/", 1)[-1].casefold() for s in got.get("scope", "").split()}  # Microsoft may leave out the address in front
        allowed = [s for s in c.scopes if s.rsplit("/", 1)[-1].casefold() in said_yes]  # Google lets you untick some
        if not allowed:
            raise tools.ToolError(f"no permission was ticked on {self.label}'s page, so there's nothing Toby can do")
        if not got.get("refresh_token"):
            raise tools.ToolError(f"{self.label} didn't send a lasting sign-in. Try connecting again")
        vault.put(c.name, json.dumps({"refresh_token": got["refresh_token"], "scopes": allowed, "id": secrets.token_hex(16)}))
        return allowed

    def sign_out(self, c: Connector, others: list[str]) -> str:
        """Forget the sign-in here, and cancel it at the company. Returns a note for the user, or ''.
        Cancelling ends the whole app's access, so it waits until no other service needs it."""
        with _lock:  # not while a new refresh token is being saved
            saved = vault.sign_in(c.name)
            vault.delete(c.name)
        _access.pop(_which(saved), None)
        if others:
            return f" {self.label} still lists Toby, because {' and '.join(others)} uses the same sign-in app."
        if not self.revoke_url:
            return f" {self.label} still lists Toby: take him off at {self.manage}"
        try:
            self._cancel(saved["refresh_token"])
        except (tools.ToolError, ConnectionError):
            return f" I couldn't cancel it at {self.label} too; you can at {self.manage}"
        return ""

    def _cancel(self, refresh_token: str) -> None:
        oauth.token(self.revoke_url, token=refresh_token)

    def access_token(self, name: str) -> str:
        with _lock:
            saved = vault.sign_in(name)  # looked up every time, so `toby disconnect` works at once
            if not saved:
                raise tools.ToolError(f"{name} isn't connected. The user can run: toby connect {name}")
            cached, expires = _access.get(_which(saved), ("", 0.0))
            if time.time() < expires:
                return cached
            try:
                got = oauth.token(self.token_url, grant_type="refresh_token", refresh_token=saved["refresh_token"], **self._app())
            except oauth.ApiError as exc:
                if exc.code not in ("invalid_grant", "interaction_required"):
                    raise
                if vault.sign_in(name) != saved:  # Toby in another window got the next one meanwhile
                    return self.access_token(name)
                vault.delete(name)  # they ended it: show it as not connected
                from . import refresh

                refresh()
                raise tools.ToolError(f"{self.label} ended the {name} sign-in{self.why_over}. The user can run: toby connect {name}") from None
            new = got.get("refresh_token")
            if new and new != saved["refresh_token"] and vault.sign_in(name) == saved:  # not after `toby disconnect` in another window
                vault.put(name, json.dumps({**saved, "refresh_token": new, "id": _which(saved)}))
            _access[_which(saved)] = got["access_token"], time.time() + int(got.get("expires_in", 3600)) - 60
            return got["access_token"]

    def api(self, name: str, method: str, url: str, params: dict | None = None, body: dict | bytes | None = None,
            kind: str = "application/json", headers: dict | None = None, **more) -> dict | bytes:
        """Call a service as the connected user. kind: of a body in bytes. more: for oauth.fetch."""
        if params:
            url += "?" + urlencode(params, doseq=True)
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        for attempt in (1, 2):
            sent = {"Authorization": f"Bearer {self.access_token(name)}", "Content-Type": kind, **(headers or {})}
            if method != "GET":
                driving.check(f"sent nothing to {self.label}", hold=False)
            try:
                return oauth.fetch(method, url, sent, data, safe=method == "GET", **more)
            except oauth.ApiError as exc:
                if exc.status != 401 or attempt == 2:  # 401: refused, nothing was done; try a fresh token once
                    raise
                _access.clear()
        raise AssertionError("unreachable")
