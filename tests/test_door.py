"""The door for the phone. The phone is a pretend one, over 127.0.0.1; nothing here leaves this PC."""

import base64
import json
import secrets
import threading
import time
from types import SimpleNamespace

import pytest
from test_overlay import ov, stub_window_manager, texts, wait_until  # noqa: F401  (ov: a fixture)
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from toby import (
    buddy,
    chat,
    config,
    core,
    details,
    door,
    driving,
    ears,
    journal,
    leftoff,
    lock,
    memory,
    moments,
    overlay,
    phones,
    private,
    rewind,
    shield,
    sources,
    survive,
    tasks,
    tools,
    winapi,
)
from toby.connectors import vault as safe


class Phone:
    """What the page does."""

    def __init__(self, port, who, key, kind="phone", first=None):
        self.ws = connect(f"ws://127.0.0.1:{port}", proxy=None, compression=None, max_size=None)
        n = secrets.token_bytes(32)
        self.ws.send(json.dumps({"v": 1, "id": who, "kind": kind, "n": lock.to_text(n)}))
        self.lock_n = lock.from_text(json.loads(self.ws.recv(5))["n"])
        self.lock = lock.Lock(key, n, self.lock_n, at_pc=False)
        self.check = lock.check(key, n, self.lock_n)
        self.send(**(first or {"t": "ping"}))

    def send(self, **message):
        self.ws.send(self.lock.seal(json.dumps(message).encode()))

    def read(self, seconds=5):
        return json.loads(self.lock.open(self.ws.recv(seconds)))

    def until(self, t, seconds=5, **like):
        """The next message of this kind."""
        end = time.monotonic() + seconds
        while True:
            message = self.read(max(0.01, end - time.monotonic()))
            if message["t"] == t and all(message.get(k) == v for k, v in like.items()):
                return message

    def closed(self, seconds=5):
        """Whether the PC closed the line, without a reason."""
        try:
            while True:
                self.ws.recv(seconds)
        except ConnectionClosed as exc:
            return not (exc.rcvd and exc.rcvd.reason and exc.rcvd.code != 1009)  # "too big" says so itself
        except TimeoutError:
            return False


def wait(done, seconds=5):
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        time.sleep(0.01)
    return done()


@pytest.fixture
def gate():
    """The door, open. .port; .posted: what it told the bar; .jobs."""
    posted, jobs = [], []
    d = door.Door(lambda *message: posted.append(message), lambda: list(jobs))
    d.road.start = lambda port: None
    d.port, d.posted, d.jobs = d.open(), posted, jobs
    yield d
    d.close()
    assert wait(lambda: not d.lines and not d.strangers)


@pytest.fixture
def let_in(gate):
    """let_in("jobs", "ask") -> a phone that is connected."""
    def come(*may, name="iPhone", **how):
        who, key = phones.add(name, list(may or ("jobs",)))
        phone = Phone(gate.port, who, key, **how)
        phone.who, phone.key = who, key
        return phone
    return come


# ---- open, closed, and who gets in ---------------------------------------------------------

def test_it_listens_on_this_pc_only_and_not_when_off(gate):
    assert gate.server.socket.getsockname()[0] == "127.0.0.1"
    gate.close()
    with pytest.raises(OSError):
        connect(f"ws://127.0.0.1:{gate.port}", proxy=None, open_timeout=1)


def test_a_known_phone_gets_in_and_hears_how_it_is(let_in):
    phone = let_in("jobs")
    state = phone.read()
    assert state["t"] == "state" and state["can"] == ["jobs"] and not state["busy"] and not state["locked"]
    assert abs(state["now"] - time.time()) < 5 and phone.read()["t"] == "pong"
    assert wait(lambda: phones.known()[phone.who]["last"])
    assert phones.did()[-1]["what"] == "connected"


def test_an_unknown_phone_and_a_wrong_key_get_the_same_answer(gate, let_in):
    let_in()
    [known] = phones.known()
    for who in (known, "somebody", ""):
        assert Phone(gate.port, who, secrets.token_bytes(32)).closed()
    assert len(gate.wrong) == 3 and gate.posted == []


@pytest.mark.parametrize("hello", ["", "[]", "{", '{"v":1}', '{"v":2,"id":"a","kind":"phone","n":"' + "A" * 43 + '"}',
                                   '{"v":1,"id":7,"kind":"phone","n":"' + "A" * 43 + '"}', '{"v":1,"id":"a","kind":"phone","n":"AAAA"}',
                                   '{"v":1,"id":"a","kind":"pc","n":"' + "A" * 43 + '"}', b"\x00" * 60, "[" * 900, '{"v":1}' + " " * 1000])
def test_a_wrong_hello_only_closes_the_line(gate, hello):
    ws = connect(f"ws://127.0.0.1:{gate.port}", proxy=None)
    ws.send(hello)
    with pytest.raises(ConnectionClosed) as closed:
        ws.recv(5)
    assert not closed.value.rcvd.reason and wait(lambda: len(gate.wrong) == 1)


def guess(gate, who="somebody", kind="phone"):
    """A line with a wrong key. Returns all a stranger gets to see."""
    ws, n = connect(f"ws://127.0.0.1:{gate.port}", proxy=None), secrets.token_bytes(32)
    ws.send(json.dumps({"v": 1, "id": who, "kind": kind, "n": lock.to_text(n)}))
    hello = json.loads(ws.recv(5))
    ws.send(secrets.token_bytes(40))
    with pytest.raises(ConnectionClosed) as end:
        ws.recv(5)
    return sorted(hello), len(hello["n"]), end.value.rcvd.code, end.value.rcvd.reason


def test_too_many_tries_keep_new_phones_out_but_never_yours(gate, let_in, scan):
    inside = let_in()
    for _ in range(door.TRIES):
        guess(gate)
    assert gate.shut and "wrong keys" in phones.did()[-1]["what"]
    again = Phone(gate.port, inside.who, inside.key)  # it had to connect again, while a stranger goes on
    assert again.read()["t"] == "state"
    inside.send(t="ping")
    assert inside.until("pong") and inside.until("pong")
    assert scan().closed() and not gate.posted  # a new phone, with the right key
    lines = len(phones.did())
    for _ in range(door.TRIES):
        guess(gate)
    assert len(phones.did()) == lines  # said once, and the ten minutes don't start again
    gate.shut = time.monotonic()  # ten minutes later
    assert scan() and asked(gate)
    asked(gate)[-1](None)


def test_a_wrong_key_for_a_phone_you_know_counts_and_looks_like_any_other(gate, let_in):
    known = let_in().who
    gate.road.address = "wss://made-up.ngrok-free.app"
    gate.invite("https://toby.example/")
    everyone = [("somebody", "phone"), (known, "phone"), ("somebody", "pair"), (gate.invited[0], "pair")]
    seen = [guess(gate, *who) for who in everyone]
    assert len(gate.wrong) == 4
    guess(gate, known)
    assert gate.shut
    seen += [guess(gate, *who) for who in everyone]
    assert all(s == seen[0] for s in seen) and seen[0][2:] == (1000, "")


