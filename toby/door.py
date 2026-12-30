"""The door for your phone: a small server on this PC that only phones with a key get through. Off until you switch
"Phone" on in /settings.

    phone ── the page ──► ngrok ──► 127.0.0.1 ──► this door ──► the same Toby as at the PC

It listens on 127.0.0.1 only; ngrok.py makes it reachable. What is sent, and in which order: docs/learn/phone.md.
Every line has its own thread to read and one to write, so a slow phone never holds up the screen. The door never
touches a window: it posts to the bar's inbox, like every other thread.
"""

from __future__ import annotations

import base64
import json
import logging
import queue
import secrets
import threading
import time
from collections import OrderedDict, deque

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from . import chat, lock, ngrok, phones, winapi
from .tools import ToolError

try:
    from . import private as private_mode
except ImportError:  # shortcut: private mode (TR4) isn't merged yet; make it a plain import once it is
    private_mode = None

log = logging.getLogger("toby.phone")
logging.getLogger("websockets").setLevel(logging.CRITICAL)  # its log quotes what strangers send

BIGGEST = 1024 * 1024  # bytes in one frame
TRIES, TRY_SECONDS = 5, 600  # so many wrong ones in that time, and new lines are refused for that time
GREET_SECONDS = 10  # to say who you are
LINE_SECONDS = 1800  # then the phone connects again, with fresh keys
LINES = 3  # per phone
STRANGERS = 10  # lines that haven't shown their key yet
ENDED = 10  # jobs that are over, for a phone that comes back
LONGEST = 300  # characters of a job's title and step
LONGEST_ASK, LONGEST_ANSWER = 4000, 20_000
OLDEST = 60  # seconds between Send on the phone and the start here
KEPT = 20  # answers for a phone that is away
A_MINUTE = 60  # messages from one phone
INVITE_SECONDS = 300  # a QR code works that long, and once
ASK_SECONDS = 120  # for your yes at the PC


class Wrong(Exception):
    """Not one of your phones."""


class Line:
    """One phone that is connected."""

    def __init__(self, ws, key: lock.Lock, phone: str):
        self.ws, self.key, self.phone, self.gone = ws, key, phone, False
        self.first: dict = {}  # the message it showed its key with
        self.out: queue.Queue = queue.Queue(maxsize=500)
        self.times: deque = deque(maxlen=A_MINUTE)

    def read(self, seconds: float) -> dict:
        raw = self.key.open(self.ws.recv(timeout=max(0.0, seconds)))
        try:
            message = json.loads(raw)
        except ValueError:
            message = None
        if not isinstance(message, dict):
            raise lock.Broken
        return message

    def send(self, t: str, **what) -> None:
        if self.gone:
            return
        try:
            self.out.put_nowait({"t": t, **what})
        except queue.Full:  # it doesn't read any more: it gets everything anew when it connects again
            self.close()

    def write(self) -> None:
        """Its writing thread: frames must be sealed in the order they leave."""
        try:
            while (message := self.out.get()) is not None:
                self.ws.send(self.key.seal(json.dumps(message, ensure_ascii=False).encode()))
        except (ConnectionClosed, OSError):
            pass

    def close(self) -> None:
        """From any thread. Nothing it still sends counts from here on."""
        self.gone = True
        threading.Thread(target=self.ws.close, daemon=True, name="toby-phone-close").start()  # it can take a moment


