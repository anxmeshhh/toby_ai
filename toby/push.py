"""A notification on your phone while the page is closed: "a job is done" or "he needs your yes", and nothing else. Off until
you switch it on twice: at the PC for that phone, and on the phone itself.

It goes through the push service of your phone's maker (Apple, Google, Mozilla or Microsoft). They see that something came,
when, and from which address. Which of the two it is, is encrypted for the page (RFC 8291) and always as long.
"""

from __future__ import annotations

import base64
import http.client
import json
import logging
import os
import re
import threading
import time
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from . import phones, private
from .connectors import vault

log = logging.getLogger("toby.phone")
KEY = "push-key"  # in Windows Credential Manager, like where each phone gets them
SERVICES = re.compile(r"(?:[a-z0-9-]+\.)*push\.apple\.com|fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|(?:[a-z0-9-]+\.)+notify\.windows\.com")
WAITS = 3600  # seconds the service keeps it for a phone that is off
KINDS = ("done", "yes")
SIZE = 32  # bytes of every message, so its length says nothing
_lock = threading.Lock()


def _text(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _bytes(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _public(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _key() -> ec.EllipticCurvePrivateKey:
    """This PC's own, made the first time. The page needs its public half to switch notifications on."""
    with _lock:
        saved = vault.get(KEY)
        if saved:
            return ec.derive_private_key(int(saved, 16), ec.SECP256R1())
        key = ec.generate_private_key(ec.SECP256R1())
        vault.put(KEY, f"{key.private_numbers().private_value:x}")
        return key


def public_key() -> str:
    return _text(_public(_key()))


def add(phone: str, endpoint: object, p256dh: object, auth: object) -> bool:
    """Where the page of this phone gets them. False: that's no push service I know, so nothing ever goes there."""
    try:
        to = urlsplit(endpoint)
        fine = (to.scheme == "https" and bool(SERVICES.fullmatch(to.netloc)) and len(endpoint) < 1000 and endpoint.isascii()
                and endpoint.isprintable() and " " not in endpoint and len(_bytes(auth)) == 16)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _bytes(p256dh))
    except (ValueError, TypeError, AttributeError):
        return False
    if fine:
        vault.put(f"push:{phone}", json.dumps([endpoint, p256dh, auth]))
        phones.change(phone, push=True)
    return fine


def drop(phone: str) -> None:
    phones.change(phone, push=False)
    vault.delete(f"push:{phone}")


def sealed(words: bytes, p256dh: str, auth: str, key: ec.EllipticCurvePrivateKey | None = None, salt: bytes = b"") -> bytes:
    """RFC 8291: only the page can open it. key, salt: for tests; else new ones each time."""
    key, salt = key or ec.generate_private_key(ec.SECP256R1()), salt or os.urandom(16)
    theirs, mine = _bytes(p256dh), _public(key)
    shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))

    def derive(secret: bytes, salt: bytes, info: bytes, size: int) -> bytes:
        return HKDF(hashes.SHA256(), size, salt, info).derive(secret)

    secret = derive(shared, _bytes(auth), b"WebPush: info\0" + theirs + mine, 32)
    lock = AESGCM(derive(secret, salt, b"Content-Encoding: aes128gcm\0", 16))
    return (salt + (4096).to_bytes(4, "big") + bytes([len(mine)]) + mine
            + lock.encrypt(derive(secret, salt, b"Content-Encoding: nonce\0", 12), words + b"\2", None))


def _signed(host: str) -> str:
    """Who it's from (RFC 8292): this PC's key, no name. A push service wants an address to write to, so it gets a made-up one."""
    key = _key()
    said = ".".join(_text(json.dumps(part, separators=(",", ":")).encode()) for part in (
        {"typ": "JWT", "alg": "ES256"}, {"aud": f"https://{host}", "exp": int(time.time()) + 12 * 3600, "sub": "mailto:nobody@example.com"}))
    r, s = decode_dss_signature(key.sign(said.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={said}.{_text(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={_text(_public(key))}"


def _send(phone: str, kind: str) -> None:
    try:
        endpoint, p256dh, auth = json.loads(vault.get(f"push:{phone}"))
        to = urlsplit(endpoint)
        with private.out("a notification for your phone"):
            line = http.client.HTTPSConnection(to.netloc, timeout=15)
            try:
                line.request("POST", f"{to.path}{'?' * bool(to.query)}{to.query}", sealed(json.dumps({"k": kind}).ljust(SIZE).encode(), p256dh, auth),
                             {"Authorization": _signed(to.netloc), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
                              "TTL": str(WAITS), "Urgency": "high"})
                answer = line.getresponse().status
            finally:
                line.close()
    except (OSError, ValueError, http.client.HTTPException) as exc:  # no internet, or private meanwhile: the page shows it later anyway
        log.info("a notification didn't go out: %s", type(exc).__name__)
        return
    if answer in (404, 410):  # you switched them off on the phone
        drop(phone)
    elif answer >= 300:
        log.warning("the push service said %s", answer)


def tell(phone: str, kind: str) -> None:
    """kind: "done" or "yes". Not on the screen's thread: it can take seconds."""
    if kind in KINDS and phones.known().get(phone, {}).get("push") and phones.may(phone, "push"):
        threading.Thread(target=_send, args=(phone, kind), daemon=True, name="toby-push").start()
