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

from . import chat, details, ears, lock, ngrok, phone_files, phones, private, push, tools, winapi

log = logging.getLogger("toby.phone")
logging.getLogger("websockets").setLevel(logging.CRITICAL)  # its log quotes what strangers send

BIGGEST = 1024 * 1024  # bytes in one frame
TRIES, TRY_SECONDS = 5, 600  # so many wrong ones in that time, and no new phone comes in for that time; yours still do
GREET_SECONDS = 10  # to say who you are
LINE_SECONDS = 1800  # then the phone connects again, with fresh keys
LINES = 3  # per phone
STRANGERS = 10  # lines that haven't shown their key yet; the oldest makes room
ENDED = 10  # jobs that are over, for a phone that comes back
LONGEST = 300  # characters of a job's title and step
LONGEST_ASK, LONGEST_ANSWER = 4000, 20_000
OLDEST = 60  # seconds between Send on the phone and the start here
KEPT = 20  # answers for a phone that is away
A_MINUTE = 60  # messages from one phone
INVITE_SECONDS = 300  # a QR code works that long, and once
ASK_SECONDS = 120  # for your yes at the PC
LONGEST_TALK = 60  # seconds
PART = 600_000  # bytes of sound or of a file in one frame
ARRIVE = 60  # seconds for the phone to say that it has the file
LONG_JOB, UNSEEN = 20, 20  # seconds: a phone that is here gets a notification only for a longer job, or a question that waits longer
AWAY = 120  # seconds without a key at the PC: then your phones hear of a long job you started here
LATE = "That came too late, so I did nothing. Send it again if you still want it."


class Wrong(Exception):
    """Not one of your phones."""


class Line:
    """One phone that is connected."""

    def __init__(self, ws, key: lock.Lock, phone: str):
        self.ws, self.key, self.phone, self.gone = ws, key, phone, False
        self.first: dict = {}  # the message it showed its key with
        self.check = ""  # the digits a new phone shows
        self.talk: tuple[str, int, bytearray | None] = "", 0, None  # (id, parts so far, the sound) while you talk; None: it was refused
        self.file: dict | None = None  # the one it is sending: {"id", "name", "size", "data": None until it may, "answer", "timer"}
        self.out: queue.Queue = queue.Queue(maxsize=500)
        self.times: deque = deque(maxlen=A_MINUTE)

    def read(self, seconds: float) -> dict:
        raw = self.key.open(self.ws.recv(timeout=max(0.0, seconds)))
        try:
            message = json.loads(raw)
        except (ValueError, RecursionError):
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
                self.ws.send(self.key.seal(json.dumps(message).encode()))  # plain ASCII: half a smiley in a window's title can't break it
        except (ConnectionClosed, OSError):
            pass

    def close(self) -> None:
        """From any thread. Nothing it still sends counts from here on."""
        self.gone = True
        threading.Thread(target=self.ws.close, daemon=True, name="toby-phone-close").start()  # it can take a moment