class Door:
    """post(*message): puts it in the bar's inbox. tasks(): the jobs, oldest first. cancel(job's number): False if it's over."""

    def __init__(self, post, tasks=lambda: [], cancel=lambda number: False):
        self.post, self.tasks, self.cancel = post, tasks, cancel
        self.lock = threading.RLock()  # the bar's thread takes it too, so never do anything slow while you have it
        self.turning = threading.Lock()  # opening or closing, one after the other
        self.lines: list[Line] = []
        self.strangers = 0
        self.wrong: list[float] = []  # when
        self.shut = 0.0  # until then no new lines
        self.server = None
        self.road = ngrok.Road(lambda: post("phone_road"))
        self.invited: tuple[str, bytes, float] | None = None  # (id, key, until) of the QR code on the screen
        self.hushed = False  # closed because you're off the record
        self.run = secrets.token_hex(2)  # job 3 of today isn't job 3 of yesterday
        self.state: dict = {}  # what the phones were told last
        self.told: dict[str, dict] = {}  # the same, by job
        self.since = time.time()  # what was sent before Toby started isn't done now
        self.heard: OrderedDict[tuple[str, str], None] = OrderedDict()  # (phone, id) of what they asked: each runs once
        self.theirs: dict[int, tuple[str, str]] = {}  # task: (the phone that asked, the id it gave that)
        self.said: dict[str, deque] = {}  # phone: Toby's last answers, for when it comes back

    # ---- open and closed -------------------------------------------------------------

    def open(self) -> int:
        """Returns the port."""
        with self.turning:
            if not self.server:
                server = serve(self._come_in, "127.0.0.1", 0, max_size=BIGGEST, compression=None, close_timeout=2,
                               open_timeout=GREET_SECONDS, server_header=None)
                threading.Thread(target=server.serve_forever, daemon=True, name="toby-door").start()
                self.server = server
            port = self.server.socket.getsockname()[1]
            self.hushed = quiet()
            if not self.hushed:
                self.road.start(port)
            return port

    def close(self) -> None:
        with self.turning:
            with self.lock:
                server, self.server = self.server, None
                self._hang_up(list(self.lines))
            self.road.close()
            if server:
                server.shutdown()

    def _hush(self) -> None:
        """Off the record started or ended: ngrok goes and comes with it."""
        with self.turning:
            self.road.close()
            if self.server and not quiet():
                self.road.start(self.server.socket.getsockname()[1])

    def _hang_up(self, lines: list[Line]) -> None:
        for line in lines:
            line.close()

    def refuses(self) -> bool:
        """Off, off the record, or somebody tried too many keys."""
        with self.lock:
            return not self.server or quiet() or time.monotonic() < self.shut

    def _guessed(self) -> None:
        """Somebody tried a wrong key. Phones that are connected already don't notice when it was one too many."""
        now = time.monotonic()
        with self.lock:
            self.wrong = [at for at in self.wrong if now - at < TRY_SECONDS] + [now]
            if len(self.wrong) < TRIES:
                return
            self.wrong, self.shut = [], now + TRY_SECONDS
        phones.note("Somebody", f"tried {TRIES} wrong keys, so nobody new gets in for {TRY_SECONDS // 60} minutes")

    # ---- one line, from its first byte to its last -------------------------------------

    def _come_in(self, ws) -> None:
        """Whoever isn't let in only sees the line close, whatever the reason."""
        with self.lock:
            busy = self.strangers >= STRANGERS
            self.strangers += not busy
        if busy:
            return
        line = None
        try:
            line = self._greet(ws)
        except Wrong:
            self._guessed()
            log.info("a line without the right key was refused")
        except (ConnectionClosed, TimeoutError, OSError):
            pass  # it left again, or said nothing: that's no guess
        except ToolError:
            log.warning("couldn't keep the key of a new phone")
        finally:
            with self.lock:
                self.strangers -= 1
        if line:
            self._stay(line)

    def _greet(self, ws) -> Line | None:
        if self.refuses():
            return None
        try:
            hello = json.loads(self._first(ws, str))
            kind, who, phone_n = hello["kind"], hello["id"], lock.from_text(hello["n"])
            if hello["v"] != 1 or kind not in ("pair", "phone") or not isinstance(who, str):
                raise Wrong
        except (ValueError, KeyError, TypeError, lock.Broken):
            raise Wrong from None
        pc_n = secrets.token_bytes(lock.SIZE)
        ws.send(json.dumps({"v": 1, "n": lock.to_text(pc_n)}))
        key = self._key(kind, who) or secrets.token_bytes(lock.SIZE)  # a stranger gets the same answers, and nothing opens
        line = Line(ws, lock.Lock(key, phone_n, pc_n), who)
        try:
            first = line.key.open(self._first(ws, bytes))
            line.first = json.loads(first)
            if not isinstance(line.first, dict):
                raise Wrong
        except (lock.Broken, ValueError):
            raise Wrong from None
        return self._let_in(line, kind)

    @staticmethod
    def _first(ws, kind: type):
        try:
            got = ws.recv(timeout=GREET_SECONDS)
        except ConnectionClosed as exc:
            if exc.sent and exc.sent.code == 1009:  # too big
                raise Wrong from None
            raise
        if not isinstance(got, kind):
            raise Wrong
        return got

    def _key(self, kind: str, who: str) -> bytes | None:
        if kind == "phone":
            return phones.key(who)
        with self.lock:
            invited = self.invited
        return invited[1] if invited and invited[0] == who and time.monotonic() < invited[2] else None

    # ---- a new phone ---------------------------------------------------------------------

    def invite(self, page: str) -> str:
        """The link for the QR code. What comes after # is never sent to the page's server."""
        who, key = secrets.token_urlsafe(12), secrets.token_bytes(lock.SIZE)
        with self.lock:
            self.invited = who, key, time.monotonic() + INVITE_SECONDS
        code = json.dumps({"v": 1, "door": self.road.address, "id": who, "key": lock.to_text(key)}, separators=(",", ":"))
        return f"{page}#c={base64.urlsafe_b64encode(code.encode()).rstrip(b'=').decode()}"

    def uninvite(self) -> None:
        with self.lock:
            self.invited = None

    def _pair(self, line: Line) -> None:
        """It had the key from the QR code. Now you say at the PC whether it comes in, and what it may do."""
        with self.lock:
            if self.refuses() or not self.invited or self.invited[0] != line.phone:
                return
            self.invited = None  # it works once
        if line.first.get("t") != "hello":
            return
        name, said, done = phones.clean(line.first.get("name")), [], threading.Event()

        def answer(allowed: list[str] | None) -> None:  # None: no
            if not done.is_set():
                said.append(allowed)
                done.set()

        self.post("phone_new", name, answer)
        end = time.monotonic() + ASK_SECONDS
        try:
            while not done.is_set() and time.monotonic() < end and not self.refuses():
                try:
                    line.ws.recv(timeout=0.3)  # it has nothing to say now; this notices when it leaves
                    return
                except TimeoutError:
                    pass
            with self.lock:  # a yes that comes now is too late
                yes = said[0] if said else None
                done.set()
            if yes is None or self.refuses():
                line.ws.send(line.key.seal(json.dumps({"t": "error", "id": "", "text": "Your PC said no."}).encode()))
                return
            phone, key = phones.add(name, yes)
            try:
                line.ws.send(line.key.seal(json.dumps({"t": "paired", "id": phone, "key": lock.to_text(key)}).encode()))
            except ConnectionClosed:
                phones.remove(phone)
                return
            phones.note(name, "was let in")
            self.post("phone_road")
        finally:
            done.set()
            self.post("phone_gone", answer)

    def _let_in(self, line: Line, kind: str) -> Line | None:
        if kind == "pair":
            return self._pair(line)
        with self.lock:
            mine = [x for x in self.lines if x.phone == line.phone]
            if self.refuses() or line.phone not in phones.known():
                return None
            self._hang_up(mine[:len(mine) - LINES + 1])  # the oldest one makes room: often it's only a dead one
            self.lines = [x for x in self.lines if not x.gone] + [line]
        return line

    def _stay(self, line: Line) -> None:
        end = time.monotonic() + LINE_SECONDS
        threading.Thread(target=line.write, daemon=True, name="toby-phone-write").start()
        name = phones.known().get(line.phone, {}).get("name", "")
        phones.note(name, "connected")
        self._was_here(line.phone)
        try:
            self._welcome(line)
            self._heard(line, line.first)
            while not line.gone:
                message = line.read(end - time.monotonic())
                if line.gone or self.refuses_line(line.phone):
                    break
                self._heard(line, message)
        except (ConnectionClosed, TimeoutError, OSError):
            pass  # it left, or it's time for fresh keys
        except lock.Broken:
            log.info("a frame didn't open, so the line was closed")
        finally:
            line.gone = True
            line.out.queue.clear()
            line.out.put(None)
            self._was_here(line.phone)
            with self.lock:
                self.lines = [x for x in self.lines if x is not line]

    @staticmethod
    def refuses_line(phone: str) -> bool:
        return quiet() or phone not in phones.known()

    @staticmethod
    def _was_here(phone: str) -> None:
        try:
            phones.change(phone, last=time.time())
        except OSError:
            log.warning("couldn't save when a phone was here", exc_info=True)

    # ---- what is said ------------------------------------------------------------------

    def _welcome(self, line: Line) -> None:
        """Everything as it is now, after each connect."""
        with self.lock:  # so nothing newer can get in between
            line.send("state", **self._now(), now=time.time(), can=phones.known().get(line.phone, {}).get("may", []))
            if phones.may(line.phone, "jobs"):
                for job, what in self._jobs().items():
                    line.send("job", id=job, **what)
            for what in self.said.get(line.phone, ()) if phones.may(line.phone, "ask") else ():
                line.send("said", **what)

    def _now(self) -> dict:
        return {"busy": any(t.active for t in self.tasks()), "locked": _locked()}

    def _jobs(self) -> dict[str, dict]:
        """What is going on, and what ended last. Nothing of what you said off the record."""
        shown = [t for t in self.tasks() if not t.secret and t.text != chat.HIDDEN and not getattr(t, "private", False)]
        ended = [t for t in shown if not t.active][-ENDED:]
        return {f"{self.run}-{t.id}": {"title": t.text[:LONGEST], "step": t.last_step[:LONGEST], "status": t.status}
                for t in shown if t.active or t in ended}

    def _heard(self, line: Line, message: dict) -> None:
        now = time.monotonic()
        if len(line.times) == A_MINUTE and now - line.times[0] < 60 and message.get("t") != "stop":
            line.send("error", id=_short(message.get("id")), text="That's too much at once. Wait a minute.")
            return
        line.times.append(now)
        does = HEARS.get(message.get("t"))
        if not does:
            line.send("error", id=_short(message.get("id")), text="I can't do that from the phone yet.")
            return
        needs, do = does
        if needs and not phones.may(line.phone, needs):
            line.send("error", id=_short(message.get("id")), text="This phone may not do that. You can allow it at the PC, in /settings under Phone.")
            return
        do(self, line, message)

    # ---- you ask something ----------------------------------------------------------------------

    def _ask(self, line: Line, message: dict) -> None:
        """The bar does it like what you type there. at: when you pressed Send, in the PC's time."""
        ask, text, at = message.get("id"), message.get("text"), message.get("at")
        if not (isinstance(ask, str) and 0 < len(ask) <= 64 and isinstance(text, str) and 0 < len(text.strip()) <= LONGEST_ASK
                and type(at) in (int, float)):
            line.send("error", id=_short(ask), text="I couldn't read that.")
            return
        now = time.time()
        with self.lock:
            if (line.phone, ask) in self.heard:  # sent twice: it runs once, and the answer comes again if there is one
                for what in self.said.get(line.phone, ()):
                    if what["id"] == ask:
                        line.send("said", **what)
                return
            if not (now - OLDEST <= at <= now + OLDEST) or at < self.since:
                line.send("error", id=ask, text="That came too late, so I did nothing. Send it again if you still want it.")
                return
            self.heard[line.phone, ask] = None
            if len(self.heard) > 5000:
                self.heard.popitem(last=False)
        self._note(line, "asked for something")
        self.post("phone_ask", line.phone, ask, text.strip(), at)

    def _stop(self, line: Line, message: dict) -> None:
        """Right here, without waiting for the bar."""
        run, _, number = str(message.get("job")).partition("-")
        if run == self.run and number.isdecimal() and len(number) < 10 and self.cancel(int(number)):
            self._note(line, "pressed STOP")
        else:
            line.send("error", id="", text="That job is over already.")

    @staticmethod
    def _note(line: Line, what: str) -> None:
        phones.note(phones.known().get(line.phone, {}).get("name", ""), what)

    def still(self, phone: str, at: float) -> bool:
        """Whether that may still start, now that it's its turn: the PC may have been asleep."""
        return not self.refuses_line(phone) and phones.may(phone, "ask") and time.time() - at <= OLDEST

    def began(self, phone: str, ask: str, tasks: list) -> None:
        """These came from that. On the bar's thread, like finished() and look(), so nothing is ever too early."""
        self.theirs = {t.id: self.theirs[t.id] for t in self.tasks() if t.id in self.theirs}  # the runner forgets old ones too
        self.theirs.update({t.id: (phone, ask) for t in tasks})

    def finished(self, task) -> tuple[str, str] | None:
        """Tells the phone that asked, and returns (phone, ask) if one did."""
        asker = self.theirs.get(task.id)
        if asker:
            self.answer(*asker, task.reply or ("Cancelled." if task.status == "cancelled" else ""), f"{self.run}-{task.id}")
        return asker

    def answer(self, phone: str, ask: str, text: str, job: str = "") -> None:
        """Only to the phone that asked. It's kept for when that one is away, until Toby ends."""
        if not text or self.refuses_line(phone):
            return
        what = {"id": ask, "who": "toby", "text": text if len(text) <= LONGEST_ANSWER else text[:LONGEST_ANSWER] + " … The rest is on the PC.",
                "job": job}
        with self.lock:
            self.said.setdefault(phone, deque(maxlen=KEPT)).append(what)
            for line in self.lines:
                if line.phone == phone and phones.may(phone, "ask"):
                    line.send("said", **what)

    # ---- your say, at the PC -----------------------------------------------------------------

    def remove(self, phone: str) -> None:
        """Its lines close at once, whatever happens to the file and the key after that."""
        name = phones.known().get(phone, {}).get("name", "")
        try:
            phones.remove(phone)
            phones.note(name, "was removed")
        finally:
            with self.lock:
                self._hang_up([x for x in self.lines if x.phone == phone])
                self.said.pop(phone, None)

    def allow(self, phone: str, what: str, on: bool) -> None:
        phones.allow(phone, what, on)
        phone_now = phones.known().get(phone, {})
        phones.note(phone_now.get("name", ""), f"may {'' if on else 'not '}{phones.MAY[what]}{'' if on else ' any more'}")
        with self.lock:
            mine = [x for x in self.lines if x.phone == phone]
        for line in mine:
            self._welcome(line)

    def here(self, phone: str) -> bool:
        with self.lock:
            return any(x.phone == phone and not x.gone for x in self.lines)

    def _ping(self, line: Line, message: dict) -> None:
        line.send("pong", now=time.time())

    def tell(self, needs: str, t: str, **what) -> None:
        """To every phone that may see it."""
        with self.lock:
            lines = [x for x in self.lines if not x.gone]
        for line in lines:
            if not needs or phones.may(line.phone, needs):
                line.send(t, **what)

    def look(self) -> None:
        """Every second, and when something happened: what changed goes to the phones. On the bar's thread, so it only looks."""
        if quiet() != self.hushed:
            self.hushed = not self.hushed
            threading.Thread(target=self._hush, daemon=True, name="toby-phone-hush").start()
        with self.lock:
            if not self.lines:
                return
            if quiet():
                self._hang_up(list(self.lines))
                return
            now, jobs = self._now(), self._jobs()
            if now != self.state:
                self.state = now
                self.tell("", "state", **now, now=time.time())
            for job, what in jobs.items():
                if self.told.get(job) != what:
                    self.tell("jobs", "job", id=job, **what)
            self.told = jobs


HEARS = {"ping": ("", Door._ping), "ask": ("ask", Door._ask), "stop": ("ask", Door._stop)}  # {what the phone says: (what it needs, what does it)}


def quiet() -> bool:
    """You're off the record, or in private mode: then nothing comes in from a phone and nothing goes out."""
    return chat.off_record() or bool(private_mode and private_mode.on())


def _short(value: object) -> str:
    return value[:64] if isinstance(value, str) else ""


def _locked() -> bool:
    try:
        return winapi.locked()
    except OSError:
        return False