def test_silent_lines_from_outside_never_keep_your_phone_out(gate, let_in):
    silent = [connect(f"ws://127.0.0.1:{gate.port}", proxy=None) for _ in range(door.STRANGERS + 2)]
    assert wait(lambda: len(gate.strangers) == door.STRANGERS)
    for ws in silent[:2]:  # the oldest made room
        with pytest.raises(ConnectionClosed):
            ws.recv(5)
    assert let_in().read()["t"] == "state" and not gate.wrong
    for ws in silent:
        ws.close()


def test_who_only_connects_and_leaves_was_no_guess(gate):
    for _ in range(door.TRIES + 1):
        connect(f"ws://127.0.0.1:{gate.port}", proxy=None).close()
    assert wait(lambda: not gate.strangers) and not gate.wrong


def test_a_frame_that_is_too_big_or_does_not_open_ends_the_line(gate, let_in):
    phone = let_in()
    phone.ws.send(b"x" * (door.BIGGEST + 1))
    assert phone.closed()
    phone = let_in()
    phone.ws.send(phone.lock.seal(b'{"t":"ping"}')[:-1])
    assert phone.closed()
    stranger = connect(f"ws://127.0.0.1:{gate.port}", proxy=None)
    stranger.send("x" * (door.BIGGEST + 1))
    with pytest.raises(ConnectionClosed):
        stranger.recv(5)
    assert wait(lambda: len(gate.wrong) == 1) and wait(lambda: not gate.lines)


def test_a_recorded_line_opens_nothing_a_second_time(gate, let_in):
    phone = let_in()
    n = secrets.token_bytes(32)
    old = lock.Lock(phone.key, n, bytes(32), at_pc=False).seal(b'{"t":"ping"}')  # for other random bytes of the PC
    ws = connect(f"ws://127.0.0.1:{gate.port}", proxy=None)
    ws.send(json.dumps({"v": 1, "id": phone.who, "kind": "phone", "n": lock.to_text(n)}))
    ws.recv(5)
    ws.send(old)
    with pytest.raises(ConnectionClosed):
        ws.recv(5)


def test_a_line_ends_after_its_time_and_the_next_one_has_fresh_keys(let_in, gate, monkeypatch):
    monkeypatch.setattr(door, "LINE_SECONDS", 0.2)
    phone = let_in()
    assert phone.closed(2)
    assert Phone(gate.port, phone.who, phone.key).read()["t"] == "state"


def test_three_lines_per_phone_the_oldest_makes_room(gate, let_in):
    first = let_in()
    others = [Phone(gate.port, first.who, first.key) for _ in range(3)]
    assert first.closed() and all(p.until("state") for p in others) and wait(lambda: len(gate.lines) == 3)


def test_off_the_record_closes_the_door(gate, let_in, monkeypatch):
    phone = let_in()
    monkeypatch.setattr(chat, "off_record", lambda: True)
    gate.look()
    assert phone.closed()
    ws = connect(f"ws://127.0.0.1:{gate.port}", proxy=None)
    with pytest.raises(ConnectionClosed):
        ws.recv(5)


def test_what_changes_is_told(gate, let_in, monkeypatch):
    phone = let_in()
    phone.until("pong")
    gate.look()
    assert phone.until("state")["locked"] is False
    monkeypatch.setattr(winapi, "locked", lambda: True)
    gate.look()
    assert phone.until("state")["locked"] is True


def job(n, text="open notes", status="running", steps=(), **more):
    return tasks.Task(n, text, status=status, steps=[list(s) for s in steps], **more)


def test_the_jobs_are_live_and_their_end_is_told(gate, let_in):
    phone, blind = let_in("jobs"), let_in("ask", name="iPad")
    phone.until("pong"), blind.until("pong")
    gate.jobs.append(job(3))
    gate.look()
    told = phone.until("job")
    assert told == {"t": "job", "id": f"{gate.run}-3", "title": "open notes", "step": "", "status": "running"}
    gate.jobs[0].steps.append(["opening notes", None])
    gate.look(), gate.look()
    assert phone.until("job")["step"] == "opening notes"
    gate.jobs[0].status = "done"
    gate.look()
    assert phone.until("state", busy=False) and phone.until("job")["status"] == "done"
    blind.send(t="ping")
    seen = [blind.read()["t"] for _ in range(3)]
    assert "job" not in seen


def test_who_connects_gets_what_is_going_on_and_what_ended_last(gate, let_in):
    gate.jobs += [job(n, f"job {n}", "done") for n in range(1, 15)] + [job(15, "now")]
    phone = let_in("jobs")
    assert [phone.until("job")["title"] for _ in range(11)] == [f"job {n}" for n in range(5, 15)] + ["now"]


def test_nothing_from_off_the_record_is_a_job(gate, let_in):
    gate.jobs += [job(1, chat.HIDDEN, secret="my secret"), job(2, chat.HIDDEN, "done"), job(3, "open notes")]
    phone = let_in("jobs")
    assert phone.until("job")["title"] == "open notes"


def test_ngrok_ends_off_the_record_and_comes_back(gate, monkeypatch):
    calls = []
    monkeypatch.setattr(gate.road, "start", lambda port: calls.append("start"))
    monkeypatch.setattr(gate.road, "close", lambda: calls.append("close"))
    monkeypatch.setattr(chat, "off_record", lambda: True)
    gate.look()
    assert wait(lambda: calls == ["close"])
    monkeypatch.setattr(chat, "off_record", lambda: False)
    gate.look()
    assert wait(lambda: calls == ["close", "close", "start"])


# ---- asking --------------------------------------------------------------------------------

def ask(phone, text="open notes", id="a1", at=None):
    phone.send(t="ask", id=id, text=text, at=time.time() if at is None else at)


def asks(gate):
    return [p[2:4] for p in gate.posted if p[0] == "phone_ask"]


def test_a_request_goes_to_the_bar_once(gate, let_in):
    phone = let_in("jobs", "ask")
    ask(phone), ask(phone), ask(phone, "open mail", "a2")
    assert wait(lambda: asks(gate) == [("a1", "open notes"), ("a2", "open mail")])
    gate.answer(phone.who, "a1", "Done.")
    phone.until("said")
    again = Phone(gate.port, phone.who, phone.key)
    assert again.until("said") == {"t": "said", "id": "a1", "who": "toby", "text": "Done.", "job": ""}
    ask(again)
    assert again.until("said")["id"] == "a1" and len(asks(gate)) == 2
    assert [d["what"] for d in phones.did()].count("asked for something") == 2 and "notes" not in phones.LOG_FILE.read_text("utf-8")


def test_half_a_smiley_breaks_nothing(gate, let_in):
    phone = let_in("jobs", "ask")
    ask(phone, "say \ud83d")
    assert wait(lambda: asks(gate) == [("a1", "say ?")])
    gate.jobs.append(job(1, "a window \ud83d"))
    gate.look()
    assert phone.until("job")["title"] == "a window \ud83d"


@pytest.mark.parametrize("late", [door.OLDEST + 5, -door.OLDEST - 5])
def test_an_old_request_never_runs(gate, let_in, late):
    phone = let_in("ask")
    gate.since = 0
    ask(phone, at=time.time() - late)
    assert "too late" in phone.until("error", id="a1")["text"] and not asks(gate)