class Door:
    """post(*message): puts it in the bar's inbox. tasks(): the jobs, oldest first. cancel(job's number): False if it's over.
    waiting(): the bar's questions that nobody answered yet. hear(wav): what was said in it, or an EarsError."""

    def __init__(self, post, tasks=lambda: [], cancel=lambda number: False, waiting=lambda: [], hear=lambda wav: "", cfg=None):
        self.post, self.tasks, self.cancel, self.waiting, self.hear, self.cfg = post, tasks, cancel, waiting, hear, cfg or {}
        self.voice = None  # Toby's own (voice.py), when there is one
        self.muted = False  # at the PC
        self.lock = threading.RLock()  # the bar's thread takes it too, so never do anything slow while you have it
        self.turning = threading.Lock()  # opening or closing, one after the other
        self.lines: list[Line] = []
        self.strangers: list = []  # connections that haven't shown their key yet, oldest first
        self.wrong: list[float] = []  # when
        self.shut = 0.0  # until then no new phone
        self.server = None
        self.road = ngrok.Road(lambda: post("phone_road"))
        self.invited: tuple[str, bytes, float] | None = None  # (id, key, until) of the QR code on the screen
        self.hushed = False  # closed because you're off the record
        self.run = secrets.token_hex(2)  # job 3 of today isn't job 3 of yesterday
        self.state: dict = {}  # what the phones were told last
        self.told: dict[str, dict] = {}  # the same, by job
        self.since = time.time()  # what was sent before Toby started isn't done now
        self.heard: OrderedDict[tuple[str, str], bool] = OrderedDict()  # (phone, id) of what they asked, each runs once: say the answer there?
        self.turns: dict[str, int] = {}  # phone: moves on when he has to be silent there
        self.hearing: set[str] = set()  # phones whose words are being understood now
        self.theirs: dict[int, tuple[str, str]] = {}  # task: (the phone that asked, the id it gave that)
        self.questions: dict[str, tuple[dict, str, str, dict]] = {}  # what the phones' own jobs ask now: (the bar's question, _card())
        self.pushed: set[str] = set()  # questions that a notification went out for
        self.took: OrderedDict[tuple[str, str], str] = OrderedDict()  # (phone, id) of the files it sent: the name each has here
        self.arrived: dict[str, threading.Event] = {}  # files on their way to a phone
        self.said: dict[str, deque] = {}  # phone: Toby's last answers, for when it comes back

    # ---- open and closed -------------------------------------------------------------

    def open(self) -> int:
        """Returns the port."""
        with self.turning:
            if not self.server:
                server = serve(self._come_in, "127.0.0.1", 0, max_size=BIGGEST, compression=None, close_timeout=2,
                               open_timeout=GREET_SECONDS, server_header=None)
                threading.Thread(target=server.serve_forever, daemon=True, name="toby-door").start()
                self.server, phone_files.door = server, self
            port = self.server.socket.getsockname()[1]
            self.hushed = quiet()
            if not self.hushed:
                self.road.start(port)
            return port

    def close(self) -> None:
        with self.turning:
            with self.lock:
                server, self.server, phone_files.door = self.server, None, None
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
        """Off, or off the record."""
        return not self.server or quiet()

    def _guessed(self) -> None:
        """Somebody tried a wrong key. Your phones don't notice when it was one too many: a stranger mustn't lock you out."""
        now = time.monotonic()
        with self.lock:
            if now < self.shut:
                return
            self.wrong = [at for at in self.wrong if now - at < TRY_SECONDS] + [now]
            if len(self.wrong) < TRIES:
                return
            self.wrong, self.shut = [], now + TRY_SECONDS
        phones.note("Somebody", f"tried {TRIES} wrong keys, so no new phone gets in for {TRY_SECONDS // 60} minutes")

    # ---- one line, from its first byte to its last -------------------------------------

    def _come_in(self, ws) -> None:
        """Whoever isn't let in only sees the line close, whatever the reason."""
        with self.lock:
            self.strangers.append(ws)
            if len(self.strangers) > STRANGERS:  # they may be from someone who wants to keep you out, so they go, not you
                threading.Thread(target=self.strangers.pop(0).close, daemon=True, name="toby-phone-close").start()
        line = None
        try:
            line = self._greet(ws)
        except Wrong:
            self._guessed()
            log.info("a line without the right key was refused")
        except (ConnectionClosed, TimeoutError, OSError):
            pass  # it left again, or said nothing: that's no guess
        except tools.ToolError:
            log.warning("couldn't get to a phone's key in Windows Credential Manager")
        finally:
            self._known(ws)
        if line:
            self._stay(line)

    def _known(self, ws) -> None:
        with self.lock:
            self.strangers = [x for x in self.strangers if x is not ws]

    def _greet(self, ws) -> Line | None:
        if self.refuses():
            return None
        try:
            hello = self._first(ws, str)
            if len(hello) > 1000:
                raise Wrong
            hello = json.loads(hello)
            kind, who, phone_n = hello["kind"], hello["id"], lock.from_text(hello["n"])
            if hello["v"] != 1 or kind not in ("pair", "phone") or not isinstance(who, str):
                raise Wrong
        except (ValueError, KeyError, TypeError, RecursionError, lock.Broken):
            raise Wrong from None
        pc_n = secrets.token_bytes(lock.SIZE)
        ws.send(json.dumps({"v": 1, "n": lock.to_text(pc_n)}))
        key = self._key(kind, who) or secrets.token_bytes(lock.SIZE)  # a stranger gets the same answers, and nothing opens
        line = Line(ws, lock.Lock(key, phone_n, pc_n), who)
        line.check = lock.check(key, phone_n, pc_n)
        try:
            first = line.key.open(self._first(ws, bytes))
            line.first = json.loads(first)
            if not isinstance(line.first, dict):
                raise Wrong
        except (lock.Broken, ValueError, RecursionError):
            raise Wrong from None
        self._known(ws)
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
            invited = self.invited if time.monotonic() >= self.shut else None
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

        self.post("phone_new", name, line.check, answer)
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
            self._drop_file(line)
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

            for _, phone, t, what in self.questions.values():
                if phone == line.phone and phones.may(phone, "ask"):
                    line.send(t, **what)

    def _now(self) -> dict:
        return {"busy": any(t.active for t in self.tasks()), "locked": _locked()}

    def _shown(self) -> list:
        """Nothing of what you said off the record."""
        return [t for t in self.tasks() if not t.secret and t.text != chat.HIDDEN and not getattr(t, "private", False)]

    def _jobs(self) -> dict[str, dict]:
        """What is going on, and what ended last."""
        shown = self._shown()
        ended = [t for t in shown if not t.active][-ENDED:]
        return {f"{self.run}-{t.id}": {"title": t.text[:LONGEST], "step": t.last_step[:LONGEST], "status": t.status}
                for t in shown if t.active or t in ended}

    def _heard(self, line: Line, message: dict) -> None:
        now = time.monotonic()
        if len(line.times) == A_MINUTE and now - line.times[0] < 60 and message.get("t") not in ("stop", "part"):
            line.send("error", id=_short(message.get("id")), text="That's too much at once. Wait a minute.")
            return
        if message.get("t") != "part":  # a file has many; _part() only takes those of a file it said yes to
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
        if not (_is_id(ask) and isinstance(text, str) and 0 < len(text.strip()) <= LONGEST_ASK and type(at) in (int, float)):
            line.send("error", id=_short(ask), text="I couldn't read that.")
        elif self._is_new(line, ask, at, message.get("sound")):
            self._note(line, "asked for something")
            self.post("phone_ask", line.phone, ask, text.encode("utf-8", "replace").decode().strip(), at)

    def _is_new(self, line: Line, ask: str, at: float, sound: object) -> bool:
        """Whether that may run. Sent twice, it runs once, and the answer comes again if there is one."""
        now = time.time()
        with self.lock:
            if (line.phone, ask) in self.heard:
                for what in self.said.get(line.phone, ()):
                    if what["id"] == ask:
                        line.send("said", **what)
                return False
            if not (now - OLDEST <= at <= now + OLDEST) or at < self.since:
                line.send("error", id=ask, text=LATE)
                return False
            self.heard[line.phone, ask] = sound is True
            self._quieten(line.phone)
            if len(self.heard) > 5000:
                self.heard.popitem(last=False)
        return True

    def _voice(self, line: Line, message: dict) -> None:
        """You talk there. It comes in parts, and is only ever in memory."""
        ask, i, last, at = (message.get(k) for k in ("id", "i", "last", "at"))
        if i == 0:
            self._quieten(line.phone)  # he doesn't talk over you
            line.talk = _short(ask), 0, bytearray()
        whose, parts, sound = line.talk
        if ask == whose and sound is None:  # the rest of one I said no to
            return
        line.talk = _short(ask), 0, None
        try:
            data = base64.urlsafe_b64decode(message["data"] + "==")
        except (KeyError, TypeError, ValueError):
            data = None
        problem = ""
        if not _is_id(ask) or ask != whose or type(i) is not int or i != parts or data is None or type(last) is not bool \
                or last and type(at) not in (int, float):
            problem = "I couldn't read that."
        elif len(sound) + len(data) > LONGEST_TALK * ears.RATE * 2:
            problem = "That's more than a minute. Say it in two parts."
        elif not last:
            line.talk = whose, parts + 1, sound + data
            return
        elif len(sound := sound + data) < ears.MIN_SECONDS * ears.RATE * 2:
            problem = "That was too short. Hold the button while you talk."
        elif line.phone in self.hearing and (line.phone, ask) not in self.heard:
            problem = "I'm still on what you said before. Say that again in a moment."
        if problem:
            line.send("error", id=_short(ask), text=problem)
        elif self._is_new(line, ask, at, message.get("sound")):
            self._note(line, "asked for something")
            self.hearing.add(line.phone)
            threading.Thread(target=self._understand, args=(line.phone, ask, ears.to_wav(bytes(sound[:len(sound) // 2 * 2])), at), daemon=True,
                             name="toby-phone-ears").start()

    def _understand(self, phone: str, ask: str, wav: bytes, at: float) -> None:
        try:
            text = self.hear(wav)
            problem = "" if text else "I didn't catch that. Try again?"
        except ears.EarsError as exc:
            problem = str(exc)
        except Exception:
            log.exception("couldn't understand what was said on a phone")
            problem = "Something broke while listening. The PC's log says why."
        finally:
            self.hearing.discard(phone)
        if self.refuses_line(phone):
            return
        if not problem:
            self._say(phone, id=ask, who="you", text=text, job="")
            problem = "" if self.still(phone, at) else LATE
        if problem:
            self._to(phone, "error", id=ask, text=problem)
        else:
            self.post("phone_ask", phone, ask, text, at, True)

    def _stop(self, line: Line, message: dict) -> None:
        """Right here, without waiting for the bar."""
        if message.get("voice") is True:  # only his voice, there; the job goes on
            self._quieten(line.phone)
            return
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
        self._notify_done(task, asker[0] if asker else "")
        return asker

    def answer(self, phone: str, ask: str, text: str, job: str = "") -> None:
        """Only to the phone that asked. It's kept for when that one is away, until Toby ends."""
        if not text or self.refuses_line(phone):
            return
        self._say(phone, id=ask, who="toby", job=job,
                  text=text if len(text) <= LONGEST_ANSWER else text[:LONGEST_ANSWER] + " … The rest is on the PC.")

        if self.heard.get((phone, ask)):
            self._aloud(phone, ask, text)

    def _quieten(self, phone: str) -> None:
        with self.lock:
            self.turns[phone] = self.turns.get(phone, 0) + 1

    def _aloud(self, phone: str, ask: str, text: str) -> None:
        """In his own voice, on that phone only, while it's here. It isn't kept for later."""
        turn = self.turns.get(phone, 0)

        def going() -> bool:
            return turn == self.turns.get(phone, 0) and not self.refuses_line(phone) and phones.may(phone, "ask")

        def give(sound: bytes, rate: int, last: bool) -> None:
            with self.lock:  # only the newest line: an older one is another tab, or dead
                line = next((x for x in reversed(self.lines) if x.phone == phone and not x.gone), None)
                for at in range(0, len(sound) or 1, PART) if line and going() else ():
                    line.send("voice", id=ask, rate=rate, data=lock.to_text(sound[at:at + PART]), last=last and at + PART >= len(sound))

        self.voice.make(text, going, give) if self.voice else give(b"", 0, True)

    def _say(self, phone: str, **what) -> None:
        with self.lock:
            self.said.setdefault(phone, deque(maxlen=KEPT)).append(what)
            for line in self.lines:
                if line.phone == phone and phones.may(phone, "ask"):
                    line.send("said", **what)

    # ---- while the page is closed (push.py) --------------------------------------------------------

    def _notify_done(self, task, phone: str) -> None:
        """phone: the one that asked. For a job from the PC, all that may see jobs, when you left it."""
        if self.refuses() or task.status == "cancelled" or task.secret or task.private or task.work:
            return
        long = time.time() - (task.started or task.created) >= LONG_JOB
        if phone:
            if long or not self.here(phone):
                push.tell(phone, "done")
        elif long and (_locked() or winapi.idle_seconds() >= AWAY):
            for phone in phones.known():
                if phones.may(phone, "jobs"):
                    push.tell(phone, "done")

    def _notify_questions(self) -> None:
        self.pushed &= set(self.questions)
        for q, (entry, phone, *_) in self.questions.items():
            if q not in self.pushed and not self.refuses() and (not self.here(phone) or time.time() - entry["asked"] >= UNSEEN):
                self.pushed.add(q)
                push.tell(phone, "yes")

    def _push(self, line: Line, message: dict) -> None:
        """Without more: what the page needs to switch them on. With where they go: on. on: false: off."""
        try:
            if message.get("on") is False:
                push.drop(line.phone)
                self._note(line, "switched notifications off")
            elif "endpoint" in message:
                if not push.add(line.phone, *(message.get(k) for k in ("endpoint", "p256dh", "auth"))):
                    line.send("error", id="push", text="I don't know that push service, so notifications stay off.")
                    return
                self._note(line, "switched notifications on")
            line.send("push", key=push.public_key(), on=bool(phones.known().get(line.phone, {}).get("push")))
        except tools.ToolError as exc:
            line.send("error", id="push", text=f"{exc}.")

    # ---- files, from there and to there (phone_files.py) ----------------------------------------------

    def _file(self, line: Line, message: dict) -> None:
        """It wants to send one, or it has the one I sent."""
        file, name, size = (message.get(k) for k in ("id", "name", "size"))
        if message.get("got") is True:
            if arrived := self.arrived.get(_short(file)):
                arrived.set()
            return
        if not (_is_id(file) and isinstance(name, str) and type(size) is int):
            line.send("error", id=_short(file), text="I couldn't read that.")
            return
        if saved := self.took.get((line.phone, file)):  # the line broke before it heard so
            line.send("file", id=file, saved=saved)
            return
        self._drop_file(line)
        try:
            name = phone_files.safe_name(name)
            if not 0 < size <= phone_files.BIGGEST:
                raise tools.ToolError(f"{name} is {'over 25 MB, too big for me' if size > 0 else 'empty'}.")
        except tools.ToolError as exc:
            line.send("error", id=file, text=str(exc))
            return
        line.file = coming = {"id": file, "name": name, "size": size, "data": None}
        phone = phones.known().get(line.phone, {})

        def answer(yes: bool) -> None:
            with self.lock:
                if line.file is not coming or coming["data"] is not None:  # answered, or it left meanwhile
                    return
                if yes:
                    coming["data"] = bytearray()
                else:
                    line.file = None
            if "timer" in coming:
                coming["timer"].cancel()
            if not yes:
                line.send("error", id=file, text="Your PC said no.")
                return
            if not phone.get("sends"):
                phones.change(line.phone, sends=True)
                self.did(line.phone, "may send files")
            line.send("file", id=file, ready=True)

        if phone.get("sends"):
            answer(True)
            return

        def late() -> None:
            answer(False)
            self.post("phone_gone", answer)

        coming.update(answer=answer, timer=threading.Timer(ASK_SECONDS, late))
        coming["timer"].daemon = True
        coming["timer"].start()
        self.post("phone_file", phone.get("name", ""), name, phone_files.size(size), answer)

    def _drop_file(self, line: Line) -> None:
        with self.lock:
            file, line.file = line.file, None
        if file and "timer" in file:
            file["timer"].cancel()
            self.post("phone_gone", file["answer"])

    def _part(self, line: Line, message: dict) -> None:
        file = line.file
        if not file or message.get("id") != file["id"]:  # the rest of one I said no to
            return
        try:
            data = base64.urlsafe_b64decode(message["data"] + "==")
        except (KeyError, TypeError, ValueError):
            data = b""
        if file["data"] is None or not data or message.get("i") != file.setdefault("i", 0) or len(file["data"]) + len(data) > file["size"]:
            self._drop_file(line)
            line.send("error", id=file["id"], text="That file got mixed up on the way, so I didn't keep it. Send it again.")
            return
        file["i"] += 1
        file["data"] += data
        if len(file["data"]) < file["size"]:
            return
        line.file = None
        try:
            saved = phone_files.save(file["name"], bytes(file["data"]), phones.known().get(line.phone, {}).get("name", "your phone"))
        except tools.ToolError as exc:
            line.send("error", id=file["id"], text=str(exc))
            return
        self.took[line.phone, file["id"]] = saved.name
        if len(self.took) > 500:
            self.took.popitem(last=False)
        self._note(line, "sent a file")
        line.send("file", id=file["id"], saved=saved.name)

    def asker(self, task) -> str:
        """The phone that asked for this. "" if none did."""
        end = time.monotonic() + 2  # the bar says so right after it started the task
        while task.afar and task.id not in self.theirs and time.monotonic() < end:
            time.sleep(0.05)
        return self.theirs.get(task.id, ("", ""))[0]

    def give(self, task, name: str, data: bytes) -> str:
        """A file for the phone that asked, on the task's own thread. Returns why it didn't get there, or "" when the phone has all of it."""
        phone, ask = self.theirs.get(task.id, ("", ""))
        with self.lock:
            line = next((x for x in reversed(self.lines) if x.phone == phone and not x.gone), None)
        if not line or not phones.may(phone, "files"):
            return "that phone isn't connected now, so I sent nothing. The user can ask again when the page is open there"
        file = secrets.token_hex(8)
        arrived = self.arrived[file] = threading.Event()

        def over() -> bool:
            return arrived.is_set() or task.cancelled.is_set() or line.gone or self.refuses_line(phone) or not phones.may(phone, "files")

        try:
            line.send("file", id=file, ask=ask, name=name, size=len(data))
            for i, at in enumerate(range(0, len(data), PART)):
                while line.out.qsize() > 2 and not over():  # so that answers and STOP don't wait behind all of it
                    time.sleep(0.05)
                if over():
                    break
                line.send("part", id=file, i=i, data=lock.to_text(data[at:at + PART]))
            end = time.monotonic() + ARRIVE
            while not over() and time.monotonic() < end:
                arrived.wait(0.1)
                if line.out.qsize():
                    end = time.monotonic() + ARRIVE
        finally:
            del self.arrived[file]
        if arrived.is_set():
            self.did(phone, "got a file")
            return ""
        line.send("error", id=file, text="That file didn't come through. Ask again.")
        return "it was stopped halfway, so the phone doesn't have it" if task.cancelled.is_set() else \
            "the phone didn't say that it has all of the file, so it probably doesn't. The user can ask again when the page is open there"

    # ---- Toby asks you -------------------------------------------------------------------------

    def _look_at_questions(self) -> None:
        """Only those of what this phone asked itself. The bar shows each of them too, and the first answer counts."""
        waiting = [e for e in self.waiting() if (task := e.get("of")) and task.id in self.theirs and not task.cancelled.is_set()
                   and (e.get("shown") or "early" not in e)]
        now = {q: card for q, card in self.questions.items() if any(card[0] is e for e in waiting)}
        new = {(q := secrets.token_hex(8)): (e, *self._card(q, e)) for e in waiting if not any(card[0] is e for card in now.values())}
        gone, self.questions = [q for q in self.questions if q not in now], {**now, **new}
        for q in gone:
            self.tell("ask", "question_gone", q=q)
        for _, phone, t, what in new.values():
            self._to(phone, t, **what)
        self._notify_questions()

    def _to(self, phone: str, t: str, **what) -> None:
        with self.lock:
            for line in self.lines:
                if line.phone == phone and phones.may(phone, "ask"):
                    line.send(t, **what)

    def _card(self, q: str, entry: dict) -> tuple[str, str, dict]:
        """(phone, kind, what): all of it, as on the bar, or that only a yes at the PC counts."""
        phone, ask = self.theirs[entry["of"].id]
        text = "\n".join(f"{label}: {value}" for label, value in details.of(entry))
        if at_pc(entry) or len(entry["question"]) + len(text) > LONGEST_ANSWER:
            return phone, "error", {"id": ask, "text": "I need your yes at the PC for that."}
        return phone, "question", {"q": q, "title": entry["question"], "text": text, "to": str((entry.get("args") or {}).get("to") or "")}

    def _decide(self, line: Line, message: dict) -> None:
        q, yes = message.get("q"), message.get("yes")
        if isinstance(q, str) and type(yes) is bool:
            self.post("phone_answer", line.phone, q, yes)
        else:
            line.send("error", id="", text="I couldn't read that.")

    def question(self, phone: str, q: str) -> dict | None:
        """The bar's question, if this phone may answer it now. On the bar's thread."""
        entry, to, kind, _ = self.questions.get(q, ({}, "", "", {}))
        task = entry.get("of")
        fine = kind == "question" and to == phone and not self.refuses_line(phone) and phones.may(phone, "ask")
        return entry if fine and task and not task.cancelled.is_set() and any(entry is e for e in self.waiting()) else None

    def decided(self, phone: str, yes: bool) -> None:
        self.did(phone, f"said {'yes' if yes else 'no'} to a question")

    # ---- the pages -------------------------------------------------------------------------------

    def _page(self, line: Line, message: dict) -> None:
        from . import phone_pages

        name = message.get("name")
        needs = phone_pages.needs(name)
        if not phones.may(line.phone, needs):
            line.send("error", id=_short(name), text=f"This phone may not {phones.MAY[needs]}. You can allow it at the PC, in /settings under Phone.")
            return
        threading.Thread(target=self._show, args=(line, name), daemon=True, name="toby-phone-page").start()  # it reads files

    def _show(self, line: Line, name: object) -> None:
        from . import phone_pages

        if not isinstance(name, str) or name not in phone_pages.PAGES:
            line.send("error", id=_short(name), text="I don't know that page.")
            return
        try:
            rows = phone_pages.rows(name, self.cfg, [t for t in self._shown() if not t.active], self.muted)
        except Exception:
            log.exception("couldn't make the page %s for a phone", name)
            line.send("error", id=name, text="I couldn't read that page. The PC's log says why.")
            return
        if not self.refuses_line(line.phone) and phones.may(line.phone, phone_pages.needs(name)):  # you may have said no meanwhile
            line.send("page", name=name, rows=rows)

    def page(self, phone: str, name: str) -> None:
        """This page is another now, because of what that phone did."""
        with self.lock:
            lines = [x for x in self.lines if x.phone == phone]
        for line in lines:
            threading.Thread(target=self._show, args=(line, name), daemon=True, name="toby-phone-page").start()

    def _do(self, line: Line, message: dict) -> None:
        what, skill, to = (_short(message.get(k)) for k in ("what", "skill", "to"))
        if what == "permission":
            self.post("phone_permission", line.phone, skill, to)
        elif what == "mute":
            self.post("phone_mute", line.phone)
        else:
            line.send("error", id="", text="I can't do that from the phone.")

    def did(self, phone: str, what: str) -> None:
        phones.note(phones.known().get(phone, {}).get("name", ""), what)

    def refuse(self, phone: str, text: str) -> None:
        self._to(phone, "error", id="", text=text)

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
        if what == "push" and not on:
            push.drop(phone)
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
                self._look_at_questions()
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
            self._look_at_questions()


HEARS = {"ping": ("", Door._ping), "ask": ("ask", Door._ask), "stop": ("ask", Door._stop),
         "answer": ("ask", Door._decide), "voice": ("ask", Door._voice),
         "page": ("", Door._page), "do": ("ask", Door._do), "file": ("files", Door._file), "part": ("files", Door._part),
         "push": ("push", Door._push)}  # {what the phone says: (what it needs, what does it)}


AT_PC = {"run_command", "coding_agents", "tell_claude", "open_path"}  # these need your yes at the PC, whoever asked


def at_pc(entry: dict) -> bool:
    """Whether a phone may not answer this one: it runs commands, code or a program (opening a file only asks then), sends a file with passwords, or loosens what Toby asks for (those name no skill)."""
    name, args = entry.get("tool", ""), entry.get("args") or {}
    if name not in tools.TOOLS or args.get("win") and tools.is_terminal(args["win"]):
        return True
    if name == "send_to_phone":
        return phone_files.for_secrets(args.get("file", ""))
    if name not in ("plan", "automation"):
        return name in AT_PC
    steps = args.get("calls") if name == "plan" else (args.get("rule") or {}).get("steps")
    # typing: where to isn't known yet, and it may be a terminal
    return not steps or any(s.get("tool") in AT_PC | {"type_into"} for s in steps)


def quiet() -> bool:
    """You're off the record, or in private mode: then nothing comes in from a phone and nothing goes out."""
    return chat.off_record() or private.on()


def _is_id(value: object) -> bool:
    return isinstance(value, str) and 0 < len(value) <= 64


def _short(value: object) -> str:
    return value[:64] if isinstance(value, str) else ""


def _locked() -> bool:
    try:
        return winapi.locked()
    except OSError:
        return False
