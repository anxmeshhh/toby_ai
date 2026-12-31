"""Notifications while the page is closed. The push service is a pretend one; nothing here leaves this PC."""

import json
import threading
import time
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from test_door import gate, let_in, wait  # noqa: F401  (fixtures and helpers)

from toby import door, phones, private, push, tasks, winapi
from toby.connectors import vault

APPLE = "https://web.push.apple.com/made-up"
AUTH = "BTBZMqHH6r4Tts7J_aSIgg"
PAGE = ec.derive_private_key(int.from_bytes(push._bytes("q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94"), "big"), ec.SECP256R1())
P256DH = push._text(push._public(PAGE))


@pytest.fixture
def service(monkeypatch):
    """A push service. .got: (host, path, body, headers); .says: its answer."""
    s = SimpleNamespace(got=[], says=201)

    class Fake:
        def __init__(self, host, timeout):
            self.host = host

        def request(self, method, path, body, headers):
            s.got.append((self.host, path, body, headers))

        def getresponse(self):
            return SimpleNamespace(status=s.says)

        def close(self):
            pass
    monkeypatch.setattr(push.http.client, "HTTPSConnection", Fake)
    return s


def opened(body: bytes) -> dict:
    """What the service worker of the page reads."""
    salt, theirs, box = body[:16], body[21:86], body[86:]
    mine = push._bytes(P256DH)
    shared = PAGE.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    secret = HKDF(hashes.SHA256(), 32, push._bytes(AUTH), b"WebPush: info\0" + mine + theirs).derive(shared)
    key = HKDF(hashes.SHA256(), 16, salt, b"Content-Encoding: aes128gcm\0").derive(secret)
    nonce = HKDF(hashes.SHA256(), 12, salt, b"Content-Encoding: nonce\0").derive(secret)
    return json.loads(AESGCM(key).decrypt(nonce, box, None).rstrip(b"\2"))


def on(phone):
    """Both of you switched them on."""
    phones.allow(phone, "push", True)
    assert push.add(phone, APPLE, P256DH, AUTH)


# ---- what goes out ---------------------------------------------------------------------------------

def test_the_example_of_the_standard():
    """RFC 8291, section 5."""
    key = ec.derive_private_key(int.from_bytes(push._bytes("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"), ec.SECP256R1())
    made = push.sealed(b"When I grow up, I want to be a watermelon", P256DH, AUTH, key, push._bytes("DGv6ra1nlYgDCS1FRnbzlw"))
    assert P256DH == "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
    assert push._text(made) == ("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
                                "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_only_two_words_go_out_and_the_service_cannot_tell_which(service):
    phone, _ = phones.add("Sam's iPhone", ["jobs"])
    on(phone)
    push.tell(phone, "done")
    push.tell(phone, "yes")
    push.tell(phone, "write a letter to Alex")
    assert wait(lambda: len(service.got) == 2)
    assert sorted(opened(body)["k"] for _, _, body, _ in service.got) == ["done", "yes"]
    assert len({len(body) for _, _, body, _ in service.got}) == 1
    host, path, body, headers = service.got[0]
    assert (host, path) == ("web.push.apple.com", "/made-up") and b"done" not in body and b"yes" not in body
    assert set(headers) == {"Authorization", "Content-Encoding", "Content-Type", "TTL", "Urgency"}
    assert "Sam" not in str(headers)


def test_the_signature_is_for_that_service_and_names_nobody(service):
    word, token, key = push._signed("web.push.apple.com").replace("t=", "").replace("k=", "").replace(",", "").split()
    head, claims, signature = token.split(".")
    said = json.loads(push._bytes(claims))
    assert word == "vapid" and said["aud"] == "https://web.push.apple.com" and said["sub"].endswith("@example.com")
    assert 0 < said["exp"] - time.time() <= 24 * 3600 and key == push.public_key() == push.public_key()
    raw = push._bytes(signature)
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push._bytes(key)).verify(
        encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))


@pytest.mark.parametrize("endpoint", ["https://example.com/x", "http://web.push.apple.com/x", "https://web.push.apple.com.example.com/x", "https://web.push.apple.com:8443/x",
                                      "https://x@web.push.apple.com/x", "https://127.0.0.1/x", "https://web.push.apple.com/x\r\nHost: y", "https://evilpush.apple.com/x", "", 5, None])
def test_it_only_goes_to_push_services(endpoint):
    phone, _ = phones.add("iPhone", ["jobs"])
    assert not push.add(phone, endpoint, P256DH, AUTH) and not phones.known()[phone].get("push")


@pytest.mark.parametrize("p256dh, auth", [("", AUTH), (P256DH[:-4], AUTH), (P256DH, "x"), (None, AUTH), (P256DH, 5)])
def test_a_broken_subscription(p256dh, auth):
    assert not push.add(phones.add("iPhone", ["jobs"])[0], APPLE, p256dh, auth)


