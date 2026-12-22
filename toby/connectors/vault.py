"""Secrets in Windows Credential Manager, under the name "toby". Nothing here touches a file."""

from __future__ import annotations

import json
import logging

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from .. import tools

log = logging.getLogger("toby.connectors")
SERVICE = "toby"


def get(key: str) -> str:
    try:
        return keyring.get_password(SERVICE, key) or ""
    except KeyringError as exc:
        log.warning("Credential Manager can't be read: %s", type(exc).__name__)
        return ""


def put(key: str, value: str) -> None:
    try:
        keyring.set_password(SERVICE, key, value)
    except KeyringError:
        raise tools.ToolError("Windows Credential Manager didn't save the sign-in") from None


def delete(key: str) -> None:
    try:
        keyring.delete_password(SERVICE, key)
    except PasswordDeleteError:
        pass  # already gone
    except KeyringError:
        raise tools.ToolError("Windows Credential Manager didn't remove the sign-in") from None


def sign_in(name: str) -> dict | None:
    """{"refresh_token", "scopes"} for a connected service, or None."""
    try:
        saved = json.loads(get(name) or "null")
    except ValueError:
        return None
    return saved if isinstance(saved, dict) and saved.get("refresh_token") else None