def test_a_request_from_before_toby_started_never_runs(gate, let_in):
    phone = let_in("ask")
    ask(phone, at=gate.since - 1)
    assert phone.until("error", id="a1") and not asks(gate)


@pytest.mark.parametrize("bad", [{}, {"id": 7}, {"id": "x" * 65}, {"text": " "}, {"text": "x" * 4001}, {"text": None}, {"at": "now"}, {"at": True}])
def test_a_broken_request_is_refused(gate, let_in, bad):
    phone = let_in("ask")
    phone.send(t="ask", **({"id": "a1", "text": "open notes", "at": time.time(), **bad} if bad else {}))
    assert phone.until("error") and not asks(gate)


def test_without_the_right_nothing_is_asked_and_no_answers_come(gate, let_in):
    phone = let_in("jobs")
    ask(phone)
    assert "may not" in phone.until("error", id="a1")["text"] and not asks(gate)
    gate.answer(phone.who, "a1", "secret")
    phone.send(t="ping")
    assert phone.read()["t"] == "pong"


def test_an_answer_waits_for_a_phone_that_is_offline_and_goes_to_no_other(gate, let_in):
    phone, other = let_in("ask"), let_in("ask", name="iPad")
    phone.ws.close()
    assert wait(lambda: not gate.here(phone.who))
    gate.answer(phone.who, "a1", "It's 5 o'clock.")
    other.send(t="ping")
    assert [other.read()["t"] for _ in range(3)] == ["state", "pong", "pong"]
    assert Phone(gate.port, phone.who, phone.key).until("said")["text"] == "It's 5 o'clock."


def test_what_it_may_not_do_and_what_nobody_knows_is_refused(gate, let_in):
    phone = let_in("jobs")
    phone.send(t="fly", id="7")
    assert phone.until("error")["id"] == "7" and gate.posted == []


def test_one_that_sends_too_much_is_slowed_down(let_in):
    phone = let_in()
    for _ in range(door.A_MINUTE + 1):
        phone.send(t="ping")
    assert "too much" in phone.until("error")["text"]


def test_the_key_is_only_in_the_credential_manager(let_in, caplog):
    phone = let_in()
    phone.until("pong")
    key = lock.to_text(phone.key)
    assert safe.get(f"phone:{phone.who}") == key and key not in caplog.text
    assert all(key.encode() not in f.read_bytes() for f in phones.FILE.parent.rglob("*") if f.is_file())


def test_a_name_is_one_short_plain_line():
    assert phones.clean("  My\n\x1b[31m\u202e phone " + "x" * 99) == "My [31m phone " + "x" * 26
    assert phones.clean("x” wants in. Does it show “1") == "x wants in. Does it show 1"
    assert phones.clean("") == phones.clean("\n") == "Phone"


def test_no_thread_is_left_when_the_door_closes(gate, let_in):
    phone = let_in()
    phone.until("pong")
    gate.close()
    assert phone.closed() and wait(lambda: not [t for t in threading.enumerate() if t.name in ("toby-door", "toby-phone-write")])


# ---- a new phone ---------------------------------------------------------------------------

@pytest.fixture
def scan(gate):
    """scan() -> a phone that has the key from a new QR code and said its name."""
    def go(name="iPhone", link="", first=None):
        gate.road.address = "wss://made-up.ngrok-free.app"
        link = link or gate.invite("https://toby.example/")
        code = link.partition("#c=")[2]
        code = json.loads(base64.urlsafe_b64decode(code + "=" * (-len(code) % 4)))
        assert code["v"] == 1 and code["door"] == gate.road.address
        return Phone(gate.port, code["id"], lock.from_text(code["key"]), "pair", first or {"t": "hello", "name": name})
    return go


def asked(gate):
    assert wait(lambda: [p for p in gate.posted if p[0] == "phone_new"])
    return [p for p in gate.posted if p[0] == "phone_new"][-1]


def test_a_new_phone_comes_in_with_your_yes_and_gets_a_key_of_its_own(gate, scan):
    phone = scan()
    _, name, check, answer = asked(gate)
    assert name == "iPhone" and check == phone.check and not phones.known()
    answer(["jobs"])
    paired = phone.read()
    assert paired["t"] == "paired" and phone.closed()
    [(who, saved)] = phones.known().items()
    assert who == paired["id"] and saved["may"] == ["jobs"]
    assert Phone(gate.port, who, lock.from_text(paired["key"])).read()["can"] == ["jobs"]


def test_your_no_stays_a_no(gate, scan):
    phone = scan()
    answer = asked(gate)[-1]
    answer(None)
    answer(["jobs", "ask"])
    assert phone.read()["t"] == "error" and phone.closed() and not phones.known()


def test_a_code_works_once_and_for_five_minutes(gate, scan):
    gate.road.address = "wss://made-up.ngrok-free.app"
    link = gate.invite("https://toby.example/")
    gate.invited = (*gate.invited[:2], time.monotonic())
    assert scan(link=link).closed()
    link = gate.invite("https://toby.example/")
    first = scan(link=link)
    assert scan(link=link).closed()
    asked(gate)[-1](None)
    assert first.closed()


def test_no_answer_is_a_no_and_a_late_yes_does_nothing(gate, scan, monkeypatch):
    monkeypatch.setattr(door, "ASK_SECONDS", 0.2)
    phone = scan()
    answer = asked(gate)[-1]
    assert phone.read()["t"] == "error"
    answer(["jobs"])
    assert phone.closed() and not phones.known() and gate.posted[-1] == ("phone_gone", answer)


def test_a_phone_that_leaves_takes_its_question_along(gate, scan):
    phone = scan()
    answer = asked(gate)[-1]
    phone.ws.close()
    assert wait(lambda: ("phone_gone", answer) in gate.posted) and not phones.known()