def test_nothing_goes_out_unless_both_are_on_and_never_in_private_mode(service):
    phone, _ = phones.add("iPhone", ["jobs", "ask"])
    push.tell(phone, "done")
    push.add(phone, APPLE, P256DH, AUTH)
    push.tell(phone, "done")  # switched on at the phone, but not at the PC
    on(phone)
    private.go()
    push._send(phone, "done")
    assert not service.got


def test_one_that_ended_is_forgotten(service):
    phone, _ = phones.add("iPhone", ["jobs"])
    on(phone)
    service.says = 410
    push._send(phone, "done")
    assert not phones.known()[phone]["push"] and not vault.get(f"push:{phone}")


def test_a_removed_phone_leaves_nothing_behind():
    phone, _ = phones.add("iPhone", ["jobs"])
    on(phone)
    phones.remove(phone)
    assert not vault.get(f"push:{phone}")


# ---- switching it on ---------------------------------------------------------------------------------

def test_the_phone_switches_it_on_after_you_allowed_it_at_the_pc(gate, let_in):  # noqa: F811
    phone = let_in("jobs")
    phone.send(t="push")
    assert "may not do that" in phone.until("error")["text"]
    gate.allow(phone.who, "push", True)
    phone.send(t="push")
    assert phone.until("push") == {"t": "push", "key": push.public_key(), "on": False}
    phone.send(t="push", endpoint="https://example.com/x", p256dh=P256DH, auth=AUTH)
    assert "stay off" in phone.until("error", id="push")["text"]
    phone.send(t="push", endpoint=APPLE, p256dh=P256DH, auth=AUTH)
    assert phone.until("push")["on"] is True
    assert "apple" not in phones.FILE.read_text() and AUTH not in phones.FILE.read_text()  # that's in the Credential Manager
    phone.send(t="push", on=False)
    assert phone.until("push")["on"] is False and not vault.get(f"push:{phone.who}")
    on(phone.who)
    gate.allow(phone.who, "push", False)  # you, at the PC
    assert not vault.get(f"push:{phone.who}")


# ---- when --------------------------------------------------------------------------------------------

@pytest.fixture
def told(gate, monkeypatch):  # noqa: F811
    """[(phone, kind)] of what goes out. You are at the PC."""
    out = []
    monkeypatch.setattr(push, "tell", lambda phone, kind: out.append((phone, kind)))
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 1)
    monkeypatch.setattr(door, "_locked", lambda: False)
    return out


def done(n=1, took=5, **more):
    return tasks.Task(n, "open notes", status="done", reply="Done.", started=time.time() - took, **more)


def test_a_job_from_the_phone(gate, let_in, told):  # noqa: F811
    phone = let_in("jobs", "ask")
    phone.until("pong")
    gate.theirs = {n: (phone.who, "a1") for n in range(1, 9)}
    gate.finished(done())  # short, and the page is open
    assert not told
    gate.finished(done(took=30))  # maybe the phone is in your pocket by now
    phone.ws.close()
    assert wait(lambda: not gate.here(phone.who))
    gate.finished(done())
    assert told == [(phone.who, "done")] * 2
    for no in (done(secret="x"), done(private=True), tasks.Task(1, "x", status="cancelled")):
        gate.finished(no)
    gate.close()
    gate.finished(done())
    assert len(told) == 2


def test_a_job_from_the_pc_only_when_you_left_it(gate, told, monkeypatch):  # noqa: F811
    sees, _ = phones.add("iPhone", ["jobs"])
    phones.add("iPad", ["ask"])
    gate.finished(done(took=30))
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 500)
    gate.finished(done())
    gate.finished(done(took=30, work=print))  # a rule: nobody waits for it
    assert not told
    gate.finished(done(took=30))
    assert told == [(sees, "done")]


def test_a_question_once_when_nobody_sees_it(gate, let_in, told):  # noqa: F811
    phone = let_in("jobs", "ask")
    phone.until("pong")
    task = tasks.Task(1, "x")
    entry = {"asked": time.time(), "question": "Allow?", "tool": "message_contact", "args": {}, "of": task, "shown": True}
    gate.theirs, gate.waiting = {1: (phone.who, "a1")}, lambda: [entry]
    gate.look()
    assert phone.until("question") and not told  # it's on the phone's screen
    entry["asked"] -= door.UNSEEN
    gate.look()
    gate.look()
    assert told == [(phone.who, "yes")]
    gate.waiting = lambda: []
    gate.look()
    assert not gate.pushed


def test_nothing_off_the_record(gate, told, monkeypatch):  # noqa: F811
    who, _ = phones.add("iPhone", ["jobs", "ask"])
    gate.theirs = {1: (who, "a1")}
    monkeypatch.setattr(door, "quiet", lambda: True)
    gate.finished(done())
    assert not told


def test_the_key_of_this_pc_is_made_once(monkeypatch):
    keys = []
    threads = [threading.Thread(target=lambda: keys.append(push.public_key())) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(set(keys)) == 1 and vault.get(push.KEY)
