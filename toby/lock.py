"""The lock between a phone and this PC: only the two of them can read what is sent, not ngrok and not the page's host.

Both sides know a secret key of 32 bytes (from the QR code, later one of their own) and each sends 32 fresh random bytes.
From these come two keys, one per direction, for this connection only. Every frame is AES-256-GCM; its nonce is the number
of the frame in that direction. So a changed, repeated, left out or old frame doesn't open. docs/learn/phone.md has it all."""

from __future__ import annotations

import base64

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

SIZE = 32  # bytes of a key, and of the random bytes each side sends
FROM_PHONE, FROM_PC = b"toby phone to pc", b"toby pc to phone"


class Broken(Exception):
    """This frame doesn't open: close the line, and say nothing about why."""


def to_text(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def from_text(text: object) -> bytes:
    """32 bytes in base64url. Broken when it's anything else."""
    if isinstance(text, str) and len(text) == 43 and text.isascii():
        raw = base64.urlsafe_b64decode(text + "=")
        if to_text(raw) == text:
            return raw
    raise Broken


def derive(key: bytes, phone_n: bytes, pc_n: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=SHA256(), length=SIZE, salt=phone_n + pc_n, info=info).derive(key)


def check(key: bytes, phone_n: bytes, pc_n: bytes) -> str:
    """Four digits that only this phone and this PC show, so you see that the phone that asks is the one in your hand."""
    raw = HKDF(algorithm=SHA256(), length=4, salt=phone_n + pc_n, info=b"toby check").derive(key)
    return f"{int.from_bytes(raw, 'big') % 10000:04d}"


class Lock:
    """One side of one connection. Frames must be sealed and opened in the order they travel."""

    def __init__(self, key: bytes, phone_n: bytes, pc_n: bytes, at_pc: bool = True):
        out, back = (FROM_PC, FROM_PHONE) if at_pc else (FROM_PHONE, FROM_PC)
        self._out, self._in = (AESGCM(derive(key, phone_n, pc_n, info)) for info in (out, back))
        self._sent = self._got = 0

    def seal(self, raw: bytes) -> bytes:
        frame = self._out.encrypt(self._sent.to_bytes(12, "big"), raw, None)
        self._sent += 1
        return frame

    def open(self, frame: object) -> bytes:
        if not isinstance(frame, bytes):
            raise Broken
        try:
            raw = self._in.decrypt(self._got.to_bytes(12, "big"), frame, None)
        except (InvalidTag, ValueError):
            raise Broken from None
        self._got += 1
        return raw