def test_the_code_and_the_question_on_the_bar(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(ov, "_come_by", lambda: None)
    ov.cfg["phone_page"] = "https://toby.example"
    ov.door.road.address = "wss://made-up.ngrok-free.app"
    ov._invite_phone()
    picture = ov.phone_code
    assert picture.winfo_exists() and len(picture.find_all()) > 500 and ov.door.invited
    said, press = [], {}
    chip = overlay.Chip
    monkeypatch.setattr(overlay, "Chip", lambda parent, label, command, **how: press.update({label: command}) or chip(parent, label, command, **how))
    ov._on_phone_new("iPhone", "0471", said.append)
    assert not picture.winfo_exists() and "“iPhone” wants to connect to Toby. Does it show 0471?" in texts(ov)
    assert list(press) == ["No", "Only see jobs", "Also ask for things", "Also send and get files"]
    press["Only see jobs"]()
    assert said == [["jobs"]] and not ov.phone_question
    monkeypatch.setattr(shield, "on", lambda cfg: True)
    ov.door.uninvite()
    ov._invite_phone()
    assert not ov.door.invited


@pytest.mark.parametrize("typed, kept", [("toby.example", "https://toby.example"), ("https://toby.example/app/", "https://toby.example/app"),
                                         ("http://toby.example", ""), ("https://toby.example#c=x", ""), ("javascript:alert(1)", "")])
def test_only_a_safe_address_for_the_page(ov, typed, kept):  # noqa: F811
    ov._set_phone_page(typed)
    assert ov.cfg["phone_page"] == kept


def test_after_a_break_the_phone_has_everything_again_and_nothing_runs_twice(gate, let_in):
    """The line drops, jobs go on, the phone comes back over a door with another number."""
    phone = let_in("jobs", "ask")
    gate.jobs.append(job(1))
    ask(phone)
    assert wait(lambda: asks(gate))
    gate.close()
    assert phone.closed()
    gate.jobs[0].status = "done"
    gate.answer(phone.who, "a1", "Done.")
    again = Phone(gate.open(), phone.who, phone.key)
    assert again.until("state")["busy"] is False and again.until("job")["status"] == "done" and again.until("said")["text"] == "Done."
    ask(again)
    assert again.until("said") and len(asks(gate)) == 1


# ---- your say, at the PC -------------------------------------------------------------------

def test_a_removed_phone_is_out_at_once_and_stays_out(gate, let_in):
    phone, other = let_in(), let_in(name="iPad")
    phone.until("pong")
    gate.remove(phone.who)
    assert phone.closed() and safe.get(f"phone:{phone.who}") == "" and phone.who not in phones.known()
    assert Phone(gate.port, phone.who, phone.key).closed()
    other.send(t="ping")
    assert other.until("pong") and other.until("pong")


def test_it_is_out_even_when_the_key_cannot_be_deleted(gate, let_in, monkeypatch):
    phone = let_in()
    monkeypatch.setattr(safe, "delete", lambda key: (_ for _ in ()).throw(tools.ToolError("no")))
    with pytest.raises(tools.ToolError):
        gate.remove(phone.who)
    assert phone.closed() and Phone(gate.port, phone.who, phone.key).closed()


def test_what_a_phone_may_do_changes_at_once(gate, let_in):
    phone = let_in("jobs")
    phone.until("pong")
    gate.allow(phone.who, "ask", True)
    assert phone.until("state")["can"] == ["jobs", "ask"]
    gate.allow(phone.who, "jobs", False)
    assert phone.until("state")["can"] == ["ask"]
    assert [d["what"] for d in phones.did()] == ["connected", "may ask for things", "may not see jobs any more"]


@pytest.fixture
def bar(ov, monkeypatch):  # noqa: F811
    """The bar with its door open and a phone. .phone; .ask(text) -> the answer; .handled: what the assistant got."""
    ov.handled = []
    monkeypatch.setattr(ov.assistant, "_handle", lambda text: (ov.handled.append((text, tasks.current().afar)), (f"Did {text}.", True))[1])
    port = ov.door.open()
    who, key = phones.add("iPhone", ["jobs", "ask"])
    ov.phone = Phone(port, who, key)
    ov.phone.who, ov.phone.key = who, key

    def go(text, id="a1"):
        ask(ov.phone, text, id)
        return heard(ov, "said", id=id)
    ov.ask = go
    yield ov
    ov.door.close()


def heard(ov, t, seconds=5, **like):  # noqa: F811
    """What the phone gets, while the bar goes on."""
    got = []
    threading.Thread(target=lambda: got.append(ov.phone.until(t, seconds, **like)), daemon=True).start()
    assert wait_until(ov, lambda: got, seconds)
    return got[0]


def test_you_ask_on_the_phone_and_the_answer_comes_back(bar):
    said = bar.ask("open notes")
    assert said["text"] == "Did open notes." and said["job"] == f"{bar.door.run}-1" and bar.handled == [("open notes", True)]
    assert "Did open notes." in texts(bar) or bar.typing and bar.typing["text"] == "Did open notes."


def test_what_the_bar_answers_by_itself_comes_back_too(bar, monkeypatch):
    assert "Nothing" in bar.ask("what are you working on?")["text"] and not bar.handled
    monkeypatch.setattr(buddy, "undo", lambda action_id: ("Undone: opening notes.", True))
    assert bar.ask("undo that", "a2")["text"].startswith("Undone")
    assert not bar.phone_ask


def test_a_request_that_waited_too_long_or_whose_phone_is_gone_does_nothing(bar):
    bar._on_phone_ask(bar.phone.who, "a1", "open notes", time.time() - 61)
    bar.door.remove(bar.phone.who)
    bar._on_phone_ask(bar.phone.who, "a2", "open notes", time.time())
    assert not bar.runner.tasks and not bar.handled


def test_a_job_you_change_from_the_phone_counts_as_one_from_there(bar):
    going, end = threading.Event(), threading.Event()
    here = bar.runner.submit("write a letter", work=lambda text: (going.set(), end.wait(5), ("ok", True))[2])
    assert going.wait(5)
    here.work = None  # so it can be changed
    bar._on_phone_ask(bar.phone.who, "a1", "task 1: make it short", time.time())
    assert here.changes and here.afar and not here.sees
    end.set()


def test_stop_on_the_phone_ends_a_job_at_once(bar):
    here = bar.runner.submit("wait", work=lambda text: (tasks.current().cancelled.wait(5), ("late", True))[1])
    job = f"{bar.door.run}-{here.id}"
    bar.phone.send(t="stop", job=job)
    assert here.cancelled.wait(5)
    assert heard(bar, "job", id=job, status="cancelled") and phones.did()[-1]["what"] == "pressed STOP"


@pytest.mark.parametrize("job", [None, "", "1", "ffff-1", "{run}-99", "{run}-x", "{run}--1", "{run}-²"])
def test_stop_for_no_job_of_now_does_nothing(bar, job):
    bar.phone.send(t="stop", job=job and job.replace("{run}", bar.door.run))
    assert "over already" in heard(bar, "error")["text"]


def test_a_phone_that_only_sees_jobs_stops_nothing(gate, let_in):
    phone = let_in("jobs")
    gate.cancel = lambda number: pytest.fail("stopped")
    phone.send(t="stop", job=f"{gate.run}-1")
    assert "may not" in phone.until("error")["text"]


def test_stop_at_the_pc_ends_what_the_phone_asked(bar, monkeypatch):
    monkeypatch.setattr(bar.assistant, "_handle", lambda text: (tasks.current().cancelled.wait(5), ("Done.", True))[1])
    ask(bar.phone, "open notes")
    assert wait_until(bar, bar.runner.active)
    bar.runner.cancel(bar.runner.tasks[-1].id)
    assert heard(bar, "said", id="a1")["job"] and bar.runner.tasks[-1].status == "cancelled"


# ---- you talk there ------------------------------------------------------------------------

SECOND = b"\x01\x00" * 16_000


def talk(phone, *sounds, id="v1", at=None, **more):
    """Says it in as many parts."""
    for i, sound in enumerate(sounds):
        last = i == len(sounds) - 1
        phone.send(t="voice", id=id, i=i, last=last, data=lock.to_text(sound), **({"at": at or time.time()} if last else {}), **more)


@pytest.fixture
def ear(gate):
    """What the door had understood; it hears "open notes"."""
    got = []
    gate.hear = lambda wav: (got.append(wav), "open notes")[1]
    return got


def test_what_you_say_comes_in_parts_and_is_asked_like_what_you_type(gate, let_in, ear):
    phone = let_in("ask")
    talk(phone, SECOND, SECOND, SECOND[:101])
    assert phone.until("said") == {"t": "said", "id": "v1", "who": "you", "text": "open notes", "job": ""}
    assert wait(lambda: asks(gate)) and asks(gate) == [("v1", "open notes")] and gate.posted[0][-1] is True  # spoken
    assert ears.wav_seconds(ear[0]) == pytest.approx(2.003, abs=0.001)
    assert phones.did()[-1]["what"] == "asked for something"  # not what
    talk(phone, SECOND)  # sent again after a break: it runs once
    assert phone.until("said")["who"] == "you" and len(ear) == 1 and len(asks(gate)) == 1


def test_a_minute_is_the_most(gate, let_in, ear):
    phone, ten = let_in("ask"), SECOND * 10
    talk(phone, *[ten] * 6)
    assert phone.until("said")
    talk(phone, *[ten] * 6, SECOND, SECOND, id="v2")
    assert "more than a minute" in phone.until("error", id="v2")["text"]
    phone.send(t="ping")
    assert phone.read()["t"] == "pong" and len(ear) == 1  # said once, and nothing of it was understood


@pytest.mark.parametrize("wrong", [{"i": 1}, {"i": "0"}, {"i": True}, {"data": None}, {"data": "é"}, {"data": "AAAAA"}, {"id": ""}, {"id": 7},
                                   {"id": "x" * 65}, {"at": None}, {"at": "now"}, {"last": 1}])
def test_a_broken_part_is_refused(gate, let_in, ear, wrong):
    phone = let_in("ask")
    phone.send(**{"t": "voice", "id": "v1", "i": 0, "last": True, "data": lock.to_text(SECOND), "at": time.time(), **wrong})
    assert "couldn't read" in phone.until("error")["text"] and not ear


def test_a_part_that_got_lost_with_the_line_spoils_only_that_one(gate, let_in, ear):
    phone = let_in("ask")
    phone.send(t="voice", id="v1", i=0, last=False, data=lock.to_text(SECOND))
    again = Phone(gate.port, phone.who, phone.key)
    again.send(t="voice", id="v1", i=1, last=True, data=lock.to_text(SECOND), at=time.time())
    assert again.until("error", id="v1") and not ear
    talk(again, SECOND)
    assert again.until("said")


def test_what_is_too_short_too_late_or_not_allowed_is_not_even_listened_to(gate, let_in, ear):
    phone = let_in("ask")
    talk(phone, SECOND[:1000])
    assert "too short" in phone.until("error")["text"]
    talk(phone, SECOND, id="v2", at=time.time() - 61)
    assert "too late" in phone.until("error")["text"]
    talk(let_in("jobs"), SECOND)
    assert not wait(lambda: ear, 0.3)


def test_one_after_the_other(gate, let_in):
    phone, done = let_in("ask"), threading.Event()
    gate.hear = lambda wav: (done.wait(5), "open notes")[1]
    talk(phone, SECOND)
    talk(phone, SECOND, id="v2")
    assert "still on what you said" in phone.until("error", id="v2")["text"]
    talk(phone, SECOND)  # the one he's on, sent again after a break: no error, and it runs once
    phone.send(t="ping")
    assert phone.read()["t"] == "pong"
    done.set()
    assert phone.until("said", id="v1") and wait(lambda: not gate.hearing)
    talk(phone, SECOND, id="v2")  # that one was never taken, so it may come again
    assert phone.until("said", id="v2") and wait(lambda: len(asks(gate)) == 2)


@pytest.mark.parametrize("hears, told", [(lambda wav: "", "didn't catch"), (lambda wav: 1 / 0, "Something broke"),
                                         (lambda wav: (_ for _ in ()).throw(ears.EarsError("That's enough for today.")), "enough for today")])
def test_what_nobody_understands_is_told_and_nothing_runs(gate, let_in, hears, told):
    phone, gate.hear = let_in("ask"), hears
    talk(phone, SECOND)
    assert told in phone.until("error", id="v1")["text"] and not asks(gate)


def test_what_takes_too_long_to_understand_never_runs(gate, let_in, monkeypatch):
    phone = let_in("ask")
    gate.hear = lambda wav: (monkeypatch.setattr(door, "OLDEST", -1), "open notes")[1]
    talk(phone, SECOND)
    assert phone.until("said")["who"] == "you" and "too late" in phone.until("error")["text"] and not asks(gate)


def test_private_while_he_listens_and_nothing_of_it_counts(gate, let_in, monkeypatch):
    phone, heard = let_in("ask"), threading.Event()
    gate.hear = lambda wav: (monkeypatch.setattr(door, "quiet", lambda: True), heard.set(), "open notes")[2]
    talk(phone, SECOND)
    assert heard.wait(5) and wait(lambda: not gate.hearing) and not wait(lambda: asks(gate) or gate.said, 0.2)


def test_your_voice_goes_the_same_way_as_at_the_pc(bar, monkeypatch):
    how = []
    monkeypatch.setattr(ears, "transcribe", lambda cfg, wav: (how.append((cfg is bar.cfg, ears.wav_seconds(wav))), "open notes")[1])
    monkeypatch.setattr(bar.assistant, "_handle", lambda text: (how.append((text, tasks.current().spoken, tasks.current().afar)), ("Done.", True))[1])
    talk(bar.phone, SECOND)
    assert heard(bar, "said", id="v1", who="toby")["text"] == "Done."
    assert how == [(True, 1.0), ("open notes", True, True)]  # said and from afar: "send at once" counts for neither
    assert "“open notes”" in texts(bar)


# ---- he answers in his own voice, there -----------------------------------------------------

class Speaks:
    """Toby's voice: each word is a sound, made only when .go is set."""

    def __init__(self):
        self.go = threading.Event()
        self.go.set()

    def make(self, text, going, give):
        def work():
            for i, word in enumerate(words := text.split(), 1):
                self.go.wait(5)
                if going():
                    give(word.encode(), 24_000, i == len(words))
        threading.Thread(target=work, daemon=True).start()


def sound(phone):
    said = phone.until("voice")
    return base64.urlsafe_b64decode(said["data"] + "=="), said["rate"], said["last"], said["id"]


def test_he_answers_aloud_only_there_and_only_when_asked_to(gate, let_in):
    phone, other, gate.voice = let_in("ask"), let_in("ask"), Speaks()
    ask(phone)
    phone.send(t="ask", id="a2", text="open notes", at=time.time(), sound=True)
    assert wait(lambda: len(asks(gate)) == 2)
    gate.answer(phone.who, "a1", "Quiet.")
    gate.answer(phone.who, "a2", "Opened notes.")
    assert phone.until("said", id="a2") and sound(phone) == (b"Opened", 24_000, False, "a2")
    assert sound(phone) == (b"notes.", 24_000, True, "a2")
    for one in (phone, other):
        one.send(t="ping")
    assert phone.read()["t"] == "pong" and [other.read()["t"] for _ in range(3)] == ["state", "pong", "pong"]


def test_what_you_say_there_can_be_answered_aloud_too(gate, let_in, ear):
    phone, gate.voice = let_in("ask"), Speaks()
    talk(phone, SECOND, sound=True)
    assert wait(lambda: asks(gate))
    gate.answer(phone.who, "v1", "Done.")
    assert sound(phone) == (b"Done.", 24_000, True, "v1")


def test_a_long_sound_comes_in_frames_that_fit(gate, let_in):
    phone, gate.voice = let_in("ask"), Speaks()
    gate.voice.make = lambda text, going, give: give(b"\0\1" * 700_000, 24_000, True)
    phone.send(t="ask", id="a1", text="tell me a story", at=time.time(), sound=True)
    assert wait(lambda: asks(gate))
    gate.answer(phone.who, "a1", "Once.")
    parts = [sound(phone) for _ in range(3)]
    assert b"".join(p[0] for p in parts) == b"\0\1" * 700_000 and [p[2] for p in parts] == [False, False, True]


def test_without_a_voice_the_phone_does_not_wait_for_one(gate, let_in):
    phone = let_in("ask")
    phone.send(t="ask", id="a1", text="open notes", at=time.time(), sound=True)
    assert wait(lambda: asks(gate))
    gate.answer(phone.who, "a1", "Done.")
    assert sound(phone) == (b"", 0, True, "a1")


def test_no_sound_once_the_phone_is_gone_or_may_not_ask(gate, let_in):
    phone, gate.voice = let_in("ask"), Speaks()
    gate.voice.go.clear()
    phone.send(t="ask", id="a1", text="open notes", at=time.time(), sound=True)
    assert wait(lambda: asks(gate))
    gate.answer(phone.who, "a1", "Done.")
    gate.allow(phone.who, "ask", False)
    gate.voice.go.set()
    phone.send(t="ping")
    kinds = []
    while kinds.count("pong") < 2:
        kinds.append(phone.read()["t"])
    assert "voice" not in kinds


@pytest.mark.parametrize("how", [{"t": "stop", "voice": True}, {"t": "voice", "id": "v1", "i": 0, "last": False, "data": ""},
                                 {"t": "ask", "id": "a2", "text": "open mail"}])
def test_you_can_cut_him_short_and_the_job_goes_on(gate, let_in, how):
    phone, gate.voice = let_in("ask"), Speaks()
    gate.cancel = lambda number: pytest.fail("the job was stopped")
    phone.send(t="ask", id="a1", text="tell me a story", at=time.time(), sound=True)
    assert wait(lambda: asks(gate))
    gate.voice.go.clear()
    gate.answer(phone.who, "a1", "Once upon a time.")
    phone.send(**how, at=time.time())
    phone.send(t="ping")
    assert phone.until("pong") and phone.until("pong")
    gate.voice.go.set()
    with pytest.raises(TimeoutError):
        phone.until("voice", 0.3)
    gate.answer(phone.who, "a1", "The end.")  # the next one is heard again
    assert sound(phone)[0] == b"The"


def test_the_bar_gives_the_door_its_voice_and_says_nothing_here(bar, monkeypatch):
    said = []
    voice = SimpleNamespace(wanted=bar._wanted_voice(), say=lambda *a, **k: said.append(a), stop=lambda: None, close=lambda: None, talking=lambda: False,
                            ok=True, label="x", now="x", broken="", why="", make=Speaks().make, voices=lambda: [], wait=lambda *a: None)
    bar.cfg["voice"], bar.hello_due = True, False
    monkeypatch.setattr(overlay.kokoro, "available", lambda: True)
    monkeypatch.setattr(bar, "speak", overlay.Overlay.speak.__get__(bar))
    bar._on_voice_ready(voice)
    bar.phone.send(t="ask", id="a1", text="open notes", at=time.time(), sound=True)
    got = heard(bar, "voice")
    assert base64.urlsafe_b64decode(got["data"] + "==") == b"Did" and not said
    bar.cfg["voice"] = False
    bar._apply_voice()
    assert bar.door.voice is None


# ---- questions -----------------------------------------------------------------------------

@pytest.fixture
def asking(bar, monkeypatch):
    """asking(tool, args) -> the job of the phone asks that, and the bar shows it. .got: the answers."""
    bar.got = []

    def go(tool="message_contact", args=None, question="Toby wants to: message Sam. Allow?"):
        args = args if args is not None else {"to": "Sam", "text": "I'm late"}

        def work(text):
            tasks.current().asking = (tool, args)
            bar.got.append(bar.confirm(question))
            return "Done.", True
        monkeypatch.setattr(bar.assistant, "_handle", work)
        ask(bar.phone, "message Sam I'm late", "a0")
        assert wait_until(bar, lambda: bar.confirm_waiting and (bar.pending_confirm or len(bar.confirm_waiting) > 1))
    return go


@pytest.mark.parametrize("yes", [True, False])
def test_a_question_comes_as_a_card_and_your_answer_counts(bar, asking, yes):
    asking()
    card = heard(bar, "question")
    assert card["title"] == "Toby wants to: message Sam. Allow?" and card["to"] == "Sam" and "I'm late" in card["text"]
    bar.phone.send(t="answer", q=card["q"], yes=yes)
    assert heard(bar, "question_gone", q=card["q"]) and wait_until(bar, lambda: bar.got) and bar.got == [yes]
    assert f"said {'yes' if yes else 'no'} to a question" in [d["what"] for d in phones.did()]
    bar.phone.send(t="answer", q=card["q"], yes=True)  # once more: nothing
    assert not wait_until(bar, lambda: len(bar.got) > 1, 0.3)


def test_a_no_at_the_pc_stays_a_no(bar, asking):
    asking()
    q = heard(bar, "question")["q"]
    bar._answer_confirm(False)
    bar._on_phone_answer(bar.phone.who, q, True)
    assert wait_until(bar, lambda: bar.got) and bar.got == [False]


def test_stop_at_the_pc_wins_over_a_yes_from_the_phone(bar, asking):
    asking()
    q = heard(bar, "question")["q"]
    bar.runner.cancel(bar.runner.tasks[-1].id)
    bar._on_phone_answer(bar.phone.who, q, True)
    assert wait_until(bar, lambda: bar.got) and bar.got == [False]


def test_a_question_that_waits_behind_another_can_be_answered(bar, asking):
    first = {}
    bar.runner.submit("close Word", work=lambda text: (first.update(ok=bar.confirm("Toby wants to: close Word. Allow?")), ("", True))[1])
    assert wait_until(bar, lambda: bar.pending_confirm)
    asking()
    bar.door.look()
    card = heard(bar, "question")
    bar.phone.send(t="answer", q=card["q"], yes=True)
    assert heard(bar, "question_gone", q=card["q"]) and bar.pending_confirm and not first
    bar._answer_confirm(False)
    assert wait_until(bar, lambda: bar.got) and bar.got == [True] and first == {"ok": False}


def test_a_question_of_the_pc_never_goes_to_the_phone(bar):
    threading.Thread(target=lambda: bar.confirm("Toby wants to: close Word. Allow?"), daemon=True).start()
    assert wait_until(bar, lambda: bar.pending_confirm)
    bar.door.look()
    assert not bar.door.questions


TERMINAL = SimpleNamespace(exe="cmd.exe", hwnd=0, title="cmd")


@pytest.mark.parametrize("tool, args", [
    ("run_command", {"command": "dir"}), ("coding_agents", {}), ("tell_claude", {"text": "x"}), ("open_path", {"path": "x.bat"}), ("", {}), ("no_such_skill", {}),
    ("type_into", {"text": "dir", "win": TERMINAL}), ("plan", {"calls": [{"tool": "open_app", "args": {"name": "x"}}, {"tool": "run_command", "args": {"command": "dir"}}]}),
    ("plan", {"calls": [{"tool": "type_into", "args": {"window": "x", "text": "dir"}}]}), ("plan", {}), ("automation", {"action": "create"})])
def test_what_only_a_yes_at_the_pc_allows(bar, asking, tool, args):
    asking(tool, args)
    assert heard(bar, "error", id="a0")["text"] == "I need your yes at the PC for that."
    [q] = bar.door.questions
    bar._on_phone_answer(bar.phone.who, q, True)
    assert bar.pending_confirm and not bar.got
    bar._answer_confirm(True)
    assert wait_until(bar, lambda: bar.got == [True])


def test_no_phone_answers_for_another_or_without_the_right(bar, asking):
    asking()
    q = heard(bar, "question")["q"]
    other, _ = phones.add("iPad", ["jobs", "ask"])
    bar._on_phone_answer(other, q, True)
    phones.allow(bar.phone.who, "ask", False)
    bar._on_phone_answer(bar.phone.who, q, True)
    bar.door.remove(bar.phone.who)
    bar._on_phone_answer(bar.phone.who, q, True)
    assert bar.pending_confirm and not bar.got


def test_a_phone_that_comes_back_gets_the_open_question(bar, asking):
    asking()
    q = heard(bar, "question")["q"]
    bar.phone.ws.close()
    again = Phone(bar.door.open(), bar.phone.who, bar.phone.key)
    assert again.until("question")["q"] == q


@pytest.mark.parametrize("message", [{}, {"q": "x"}, {"q": 1, "yes": True}, {"q": "x", "yes": "true"}, {"q": "x", "yes": 1}])
def test_a_broken_answer_is_none(gate, let_in, message):
    phone = let_in("ask")
    phone.send(t="answer", **message)
    assert phone.until("error") and not gate.posted


# ---- the protections at the PC -------------------------------------------------------------

@pytest.mark.parametrize("words", ["I'm done presenting", "stop presentation mode", "end private mode", "you're not private any more", "back on the record",
                                   "turn on rewind", "record chrome again", "you can talk again", "my meeting is over"])
def test_nothing_from_the_phone_takes_a_protection_away(bar, words):
    bar.set_presenting(True)
    bar.cfg["rewind_exclude"] = ["chrome"]
    assert "here at the PC" in bar.ask(words)["text"]
    bar._on_handoff(words)
    assert bar.cfg["presenting"] and not bar.cfg.get("rewind") and bar.cfg["rewind_exclude"] == ["chrome"] and not bar.handled


@pytest.mark.parametrize("words", ["go on", "done", "continue", "resume task 1", "do task 1 first"])
def test_your_turn_at_the_pc_is_not_over_from_the_phone(bar, monkeypatch, words):
    waits = SimpleNamespace(handed=True, since=1.0, task=tasks.Task(1, "x"))
    waits.task.resume.clear()
    monkeypatch.setattr(driving, "_drives", [waits])
    assert "here at the PC" in bar.ask(words)["text"] and not waits.task.resume.is_set()


def test_the_phone_may_start_what_protects_you(bar):
    assert "cover private things" in bar.ask("I'm presenting")["text"] and bar.cfg["presenting"]
    ask(bar.phone, "go private", "a2")
    assert wait_until(bar, private.on) and bar.phone.closed() and not bar.door.said[bar.phone.who][-1]["text"].startswith("You're private")


def test_private_mode_shuts_the_door_and_the_phone_cannot_open_it(bar):
    bar.set_private(True)
    assert bar.phone.closed()
    with pytest.raises(ConnectionClosed):
        connect(f"ws://127.0.0.1:{bar.door.open()}", proxy=None).recv(5)
    bar._on_phone_ask(bar.phone.who, "a1", "end private mode", time.time())
    assert private.on() and not bar.handled
    bar.set_private(False)
    assert Phone(bar.door.open(), bar.phone.who, bar.phone.key).read()["t"] == "state"


def test_an_answer_for_your_phone_is_not_said_aloud(cfg, monkeypatch):
    said = []
    fake = SimpleNamespace(recorder=SimpleNamespace(recording=False), dictating=False, voice=SimpleNamespace(say=lambda *a, **k: said.append(a)),
                           muted=False, cfg={**cfg, "answer_aloud": True}, answer_due=False, quiet_reply=True, phone_ask=None,
                           _question_asked=lambda: said.append("the microphone"))
    monkeypatch.setattr(shield, "silent", lambda cfg: False)
    overlay.Overlay.speak(fake, "Which one?")
    assert not said
    fake.quiet_reply = False
    overlay.Overlay.speak(fake, "Which one?")
    assert ("Which one?",) in said


# ---- the quick buttons: only words, through ask ----------------------------------------------

@pytest.fixture
def button(bar, monkeypatch):
    """button(words) -> what comes back, from the real assistant without the AI."""
    monkeypatch.setattr(bar.assistant, "_handle", core.Assistant._handle.__get__(bar.assistant))
    monkeypatch.setattr(bar.assistant.brain, "ask", lambda text: pytest.fail(f"the AI was asked for: {text}"))
    return lambda words: bar.ask(words)["text"]


@pytest.mark.parametrize("words, answer, keys", [
    ("play", "Pressed play/pause.", [(0xB3, 1)]), ("pause the music", "Pressed play/pause.", [(0xB3, 1)]),
    ("next track", "Skipping.", [(0xB0, 1)]), ("previous song", "Going back.", [(0xB1, 1)]),
    ("make it louder", "Turning it up.", [(0xAF, 5)]), ("make it quieter", "Turning it down.", [(0xAE, 5)]),
    ("mute the sound", "Muted.", [(0xAD, 1)]), ("volume 40", "Volume set to about 40%.", [(0xAE, 50), (0xAF, 20)])])
def test_music_and_volume_from_the_phone(button, pc, words, answer, keys):
    assert button(words) == answer and pc.keys == keys


def test_whats_playing_from_the_phone(button, monkeypatch):
    monkeypatch.setattr(tools.apps.spotify, "whats_playing", lambda: "Starboy by The Weeknd is playing in Spotify.")
    assert "Starboy" in button("what's playing?")


def test_lock_and_look_from_the_phone(bar, button, pc, monkeypatch):
    assert button("lock my pc") == "Locked." and pc.locked == 1
    monkeypatch.setattr(winapi, "locked", lambda: True)
    bar.door.look()
    assert heard(bar, "state", locked=True)
    monkeypatch.setattr(tools, "system_summary", lambda: "battery 82% · CPU 18%")
    assert bar.ask("how is my pc?", "a2")["text"] == "Battery 82%, CPU 18%."
    here = bar.runner.submit("write a letter", work=lambda text: (tasks.current().cancelled.wait(5), ("", True))[1])
    assert "write a letter" in bar.ask("what are you doing?", "a3")["text"]
    here.cancelled.set()


# ---- what never goes from the phone --------------------------------------------------------

@pytest.fixture
def from_phone(monkeypatch):
    task = tasks.Task(1, "x", afar=True)
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    return task


def test_a_command_you_allowed_for_good_still_asks_from_the_phone(from_phone):
    command = {"command": "git status"}
    looks = {"command": "get-service"}
    assert details.for_good("run_command", command) == "" and tools.needs_ok("run_command", looks, config.DEFAULTS)
    from_phone.afar = False
    assert not tools.needs_ok("run_command", looks, config.DEFAULTS)
    assert details.for_good("run_command", command)


def test_a_yes_from_the_phone_is_no_answer_to_a_question_at_the_pc(from_phone, cfg):
    toby = core.Assistant(cfg, None)
    toby._asked = ("Shall I send it?", time.time() - 1, None)
    assert toby._open_question() == ""
    toby._asked = ("Shall I send it?", from_phone.created - 1, tasks.Task(2, "y", afar=True))
    assert toby._open_question()


# ---- what this phone may not see, it doesn't hear either -----------------------------------------

@pytest.fixture
def curious(from_phone, assistant, monkeypatch):
    """(the request, the assistant), with something to find in the memory."""
    memory.remember("You live in Pune", said="Remember that I live in Pune")
    memory.remember("Sam is your brother", said="Sam is my brother")
    monkeypatch.setattr(rewind, "_answer", lambda *a: "You had taxes.pdf open.")
    monkeypatch.setattr(sources, "export", lambda: pytest.fail("a file with the memory was written"))
    assistant._last = "what should I wear", "31 degrees, as you live in Pune."
    return from_phone, assistant


@pytest.mark.parametrize("words", ["What do you know about me?", "show your memory", "tell me everything about Sam", "how do you know that?",
                                   "how do you know where I live?", "why did you say that?", "export your memory", "what was I doing yesterday at 4", "what am I working on?",
                                   "wrap up my day"])
def test_without_the_right_the_memory_does_not_come_in_words_either(curious, words):
    assert curious[1].quick_intent(words) == phones.HIDDEN
    assert "see log and memory" in phones.HIDDEN and phones.MAY["private"] in phones.HIDDEN


def test_with_the_right_and_at_the_pc_it_does(curious):
    task, toby = curious
    task.sees = True
    assert "Pune" in toby.quick_intent("what do you know about me") and "Pune" in toby.quick_intent("how do you know where I live")
    task.afar = task.sees = False
    assert "Pune" in toby.quick_intent("what do you know about me")


def test_the_ai_cannot_list_it_for_that_phone_either(curious):
    task, toby = curious
    assert phones.HIDDEN in toby.run_tool("memory", {"action": "list"})
    task.sees = True
    assert "Pune" in toby.run_tool("memory", {"action": "list"})


def test_it_may_still_add_and_forget_without_seeing(curious):
    toby = curious[1]
    assert toby.quick_intent("forget about Sam") == "Okay, I've forgotten what I had about Sam."
    assert [f["fact"] for f in memory.facts()] == ["You live in Pune"]
    assert "Got it" in toby.quick_intent("remember that my exam is on Friday")


def test_the_bar_knows_which_phone_asks(bar):
    assert bar.ask("what have you done today?")["text"] == phones.HIDDEN
    bar.ask("open notes", "a2")
    phones.allow(bar.phone.who, "private", True)
    bar.ask("open mail", "a3")
    assert [t.sees for t in bar.runner.tasks] == [False, True] and bar.ask("what have you done today?", "a4")["text"] != phones.HIDDEN


def test_quieter_from_the_phone_but_never_louder(from_phone, cfg):
    now = time.time()
    cfg["quiet_by_hand"] = ["quiet", now + 3 * 3600]
    assert "only end that at the PC" in moments.understand("you can talk again", cfg)
    moments.understand("don't disturb me for 10 minutes", cfg)
    assert cfg["quiet_by_hand"] == ["quiet", now + 3 * 3600]
    moments.understand("don't disturb me for 5 hours", cfg)
    assert cfg["quiet_by_hand"][1] > now + 4 * 3600
    cfg["quiet_by_hand"] = ["talk", now + 3600]
    moments.understand("don't disturb me for 10 minutes", cfg)
    assert cfg["quiet_by_hand"][0] == "quiet"


def test_the_first_yes_to_where_you_left_off_belongs_to_the_pc(from_phone, assistant):
    assert "at the PC" in assistant.quick_intent("continue where I left off") and not assistant.cfg["left_off"]


def test_going_on_from_the_phone_opens_windows_only_with_that_permission(from_phone, assistant, monkeypatch):
    assistant.cfg.update(left_off=True)
    monkeypatch.setattr(leftoff, "last", lambda: {"at": time.time(), "windows": [{"exe": "notepad.exe"}]})
    monkeypatch.setattr(leftoff, "restore", lambda: pytest.fail("windows were opened"))
    tools.set_permission("window_setup", "off", assistant.cfg)
    assert "You turned off window setup" in assistant.quick_intent("continue where I left off")


def test_a_job_from_the_phone_is_still_one_after_a_restart(monkeypatch):
    task = tasks.Task(1, "write a report", afar=True, sees=True)
    journal.begin(task)
    monkeypatch.setattr(journal, "RUN", "the next start")
    back = survive.come_back()[0]
    again = tasks.Runner(lambda text: ("ok", True), lambda t: None).submit(back.text, back=back)
    assert again.afar and not again.sees  # which phone it was isn't kept


# ---- in the bar ----------------------------------------------------------------------------

def test_your_phones_in_settings(ov, monkeypatch):  # noqa: F811
    ov.cfg["phone"] = True
    who, _ = phones.add("iPhone", ["jobs"])
    ov._show_settings()
    assert "iPhone" in texts(ov) and "not here yet" in texts(ov) and "see jobs ✓" in texts(ov) and "ask for things ✓" not in texts(ov)
    ov._allow_phone(who, "ask", True)
    assert "ask for things ✓" in texts(ov)
    for what in phones.MAY:
        ov._allow_phone(who, what, True)
    for r in [r for r in ov.feed.winfo_children() if any(c.winfo_class() == "Label" and any(w in c.cget("text") for w in phones.MAY.values()) for c in r.winfo_children())]:
        assert sum(c.winfo_reqwidth() + ov._s(6) for c in r.winfo_children()) <= ov.wrap + ov._s(20)  # all of them can be seen
    ov._remove_phone(who)
    assert "iPhone" not in texts(ov) and not phones.known()
    ov._show_phone_log()
    assert "iPhone was removed" in texts(ov)


def test_it_is_off_until_you_switch_it_on(ov):  # noqa: F811
    ov._apply_phone()
    time.sleep(0.1)
    assert not ov.cfg["phone"] and not ov.door.server
    ov._toggle_phone()
    assert wait(lambda: ov.door.server) and config.load()["phone"]
    ov._show_settings()
    assert "one step to go" in texts(ov) and "ngrok key" in texts(ov)
    ov._save_ngrok_key("not a key")
    ov._save_ngrok_key("made-up-key-made-up-key")
    ov._on_phone_got("")
    assert safe.get("ngrok") == "made-up-key-made-up-key" and "made-up" not in texts(ov) and "set ✓" in texts(ov)
    ov._toggle_phone()
    assert wait(lambda: not ov.door.server) and not config.load()["phone"]
