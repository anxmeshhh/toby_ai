"""Secrets in Windows Credential Manager, under the name "toby". Nothing here touches a file."""

from __future__ import annotations

import json
import logging
import secrets

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from .. import tools

log = logging.getLogger("toby.connectors")
SERVICE = "toby"
PIECE = 1200  # letters: Windows takes 1280 in one entry, and a sign-in of a work account at Microsoft can be longer
IN_PIECES = "in pieces: "


def get(key: str) -> str:
    saved = _read(key)
    return "".join(map(_read, _pieces(saved))) or saved


def _pieces(saved: str) -> list[str]:
    return saved.removeprefix(IN_PIECES).split() if saved.startswith(IN_PIECES) else []


def _read(key: str) -> str:
    try:
        return keyring.get_password(SERVICE, key) or ""
    except KeyringError as exc:
        log.warning("Credential Manager can't be read: %s", type(exc).__name__)
        return ""


def put(key: str, value: str) -> None:
    before, names = _pieces(_read(key)), []
    if len(value) > PIECE:  # the new pieces first and then where they are, so there's always a whole one
        tag, parts = secrets.token_hex(4), [value[i:i + PIECE] for i in range(0, len(value), PIECE)]
        names = [f"{key}.{tag}.{n}" for n in range(len(parts))]
        for name, part in zip(names, parts):
            _write(name, part)
    _write(key, IN_PIECES + " ".join(names) if names else value)
    for name in before:
        _remove(name)


def _write(key: str, value: str) -> None:
    try:
        keyring.set_password(SERVICE, key, value)
    except KeyringError:
        raise tools.ToolError("Windows Credential Manager didn't save the sign-in") from None


def delete(key: str) -> None:
    names = _pieces(_read(key))
    for name in [key, *names]:
        _remove(name)


def _remove(key: str) -> None:
    try:
        keyring.delete_password(SERVICE, key)
    except PasswordDeleteError:
        pass  # already gone
    except KeyringError:
        raise tools.ToolError("Windows Credential Manager didn't remove the sign-in") from None


def sign_in(name: str) -> dict | None:
    """{"refresh_token", "scopes"} (and its "id") for a connected service, or None."""
    try:
        saved = json.loads(get(name) or "null")
    except ValueError:
        return None
    return saved if isinstance(saved, dict) and saved.get("refresh_token") else None
