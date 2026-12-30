"""The door for the phone. The phone is a pretend one, over 127.0.0.1; nothing here leaves this PC."""

import base64
import json
import secrets
import threading
import time

import pytest
from test_overlay import ov, stub_window_manager, texts  # noqa: F401  (ov: a fixture)
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import connect

from toby import chat, config, door, lock, overlay, phones, shield, tasks, tools, winapi
from toby.connectors import vault as safe


class Phone:
    """What the page does."""

    def __init__(self, port, who, key, kind="phone", first=None):
        self.ws = connect(f"ws://127.0.0.1:{port}", proxy=None, compression=None, max_size=None)
        n = secrets.token_bytes(32)
        self.ws.send(json.dumps({"v": 1, "id": who, "kind": kind, "n": lock.to_text(n)}))
        self.lock = lock.Lock(key, n, lock.from_text(json.loads(self.ws.recv(5))["n"]), at_pc=False)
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
                                   '{"v":1,"id":"a","kind":"pc","n":"' + "A" * 43 + '"}', b"\x00" * 60])
def test_a_wrong_hello_only_closes_the_line(gate, hello):
    ws = connect(f"ws://127.0.0.1:{gate.port}", proxy=None)
    ws.send(hello)
    with pytest.raises(ConnectionClosed) as closed:
        ws.recv(5)
    assert not closed.value.rcvd.reason and wait(lambda: len(gate.wrong) == 1)


def test_too_many_tries_close_the_door_for_ten_minutes_but_not_for_who_is_in(gate, let_in, monkeypatch):
    inside = let_in()
    for _ in range(door.TRIES):
        assert Phone(gate.port, "somebody", bytes(32)).closed()
    ws = connect(f"ws://127.0.0.1:{gate.port}", proxy=None)
    with pytest.raises(ConnectionClosed):
        ws.recv(5)
    inside.send(t="ping")
    assert inside.until("pong") and inside.until("pong")
    assert "wrong keys" in phones.did()[-1]["what"]
    gate.shut = time.monotonic()  # ten minutes later
    again = Phone(gate.port, inside.who, inside.key)
    assert again.read()["t"] == "state"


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
    _, name, answer = asked(gate)
    assert name == "iPhone" and not phones.known()
    answer(["jobs"])
    paired = phone.read()
    assert paired["t"] == "paired" and phone.closed()
    [(who, saved)] = phones.known().items()
    assert who == paired["id"] and saved["may"] == ["jobs"]
    assert Phone(gate.port, who, lock.from_text(paired["key"])).read()["can"] == ["jobs"]


def test_your_no_stays_a_no(gate, scan):
    phone = scan()
    answer = asked(gate)[2]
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
    asked(gate)[2](None)
    assert first.closed()


def test_no_answer_is_a_no_and_a_late_yes_does_nothing(gate, scan, monkeypatch):
    monkeypatch.setattr(door, "ASK_SECONDS", 0.2)
    phone = scan()
    answer = asked(gate)[2]
    assert phone.read()["t"] == "error"
    answer(["jobs"])
    assert phone.closed() and not phones.known() and gate.posted[-1] == ("phone_gone", answer)


def test_a_phone_that_leaves_takes_its_question_along(gate, scan):
    phone = scan()
    answer = asked(gate)[2]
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
    ov._on_phone_new("iPhone", said.append)
    assert not picture.winfo_exists() and "“iPhone” wants to connect" in texts(ov)
    assert list(press) == ["No", "Only see jobs", "Also ask for things", "Also get files"]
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


# ---- in the bar ----------------------------------------------------------------------------

def test_your_phones_in_settings(ov, monkeypatch):  # noqa: F811
    ov.cfg["phone"] = True
    who, _ = phones.add("iPhone", ["jobs"])
    ov._show_settings()
    assert "iPhone" in texts(ov) and "not here yet" in texts(ov) and "see jobs ✓" in texts(ov) and "ask for things ✓" not in texts(ov)
    ov._allow_phone(who, "ask", True)
    assert "ask for things ✓" in texts(ov)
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
