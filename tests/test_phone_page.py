"""The page on your phone (phone/): its lock, and what it shows, against a pretend PC. Nothing here leaves this PC."""

import base64
import functools
import http.server
import json
import math
import os
import shutil
import struct
import subprocess
import threading
import time
from pathlib import Path

import pytest

HERE = Path(__file__).parent
PAGE = HERE.parent / "phone"
EXAMPLE = json.loads((HERE / "phone_example.json").read_text("utf-8"))
RULES = {h["key"]: h["value"] for h in json.loads((PAGE / "vercel.json").read_text("utf-8"))["headers"][0]["headers"]}
DOOR = "wss://toby-test.ngrok-free.app/"
KEY, PAIR_KEY = bytes(range(32)), bytes(range(32, 64))


@pytest.fixture(scope="module")
def node():
    """What tests/phone_lock.mjs says. Module-wide, so it runs before conftest.py takes real programs away."""
    if not shutil.which("node"):
        pytest.skip("needs Node")
    return subprocess.run(["node", str(HERE / "phone_lock.mjs")], capture_output=True, text=True, timeout=60)


def test_the_lock_makes_and_opens_the_same_bytes_as_the_pc(node):
    assert node.returncode == 0, node.stderr
    digits = json.loads(node.stdout)["digits"]
    assert digits == EXAMPLE["check"]


def test_only_its_own_files_and_text_stays_text():
    index = (PAGE / "index.html").read_text("utf-8")
    policy = RULES["Content-Security-Policy"]
    assert policy.removesuffix("; frame-ancestors 'none'") in index
    assert "default-src 'none'" in policy and "script-src 'self';" in policy and "unsafe" not in policy and "http" not in policy
    kept = (PAGE / "sw.js").read_text("utf-8")
    for file in PAGE.iterdir():
        if file.suffix in (".js", ".html", ".css"):
            text = file.read_text("utf-8").replace("http://www.w3.org/2000/svg", "")
            for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function", "console.", "https://", "http://"):
                assert bad not in text, (file.name, bad)
        if file.name not in ("sw.js", "vercel.json", "index.html"):
            assert f"'{file.name}'" in kept, file.name  # it opens without internet


# ---- the page in a real browser without a window, against a pretend PC ----

def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def code(door: str = DOOR, key: bytes = PAIR_KEY) -> str:
    return b64(json.dumps({"v": 1, "door": door, "id": "invite", "key": b64(key)}).encode())


class PC:
    """Toby's side of the line, as docs/learn/phone.md says it, with made-up answers."""

    def __init__(self, mode="on"):
        self.mode, self.got, self.lines, self.can = mode, [], 0, ["jobs", "ask"]
        self.jobs, self.questions, self.said, self.ws, self.digits, self.pages = [], [], [], None, "", {}

    def come_in(self, ws):
        self.lines += 1
        self.ws, self.lock = ws, None
        ws.on_message(self.read)

    def read(self, data):
        if self.lock is None:
            hello = json.loads(data)
            if self.mode == "shut":
                self.ws.close()
                return
            self.greet(hello)
            return
        message = json.loads(self.lock[0].decrypt(self.counts[0].to_bytes(12, "big"), data, None))
        self.counts[0] += 1
        if self.mode in ("removed", "used"):
            self.ws.close()
            return
        self.got.append(message)
        if message["t"] == "ping":
            if self.counts[0] == 1:
                self.say("state", busy=False, locked=False, now=time.time() + 100, can=self.can)
                for t, what in [("job", j) for j in self.jobs] + [("said", s) for s in self.said] + [("question", q) for q in self.questions]:
                    self.say(t, **what)
            self.say("pong", now=time.time() + 100)
        elif message["t"] == "page":
            if message["name"] in self.pages:
                self.say("page", name=message["name"], rows=self.pages[message["name"]])
            else:
                self.say("error", id=message["name"], text="This phone may not see log and memory. You can allow it at the PC, in /settings under Phone.")

    def greet(self, hello):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.hashes import SHA256
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF

        pair = hello["kind"] == "pair"
        assert hello["v"] == 1 and hello["id"] == ("invite" if pair else "phone-1")
        salt = base64.urlsafe_b64decode(hello["n"] + "=")
        pc_n = os.urandom(32)
        self.ws.send(json.dumps({"v": 1, "n": b64(pc_n)}))

        def derive(info: bytes, size: int = 32) -> bytes:
            return HKDF(SHA256(), size, salt + pc_n, info).derive(PAIR_KEY if pair else KEY)

        self.lock, self.counts = [AESGCM(derive(b"toby phone to pc")), AESGCM(derive(b"toby pc to phone"))], [0, 0]
        self.digits = f"{int.from_bytes(derive(b'toby check', 4), 'big') % 10000:04}"

    def say(self, t, **what):
        self.ws.send(self.lock[1].encrypt(self.counts[1].to_bytes(12, "big"), json.dumps({"t": t, **what}).encode(), None))
        self.counts[1] += 1

    def of(self, t):
        return [m for m in self.got if m["t"] == t]


class Site(http.server.SimpleHTTPRequestHandler):
    """phone/ as Vercel would serve it, on this PC only."""
    seen: list = []

    def end_headers(self):
        for key, value in RULES.items():
            if key != "Strict-Transport-Security":
                self.send_header(key, value)
        super().end_headers()

    def log_message(self, *args):
        self.seen.append(self.requestline + str(self.headers))


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 100  # the page and its offline copy load at the same time


@pytest.fixture(scope="module")
def site():
    server = Server(("127.0.0.1", 0), functools.partial(Site, directory=str(PAGE)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/"
    server.shutdown()


# whatever breaks, nothing leaves this PC: no name is ever looked up, or it goes to a proxy that isn't there
ALONE = {"chromium": {"args": ["--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"]},
         "webkit": {"proxy": {"server": "http://127.0.0.1:9", "bypass": "127.0.0.1"}}}


@pytest.fixture(scope="module", params=list(ALONE))
def browser(request):
    pytest.importorskip("cryptography")
    api = pytest.importorskip("playwright.sync_api")
    with api.sync_playwright() as p:
        try:
            engine = getattr(p, request.param).launch(**ALONE[request.param])
        except api.Error:
            pytest.skip(f"Playwright has no {request.param} here")
        yield engine
        engine.close()


# WebKit doesn't know that word, there is no internet in one test, and a page that is left stops loading sw.js
FINE = ("interactive-widget", "ERR_INTERNET_DISCONNECTED", "sw.js due to access control checks")
KNOWN = """([door, key]) => new Promise((ok, no) => {
  const o = indexedDB.open('toby', 1);
  o.onupgradeneeded = () => o.result.createObjectStore('kept');
  o.onsuccess = async () => {
    const k = await crypto.subtle.importKey('raw', new Uint8Array(key), 'HKDF', false, ['deriveKey', 'deriveBits']);
    const t = o.result.transaction('kept', 'readwrite'); t.objectStore('kept').put({door, id: 'phone-1', key: k}, 'pc');
    t.oncomplete = () => { o.result.close(); ok(); }; t.onerror = no;
  };
})"""


AWAY = """const Real = WebSocket; window.away = true; window.tries = 0;
window.WebSocket = function (door) {  // no way to the PC: it closes without ever having been open
  if (!away) return new Real(door);
  tries++; const ws = {send() { throw new Error('not open'); }, close() {}}; setTimeout(() => ws.onclose({wasClean: false})); return ws;
};"""


@pytest.fixture
def phone(browser, site):
    """phone(pc) opens the page as an iPhone 17 would show it. known: it was let in before. No error may come up."""
    opened, noise = [], []

    def start(pc, path="", known=True, **how):
        context = browser.new_context(**{"viewport": {"width": 402, "height": 874}, "has_touch": True, "reduced_motion": "reduce", **how})
        opened.append(context)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.on("console", lambda m: noise.append(m.text))
        page.on("pageerror", lambda e: noise.append(str(e)))
        page.route_web_socket("**", pc.come_in)
        page.add_init_script("delete Navigator.prototype.share; delete Navigator.prototype.canShare")  # never the share window of this PC
        if pc.mode == "away":
            page.add_init_script(AWAY)
        if known:
            page.goto(site)
            page.evaluate(KNOWN, [DOOR, list(KEY)])
        page.goto(site + path)
        return page

    yield start
    for context in opened:
        context.close()
    assert not [text for text in noise if not any(fine in text for fine in FINE)]


def until(page, true, seconds=8):
    end = time.monotonic() + seconds
    while not true():
        assert time.monotonic() < end, page.inner_text("body")
        page.wait_for_timeout(30)


def ready(page):
    until(page, lambda: page.evaluate("document.body.dataset.mode === 'chat' && !!can && !!fresh?.whole"))


def ask(page, text):
    page.fill("#text", text)
    page.press("#text", "Enter")


def test_nothing_leaves_this_pc(browser, site):
    other = Server(("127.0.0.2", 0), Site)  # stands for all other addresses
    threading.Thread(target=other.serve_forever, daemon=True).start()
    page = browser.new_page(bypass_csp=True)
    page.goto(site)
    try:
        assert page.evaluate("fetch('/').then(() => 'out', () => 'stays')") == "out"
        assert page.evaluate("url => fetch(url, {mode: 'no-cors'}).then(() => 'out', () => 'stays')", f"http://127.0.0.2:{other.server_port}/") == "stays"
    finally:
        page.close()
        other.shutdown()


def test_connect_with_the_code_and_the_same_four_digits(phone):
    pc = PC()
    Site.seen.clear()
    page = phone(pc, "#c=" + code(), known=False)
    page.wait_for_selector("#scan:enabled")
    assert "#" not in page.url and not pc.lines  # nothing before your tap
    page.click("#scan")
    until(page, lambda: page.is_visible("#digits"))
    assert page.inner_text("#digits > span:first-child") == pc.digits
    assert page.text_content("#digits .vh") == ", ".join(pc.digits)
    assert "It must show the same number" in page.inner_text("#scanned")
    assert [m["t"] for m in pc.got] == ["hello"]
    pc.say("paired", id="phone-1", key=b64(KEY))
    ready(page)
    assert "Your PC is on" in page.inner_text("#me")
    kept = page.evaluate("""() => store('readonly', s => s.get('pc')).then(async p => JSON.stringify([p.key.extractable, p,
        {...localStorage}, {...sessionStorage}, document.cookie, location.href, document.documentElement.outerHTML,
        ...await caches.keys().then(ks => Promise.all(ks.map(async k => (await (await caches.open(k)).keys()).map(r => r.url)))) ]))""")
    assert kept.startswith("[false,")
    for secret in (b64(KEY), b64(PAIR_KEY), code()):
        assert secret not in kept and not any(secret in request for request in Site.seen)
    page.reload()
    ready(page)


@pytest.mark.parametrize("mode, words", [("used", "This code was used already"), ("shut", "I'm in private mode"), ("away", "I can't reach your PC")])
def test_a_code_that_does_not_work(phone, mode, words):
    pc = PC(mode)
    page = phone(pc, "#c=" + code(), known=False)
    page.click("#scan")
    until(page, lambda: words in page.inner_text("#scanned"))
    page.wait_for_timeout(1200)
    assert (page.evaluate("tries") if mode == "away" else pc.lines) == 1 and page.is_hidden("#digits") and page.is_visible("#link")


def test_you_said_no_at_the_pc(phone):
    pc = PC()
    page = phone(pc, "#c=" + code(), known=False)
    page.click("#scan")
    until(page, lambda: pc.of("hello"))
    pc.say("error", id="", text="Your PC said no.")
    pc.ws.close()
    until(page, lambda: page.inner_text("#scanned") == "Your PC said no.")


def test_only_a_door_at_ngrok_and_a_whole_code(phone):
    page = phone(PC(), "#c=" + code("wss://example.com/"), known=False)
    until(page, lambda: "didn't come over whole" in page.inner_text("#scanned"))
    for bad in ("hello", code("ws://a.ngrok-free.app/"), code("wss://a.ngrok-free.app.example.com/"), code("wss://ngrok-free.app/"), code(key=b"short")):
        page.fill("#link", "page/#c=" + bad)
        page.click("#paste button")
        assert "isn't a code of mine" in page.inner_text("#scanned")


def test_ask_once_see_the_job_and_stop_it(phone):
    pc = PC()
    page = phone(pc)
    ready(page)
    page.fill("#text", "tidy my downloads")
    page.evaluate("$('dock').requestSubmit(); $('dock').requestSubmit(); $('send').click()")
    until(page, lambda: pc.of("ask"))
    page.wait_for_timeout(200)
    (sent,) = pc.of("ask")
    assert sent["text"] == "tidy my downloads" and abs(sent["at"] - time.time() - 100) < 5  # in the PC's time
    assert page.locator("#log .dots").count() == 1
    pc.say("job", id="r-1", title="tidy my downloads", step="Looking at 214 files", status="running")
    until(page, lambda: "Looking at 214 files" in page.inner_text("#log"))
    page.evaluate("const b = document.querySelector('#log .doing button'); b.click(); b.click()")
    until(page, lambda: pc.of("stop"))
    page.wait_for_timeout(200)
    assert pc.of("stop") == [{"t": "stop", "job": "r-1"}]
    pc.say("job", id="r-1", title="tidy my downloads", step="", status="cancelled")
    pc.say("said", id=sent["id"], who="toby", text="Cancelled. <img src=x onerror=alert(1)>", job="r-1")
    until(page, lambda: "Cancelled. <img" in page.inner_text("#log"))
    assert page.locator("#log img").count() == 0 and page.locator("#log .doing").count() == 0


def test_a_question_shows_everything_and_one_answer_counts(phone):
    pc = PC()
    page = phone(pc)
    ready(page)
    pc.say("question", q="q1", title="Send this message?", text="Message: " + "\n".join(f"line {n}" for n in range(80)), to="Sam")
    page.wait_for_selector(".card")
    text = page.inner_text(".card")
    assert "Sam" in text and "line 0" in text and "line 79" in text and "Needs your yes" in page.inner_text("#me")
    assert page.evaluate("(() => { const t = document.querySelector('.card .text'); return t.scrollHeight - t.clientHeight; })()") <= 1
    assert page.evaluate("document.activeElement.textContent") == "Send this message?"
    page.evaluate("document.querySelector('.card .two button:last-child').click()")  # it just came up under your finger
    page.wait_for_timeout(700)
    assert not pc.of("answer")
    page.evaluate("for (const b of document.querySelectorAll('.card .two button')) { b.click(); b.click(); }")
    until(page, lambda: pc.of("answer"))
    pc.say("question_gone", q="q1")
    until(page, lambda: "You said no." in page.inner_text(".card"))
    assert pc.of("answer") == [{"t": "answer", "q": "q1", "yes": False}]
    pc.say("question", q="q2", title="Delete 3 files?", text="", to="")
    until(page, lambda: page.locator(".card .two").count() == 1)
    assert page.locator(".card .two button").all_inner_texts() == ["No", "Yes"]
    pc.say("question_gone", q="q2")
    until(page, lambda: "it was answered at the PC, or it ran out" in page.inner_text("#log"))
    assert page.locator(".card .two").count() == 0
    until(page, lambda: "Your PC is on" in page.inner_text("#me"))


def test_a_broken_line_comes_back_and_nothing_goes_out_twice(phone):
    pc = PC()
    pc.questions = [dict(q="q1", title="Send it?", text="hi", to="Sam")]
    page = phone(pc)
    ready(page)
    ask(page, "pause the music")
    until(page, lambda: pc.of("ask"))
    pc.questions, pc.jobs = [], [dict(id="r-9", title="something else", step="Working", status="running")]
    pc.ws.close()
    until(page, lambda: pc.lines == 2)
    until(page, lambda: "I don't know if this arrived" in page.inner_text("#log"))
    ready(page)
    assert "This question is over" in page.inner_text(".card") and page.locator(".card .two").count() == 0
    page.wait_for_timeout(500)
    assert len(pc.of("ask")) == 1
    page.click("#menu")
    assert "something else" in page.inner_text("#busy")


@pytest.mark.parametrize("mode, title, more", [("away", "Your PC is off", "private mode"), ("shut", "I'm in private mode", "at the PC"),
                                              ("removed", "Your PC no longer knows this phone", "show a new code")])
def test_why_it_cannot_connect(phone, mode, title, more):
    pc = PC(mode)
    page = phone(pc)
    until(page, lambda: page.is_visible("#stop"))
    assert page.inner_text("#stopTitle") == title and more in page.inner_text("#stopText")
    page.wait_for_timeout(3000)
    many = (page.evaluate("tries") if mode == "away" else pc.lines) > 2
    assert many != (mode == "removed")  # every try with an old key counts as a wrong one at the PC
    if mode == "removed":
        page.click("#forget")
        page.wait_for_selector("#link")
        assert page.evaluate("store('readonly', s => s.get('pc'))") is None
    else:
        pc.mode = "on"
        page.evaluate("window.away = false; $('retry').click()")  # not click(): it may connect by itself first
        ready(page)
        assert page.is_hidden("#stop")


def test_without_a_line_nothing_is_sent_and_your_words_stay(phone):
    pc = PC()
    page = phone(pc)
    ready(page)
    page.fill("#text", "message Sam hello")
    page.evaluate("line = null; $('dock').requestSubmit()")
    assert page.input_value("#text") == "message Sam hello" and "I sent nothing" in page.inner_text("#log")
    page.evaluate("request('x'.repeat(4001))")
    assert "too long" in page.inner_text("#log") and not pc.of("ask")


def test_no_internet(phone, browser):
    if browser.browser_type.name == "webkit":
        pytest.skip("Playwright's WebKit can't open a page while it is offline")
    page = phone(PC())
    ready(page)
    until(page, lambda: page.evaluate("caches.open('toby-page').then(c => c.keys()).then(k => k.length > 12 && !!navigator.serviceWorker.controller)"))
    page.context.set_offline(True)
    page.reload()
    until(page, lambda: page.is_visible("#stop"))
    assert page.inner_text("#stopTitle") == "This phone has no internet"
    page.context.set_offline(False)
    ready(page)


def test_what_it_says_when_the_pc_refuses(phone):
    pc = PC()
    page = phone(pc)
    ready(page)
    ask(page, "run a command")
    until(page, lambda: pc.of("ask"))
    full = "That's too much at once. Wait a minute."
    pc.say("error", id=pc.of("ask")[0]["id"], text=full)
    until(page, lambda: full in page.inner_text("#log"))
    assert page.locator("#log .dots").count() == 0
    pc.say("state", busy=False, locked=True, now=time.time(), can=["jobs"])
    until(page, lambda: page.is_disabled("#text"))
    assert "You can see my jobs here" in page.inner_text("#log") and "Your PC is locked" in page.inner_text("#me")


@pytest.mark.parametrize("size", [(320, 568), (402, 874), (874, 402), (820, 1180), (1440, 900)])
def test_it_fits_every_size_also_with_big_text(phone, size):
    pc = PC()
    pc.jobs = [dict(id="r-1", title="a very long title " * 9, step="x" * 200, status="running")]
    pc.questions = [dict(q="q1", title="Send this message?", text="Message: " + "w" * 400, to="Sam")]
    look = {"viewport": {"width": size[0], "height": size[1]}, "color_scheme": "dark" if size[0] % 3 else "light"}
    page = phone(pc, **look)
    ready(page)
    wide = "Math.max(document.documentElement.scrollWidth - innerWidth, $('log').scrollWidth - $('log').clientWidth, $('side').scrollWidth - $('side').clientWidth)"
    for scale in ("16px", "32px"):
        page.evaluate("s => { document.documentElement.style.fontSize = s; }", scale)
        assert page.evaluate(wide) <= 0
        page.click("#menu")
        assert page.evaluate(wide) <= 0
        page.click("#shut")
    first = phone(PC(), known=False, **look)
    first.wait_for_selector("#paste button")
    first.evaluate("document.documentElement.style.fontSize = '32px'")
    first.locator("#paste button").scroll_into_view_if_needed()
    assert first.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0


def test_nothing_is_made_up(phone):
    """Without a PC there is only the way to connect one: no chat, no job and no page with examples."""
    pc = PC()
    page = phone(pc, "?demo", known=False)
    page.wait_for_selector("#first h2")
    assert not page.locator("#log li").count() and not page.locator("#busy li.running").count() and not pc.lines


# ---- the quick buttons and the pages (PH4) ----

def row(where, text, note="", **more):
    return {"in": where, "text": text, "note": note, **more}


def everything(now):
    """All nine pages, with rows as phone_pages.py on the PC makes them. now: in the PC's time."""
    return {
        "Jobs": [row("Watching", "the download to finish", since=now - 60), row("Kept up to date", "Trip plan", "the page example.com", last=0, on=True),
                 row("Automatic", "Every day at 9, tidy Downloads", on=False), row("Claude Code", "dark-mode", "finished, 2 commits")],
        "Schedule": [row("Timers and reminders", "Tea", ends=now + 255, total=600), row("Timers and reminders", "call Sam", ends=now + 5690, total=0),
                     row("Done since he started", "open notes", "done", when=now - 300)],
        "Permissions": [row("Looks things up, harmless", "Open app", skill="open_app", now="auto", can=["ask", "off"]),
                        row("Sensitive, never on its own", "Power", skill="power", now="ask", can=["off"])],
        "Memory": [row("Basics", "Likes tea", "2030-01-01", number=3), row("Earlier chats", "read my notes", "2030-01-02")],
        "Log": [row("Today", "Today I did 2 things for you."), row("What he did", "opening Spotify", "No need to ask", when=now - 60, how="undone")],
        "Skills": [row("Try one", "Spotify", "play lofi on Spotify"), row("Your window setups", "study", "Chrome and Notepad"), row("All skills", "Set timer", "sets a timer", skill="set_timer")],
        "Usage": [row("Tokens a day", f"2030-01-{n:02}", used=n * 1000) for n in range(1, 15)] + [row("Limits", "Toby's budget", "tokens", used=14000, most=140000), row("Limits", "Voice", "minutes", used=3, most=0)],
        "Connections": [row("Gmail", "Connected", on=True), row("Gmail", "Read your mail", on=True), row("Phones", "iPhone", last=now)],
        "Voice and brain": [row("Brain", "Who thinks", "Groq thinks.", now="Auto"), row("How he speaks", "Aloud at the PC", "on", on=True), row("Something new", "<b>x</b>", "a note")],
    }


def test_the_nine_pages_show_what_the_pc_says(phone):
    pc = PC()
    pc.can, pc.pages = ["jobs", "ask", "private"], everything(time.time() + 100)
    page = phone(pc)
    ready(page)
    seen = {}
    for name in pc.pages:
        page.click("#menu") if not page.evaluate("document.body.classList.contains('open')") else page.click("#back")
        page.click(f"#page .link button:has(b:text-is('{name}'))")
        until(page, lambda n=name: page.evaluate("n => !!sheets.get(n)?.rows", n))
        seen[name] = page.inner_text("#page")
        assert page.evaluate("$('side').scrollWidth - $('side').clientWidth") <= 0
    assert [m["name"] for m in pc.of("page")] == list(pc.pages)  # only the open one, once
    assert "the download to finish" in seen["Jobs"] and "Not yet" in seen["Jobs"] and "Paused" in seen["Jobs"]
    assert "4:1" in seen["Schedule"] and "Reminds you at" in seen["Schedule"] and "1 h 34 min" in seen["Schedule"]
    assert "Likes tea" in seen["Memory"] and "Undone" in seen["Log"] and "14K" in seen["Usage"] and "105K" in seen["Usage"] and "10%" in seen["Usage"]
    assert "Allowed" in seen["Connections"] and "<b>x</b>" in seen["Voice and brain"]


def test_only_stricter_from_the_phone(phone):
    pc = PC()
    pc.pages = everything(time.time() + 100)
    del pc.pages["Memory"]
    page = phone(pc)
    ready(page)
    page.click("#menu")
    page.evaluate("go('Permissions')")
    page.wait_for_selector(".skill")
    can = page.evaluate("[...document.querySelectorAll('.skill')].map(s => [...s.querySelectorAll('button')].filter(b => !b.disabled).map(b => b.textContent))")
    assert can == [["Ask", "Auto", "Off"], ["Ask", "Off"]]
    page.click(".skill button:text-is('Auto')")  # it's that already
    pc.pages["Permissions"][0].update(now="ask", can=["off"])
    page.click(".skill button:text-is('Ask')")
    until(page, lambda: pc.of("do"))
    assert pc.of("do") == [{"t": "do", "what": "permission", "skill": "open_app", "to": "ask"}]
    pc.say("page", name="Permissions", rows=pc.pages["Permissions"])
    until(page, lambda: page.is_disabled(".skill button:text-is('Auto')"))
    page.evaluate("go('Memory')")
    until(page, lambda: "may not see log and memory" in page.inner_text("#page"))
    assert "may not see" not in page.inner_text("#log")
    page.evaluate("go('Voice and brain')")
    page.click("#page button:text-is('Mute')")
    until(page, lambda: pc.of("do")[1:] == [{"t": "do", "what": "mute"}])


def test_the_quick_buttons_only_send_words(phone):
    pc = PC()
    page = phone(pc)
    ready(page)
    page.fill("#text", "a letter I'm writing")
    page.click("#menu")
    for name in ("Previous song", "Pause the music", "Play", "Next song", "Quieter", "Louder", "Mute: the sound", "Ask: how is my PC", "Lock: my PC"):
        page.locator(f'#page button[aria-label="{name}"], #page button:text-is("{name}")').first.click()
    until(page, lambda: len(pc.of("ask")) == 9)
    assert [m["text"] for m in pc.of("ask")] == ["previous song", "pause the music", "play", "next track", "make it quieter", "make it louder", "mute the sound",
                                                 "how is my pc?", "lock my pc"]
    pc.say("said", id=pc.of("ask")[-1]["id"], who="toby", text="Your PC is locked.", job="")
    until(page, lambda: "Your PC is locked." in page.inner_text("#toast"))
    pc.say("question", q="q1", title="Send it?", text="hi", to="Sam")
    page.click("text=Tap to see it in the chat")
    page.wait_for_selector(".card .two")
    page.evaluate("line = null; quick('play')")
    assert page.input_value("#text") == "a letter I'm writing" and len(pc.of("ask")) == 9


def test_words_for_the_memory_go_in_the_box_first(phone):
    pc = PC()
    pc.can, pc.pages = ["jobs", "ask", "private"], everything(time.time() + 100)
    page = phone(pc)
    ready(page)
    page.click("#menu")
    page.evaluate("go('Memory')")
    page.click('[aria-label="Fix: Likes tea"]')
    assert page.input_value("#text") == "fix memory 3: Likes tea" and not pc.of("ask")
    page.click("#menu")
    page.fill("#find", "forget")
    page.click("#hits button")
    page.click('[aria-label="Forget: Likes tea"]')
    assert page.input_value("#text") == "forget Likes tea" and not pc.of("ask")


def test_a_page_is_asked_for_again_and_keeps_your_place(phone):
    pc = PC()
    pc.pages = everything(time.time() + 100)
    page = phone(pc)
    ready(page)
    page.click("#menu")
    page.evaluate("go('Skills'); look(true)")
    page.wait_for_selector("#page .link button")
    page.evaluate("window.first = document.querySelector('#page .link button'); first.focus()")
    page.evaluate("sheets.get('Skills').at -= 10e3")
    until(page, lambda: len(pc.of("page")) == 2)
    page.wait_for_timeout(200)
    assert page.evaluate("document.activeElement === first")  # nothing changed, so nothing was replaced
    pc.pages["Skills"].append(row("All skills", "Something new"))
    page.evaluate("sheets.get('Skills').at -= 10e3")
    until(page, lambda: "Something new" in page.inner_text("#page"))
    assert page.evaluate("document.activeElement.textContent.startsWith('Spotify')")
    pc.ws.close()
    until(page, lambda: page.evaluate("sheets.size") == 0 or pc.lines == 2)


# ---- talking (PH3) ----

MIC = """window.tracks = [];
if (navigator.mediaDevices) navigator.mediaDevices.getUserMedia = async () => {  // a pretend microphone: a tone as loud as you say
  if (window.nomic) throw new DOMException('no', nomic);
  const c = new AudioContext(), tone = c.createOscillator(), to = c.createMediaStreamDestination(); window.gain = c.createGain();
  tone.frequency.value = 440; gain.gain.value = window.talking || 0; tone.connect(gain).connect(to); tone.start(); await c.resume();
  tracks.push(...to.stream.getTracks()); return to.stream;
};
window.say_it = on => { window.talking = on; if (window.gain) gain.gain.value = on; };"""


def with_mic(phone, pc):
    page = phone(pc)
    page.context.add_init_script(MIC)
    page.reload()
    ready(page)
    if not page.evaluate("talks"):
        assert page.is_hidden("#talk") and page.is_hidden("#call") and page.is_visible("#send")
        pytest.skip("Playwright's browser can't record here")
    return page


def heard_by(pc):
    """The last thing you said: its first message, its last one, and the sound."""
    parts = [m for m in pc.of("voice") if m["id"] == pc.of("voice")[-1]["id"]]
    assert [m["i"] for m in parts] == list(range(len(parts))) and [m["last"] for m in parts] == [False] * (len(parts) - 1) + [True]
    raw = b"".join(base64.urlsafe_b64decode(m["data"] + "==") for m in parts)
    return parts[-1], struct.unpack(f"<{len(raw) // 2}h", raw)


def tone(seconds, rate=24000):
    return b64(struct.pack(f"<{int(seconds * rate)}h", *(int(8000 * math.sin(n / 20)) for n in range(int(seconds * rate)))))


def hold(page, seconds):
    box = page.locator("#talk").bounding_box()
    page.mouse.move(box["x"] + 20, box["y"] + 20)
    page.mouse.down()
    until(page, lambda: page.evaluate("turn?.part") == "listening")
    page.wait_for_timeout(seconds * 1000)
    page.mouse.up()


def test_hold_talk_and_hear_him(phone):
    pc = PC()
    page = with_mic(phone, pc)
    page.evaluate("say_it(.3)")
    hold(page, 1.2)
    until(page, lambda: pc.of("voice"))
    last, heard = heard_by(pc)
    assert last["sound"] is True and abs(last["at"] - time.time() - 100) < 5
    seconds = len(heard) / 16000
    crossings = sum(a < 0 <= b for a, b in zip(heard, heard[1:], strict=False))
    assert .5 < seconds < 2.5 and abs(crossings / seconds - 440) < 60 and max(heard) > 5000  # the tone, at 16,000 a second
    assert page.evaluate("tracks.every(t => t.readyState === 'ended')")  # the microphone is off again
    assert page.get_attribute("body", "data-mode") == "chat"
    pc.say("said", id=last["id"], who="you", text="open Spotify", job="")
    until(page, lambda: "open Spotify" in page.inner_text("#log .you"))
    pc.say("said", id=last["id"], who="toby", text="Opening Spotify.", job="")
    pc.say("voice", id="something older", rate=24000, data=tone(.2), last=True)
    pc.say("voice", id=last["id"], rate=24000, data=tone(.4), last=False)
    pc.say("voice", id=last["id"], rate=24000, data=tone(.4), last=True)
    until(page, lambda: page.evaluate("turn?.part") == "talking")
    assert "Touch to stop me" in page.inner_text("#me") and page.evaluate("turn.playing.size") <= 2
    until(page, lambda: page.evaluate("turn") is None)
    assert not pc.of("stop") and page.locator("#log > li.you").count() == 1 and page.locator("#log .dots").count() == 0


def test_hands_free_until_you_close_it(phone):
    pc = PC()
    page = with_mic(phone, pc)
    page.click("#call")
    until(page, lambda: page.evaluate("turn?.part") == "listening")
    page.wait_for_timeout(1000)
    assert not pc.of("voice")  # silence isn't sent
    page.evaluate("say_it(.3)")
    page.wait_for_timeout(900)
    page.evaluate("say_it(0)")
    until(page, lambda: pc.of("voice"))  # it notices that you are done
    last, heard = heard_by(pc)
    assert 1.5 < len(heard) / 16000 < 4
    pc.say("said", id=last["id"], who="you", text="how is my pc?", job="")
    pc.say("said", id=last["id"], who="toby", text="Your PC is fine.", job="")
    pc.say("voice", id=last["id"], rate=22050, data=tone(5, 22050), last=False)
    until(page, lambda: page.evaluate("turn?.part") == "talking" and page.evaluate("sound.state") == "running")
    page.mouse.click(200, 400)  # you touch the screen: he is silent, and listens again
    until(page, lambda: pc.of("stop"))
    assert pc.of("stop") == [{"t": "stop", "voice": True}]
    until(page, lambda: page.evaluate("turn?.part") == "listening")
    pc.say("voice", id=last["id"], rate=22050, data=tone(1, 22050), last=True)  # it was on its way
    page.wait_for_timeout(200)
    assert page.evaluate("turn.part") == "listening" and page.evaluate("turn.playing.size") == 0
    page.click("#cancel")
    assert page.evaluate("turn") is None and page.evaluate("tracks.every(t => t.readyState === 'ended')")
    assert len(pc.of("voice")) == 1 and page.get_attribute("body", "data-mode") == "chat"


def test_what_can_go_wrong_when_you_talk(phone):
    pc = PC()
    page = with_mic(phone, pc)
    page.evaluate("window.nomic = 'NotAllowedError'")
    page.click("#call")
    until(page, lambda: "may not use the microphone" in page.inner_text("#log"))
    page.evaluate("window.nomic = ''; say_it(.3)")
    hold(page, .38)
    until(page, lambda: "Hold it while you talk" in page.inner_text("#me"))
    assert not pc.of("voice")
    page.evaluate("let n = 0; window.words = setInterval(() => say_it(n++ % 3 ? .3 : .01), 150)")  # an even tone would be the room, not you
    page.click("#talk")  # a tap: hands-free
    until(page, lambda: page.evaluate("turn?.part") == "listening" and page.evaluate("turn.hands"))
    until(page, lambda: len(pc.of("voice")) >= 1, 12)  # the first part goes while you still talk
    assert pc.of("voice")[0]["last"] is False
    pc.ws.close()
    until(page, lambda: "The line broke while you talked" in page.inner_text("#log"))
    ready(page)
    assert page.evaluate("turn") is None and page.evaluate("tracks.every(t => t.readyState === 'ended')")
    page.evaluate("clearInterval(words); say_it(.3)")
    hold(page, .8)
    until(page, lambda: pc.of("voice")[-1]["last"])
    last, _ = heard_by(pc)
    pc.say("error", id=last["id"], text="I didn't catch that. Try again?")
    until(page, lambda: "I didn't catch that" in page.inner_text("#log"))
    assert page.locator("#log .dots").count() == 0 and page.evaluate("turn") is None
    page.evaluate("say_it(0)")
    page.click("#call")
    until(page, lambda: page.evaluate("turn?.part") == "listening")
    pc.say("state", busy=False, locked=False, now=time.time() + 100, can=["jobs"])  # you took it away at the PC
    until(page, lambda: page.is_disabled("#talk") and page.is_disabled("#call"))
    assert page.evaluate("turn") is None and page.evaluate("tracks.every(t => t.readyState === 'ended')")


def choose(page, name, data):
    page.set_input_files("input[type=file]", {"name": name, "mimeType": "application/octet-stream", "buffer": data})


def came_over(pc, file):
    parts = [m for m in pc.of("part") if m["id"] == file and m["data"]]
    start = max(i for i, m in enumerate(parts) if m["i"] == 0)  # after a broken line it starts again
    assert [m["i"] for m in parts[start:]] == list(range(len(parts) - start))
    return b"".join(base64.urlsafe_b64decode(m["data"] + "==") for m in parts[start:])


def send_file(pc, name, data, i=0, ask="a1"):
    pc.say("file", id=f"his-{i}", ask=ask, name=name, size=len(data))
    for n, at in enumerate(range(0, len(data), 50_000)):
        pc.say("part", id=f"his-{i}", i=n, data=b64(data[at:at + 50_000]))


def test_send_a_photo_to_the_pc(phone):
    pc = PC()
    pc.can = ["files"]  # this one may do nothing else
    page = phone(pc)
    ready(page)
    page.click("#plus")
    assert page.locator("#more button:enabled").all_inner_texts() == ["Send a photo or file"]
    with page.expect_file_chooser() as chooser:
        page.click("#more button:enabled")
    data = os.urandom(300_001)
    chooser.value.set_files({"name": "beach.jpg", "mimeType": "image/jpeg", "buffer": data})
    until(page, lambda: pc.of("file"))
    file = pc.of("file")[0]["id"]
    assert pc.of("file") == [{"t": "file", "id": file, "name": "beach.jpg", "size": 300_001}]
    until(page, lambda: "Look at your PC" in page.inner_text("#log"))
    assert not pc.of("part") and page.evaluate("choose.disabled")  # not before your yes there
    pc.say("file", id=file, ready=True)
    pc.say("file", id=file, ready=True)
    until(page, lambda: pc.of("part") and len(came_over(pc, file)) == len(data))
    assert came_over(pc, file) == data and len(pc.of("part")) == 3
    pc.say("file", id=file, saved="beach (2).jpg")
    until(page, lambda: "Saved on your PC as beach (2).jpg" in page.inner_text("#log"))
    assert page.locator("#log .doing").count() == 0 and page.evaluate("!choose.disabled && !sending")
    choose(page, "nothing.txt", b"")
    choose(page, "film.mp4", bytes(25_000_001))
    until(page, lambda: "film.mp4 is over 25 MB" in page.inner_text("#log"))
    assert "nothing.txt is empty" in page.inner_text("#log") and len(pc.of("file")) == 1


def test_a_file_when_the_line_breaks_and_when_you_stop_it(phone):
    pc = PC()
    pc.can = ["jobs", "ask", "files"]
    page = phone(pc)
    ready(page)
    choose(page, "a.pdf", b"first " * 50_000)
    until(page, lambda: pc.of("file"))
    first = pc.of("file")[0]
    pc.say("file", id=first["id"], ready=True)
    until(page, lambda: pc.of("part"))
    pc.ws.close()
    until(page, lambda: len(pc.of("file")) == 2)
    assert pc.of("file")[1] == first  # the same id, so it can't be there twice
    pc.say("file", id=first["id"], ready=True)
    until(page, lambda: came_over(pc, first["id"]) == b"first " * 50_000)
    pc.say("file", id=first["id"], saved="a.pdf")
    until(page, lambda: "Saved on your PC as a.pdf" in page.inner_text("#log"))

    choose(page, "b.exe", b"no")
    until(page, lambda: len(pc.of("file")) == 3)
    for _ in range(2):
        pc.say("error", id=pc.of("file")[2]["id"], text="I don't take .exe files from a phone.")
    until(page, lambda: "I don't take .exe" in page.inner_text("#log"))

    choose(page, "c.pdf", b"stop me")
    until(page, lambda: len(pc.of("file")) == 4)
    page.click("#log .doing button")
    until(page, lambda: pc.of("part")[-1] == {"t": "part", "id": pc.of("file")[3]["id"], "i": 0, "data": ""})
    pc.say("error", id=pc.of("file")[3]["id"], text="That file got mixed up on the way.")
    pc.say("file", id=pc.of("file")[3]["id"], ready=True)
    page.wait_for_timeout(300)
    text = page.inner_text("#log")
    assert "Stopped sending it." in text and "mixed up" not in text and text.count("I don't take .exe") == 1
    pc.say("file", id=pc.of("file")[3]["id"], saved="c.pdf")
    until(page, lambda: "Too late to stop it. Saved on your PC as c.pdf" in page.inner_text("#log"))
    assert pc.of("part")[-1]["data"] == "" and page.locator("#log .doing").count() == 0

    choose(page, "d.pdf", b"not any more")
    until(page, lambda: len(pc.of("file")) == 5)
    pc.say("state", busy=False, locked=False, now=time.time() + 100, can=["jobs", "ask"])  # you took it away at the PC
    until(page, lambda: "This phone may not send files" in page.inner_text("#log"))
    assert page.evaluate("choose.disabled && !$('plus').disabled")


def test_a_file_from_the_pc_opens_in_the_chat(phone):
    pc = PC()
    pc.can = ["jobs", "ask", "files"]
    page = phone(pc)
    page.evaluate("""window.given = []; navigator.canShare = () => true; navigator.share = async d => { given.push([d.files[0].name, await d.files[0].text()]); };
        const real = matchMedia; window.matchMedia = q => q === '(pointer:coarse)' ? {matches: true} : real(q)""")
    ready(page)
    ask(page, "send me my notes")
    until(page, lambda: pc.of("ask"))
    notes = ("<b>Milk</b> and eggs\n" * 6000).encode()
    send_file(pc, "notes.txt", notes, ask=pc.of("ask")[0]["id"])
    until(page, lambda: page.locator("#log .doc").count() == 1)
    until(page, lambda: pc.of("file") == [{"t": "file", "id": "his-0", "got": True}])
    assert "Milk" not in page.inner_text("#log")  # only when you press it
    page.click(".doc button")
    until(page, lambda: "<b>Milk</b>" in page.inner_text(".doc pre"))
    assert page.locator(".doc b").count() == 1 and "Save it to read all of it" in page.text_content(".doc pre")
    page.click(".doc .save")
    until(page, lambda: page.evaluate("given.length") == 1)
    assert page.evaluate("given[0]") == ["notes.txt", notes.decode()]
    page.click(".doc button")
    assert page.is_hidden(".doc pre")

    send_file(pc, "logo.png", (PAGE / "icon-180.png").read_bytes(), 1)
    until(page, lambda: page.locator(".doc").count() == 2)
    page.locator(".doc").nth(1).locator("button").first.click()
    until(page, lambda: page.evaluate("document.querySelector('.doc img').naturalWidth") == 180)

    page.evaluate("navigator.share = async () => { throw new TypeError('no'); }; 0")
    send_file(pc, "report.docx", b"PK report", 2)
    until(page, lambda: page.locator(".doc").count() == 3)
    with page.expect_download() as download:
        page.locator(".doc").nth(2).locator("button").click()
    assert download.value.suggested_filename == "report.docx" and Path(download.value.path()).read_bytes() == b"PK report"


def test_a_file_from_the_pc_that_does_not_come_whole(phone):
    pc = PC()
    pc.can = ["jobs", "ask", "files"]
    page = phone(pc)
    ready(page)
    pc.say("file", id="x1", ask="", name="mixed.pdf", size=6)
    pc.say("part", id="x1", i=1, data=b64(b"abc"))
    until(page, lambda: "got mixed up" in page.inner_text("#log"))
    pc.say("file", id="x2", ask="", name="long.pdf", size=2)
    pc.say("part", id="x2", i=0, data=b64(b"abc"))
    pc.say("file", id="x3", ask="", name="stopped.pdf", size=6)
    pc.say("part", id="x3", i=0, data=b64(b"abc"))
    pc.say("error", id="x3", text="That file didn't come through. Ask again.")
    until(page, lambda: "didn't come through" in page.inner_text("#log"))
    pc.say("file", id="x4", ask="", name="huge.pdf", size=25_000_001)
    pc.say("file", id="x5", ask="", name="half.pdf", size=6)
    until(page, lambda: "Getting half.pdf" in page.inner_text("#log"))
    pc.ws.close()
    until(page, lambda: "The line broke, so that file is not here" in page.inner_text("#log"))
    assert not pc.of("file") and page.locator(".doc").count() == 0 and "huge" not in page.inner_text("#log")


BELL = """window.permits = 0; window.sub = null; window.answer = 'granted'; window.Notification = {permission: 'default', requestPermission: async () => { permits++; return Notification.permission = answer; }};
window.PushManager = function () {};  // a pretend push service: nothing goes to a real one, and nothing comes up on this PC
const manager = {getSubscription: async () => sub, subscribe: async how => (sub ??= {options: {applicationServerKey: how.applicationServerKey.buffer}, unsubscribe: async () => { sub = null; },
  toJSON: () => ({endpoint: 'https://web.push.apple.com/made-up', keys: {p256dh: 'cA', auth: 'YQ'}})})};
if (navigator.serviceWorker) for (const [name, get] of [['ready', async () => ({pushManager: manager})], ['getRegistration', () => async () => ({pushManager: manager})]])
  Object.defineProperty(navigator.serviceWorker, name, {get});"""
ON = {"t": "push", "endpoint": "https://web.push.apple.com/made-up", "p256dh": "cA", "auth": "YQ"}


def test_notifications_only_when_you_switch_them_on(phone):
    pc, pushed, key = PC(), lambda: pc.of("push"), b64(b"\4" + bytes(64))
    page = phone(pc)
    page.context.add_init_script(BELL)
    page.reload()
    ready(page)
    page.click("#menu")
    row = page.locator("#page li", has_text="Notifications").first
    assert "You can allow them at the PC" in row.inner_text() and not pushed()
    pc.say("state", busy=False, locked=False, now=time.time() + 100, can=["jobs", "ask", "push"])
    until(page, lambda: pushed() == [{"t": "push"}])
    pc.say("push", key=key, on=False)
    until(page, lambda: row.locator("input:not([aria-disabled])").count() == 1)
    assert not row.locator("input").is_checked() and page.evaluate("permits") == 0  # it never asks by itself
    page.evaluate("answer = 'default'")
    row.locator("input").click()
    until(page, lambda: "Your phone said no" in page.inner_text("#toast"))
    until(page, lambda: not row.locator("input").is_checked())
    page.evaluate("answer = 'granted'")
    row.locator("input").click()
    until(page, lambda: pushed()[1:] == [ON])
    assert row.locator("input[aria-disabled=true]").count() and "One moment" in row.inner_text()
    pc.say("push", key=key, on=True)
    until(page, lambda: row.locator("input:not([aria-disabled])").count() == 1 and row.locator("input").is_checked())
    row.locator("input").click()
    until(page, lambda: pushed()[2:] == [{"t": "push", "on": False}])
    pc.say("push", key=key, on=False)
    until(page, lambda: row.locator("input:not([aria-disabled])").count() == 1 and not row.locator("input").is_checked())
    assert page.evaluate("sub") is None

    row.locator("input").click()
    until(page, lambda: len(pushed()) == 4)
    pc.say("error", id="push", text="I don't know that push service, so notifications stay off.")
    until(page, lambda: "stay off" in page.inner_text("#toast") and page.evaluate("sub") is None)
    assert "push service" not in page.inner_text("#log") and not row.locator("input").is_checked()


def test_notifications_after_a_new_start(phone):
    pc, pushed = PC(), lambda: pc.of("push")
    pc.can = ["jobs", "push"]
    page = phone(pc)
    page.context.add_init_script(BELL + "Notification.permission = 'granted';")
    page.reload()
    until(page, pushed)
    pc.got.clear()
    page.evaluate("sub = {options: {applicationServerKey: new Uint8Array(3).buffer}, unsubscribe: async () => { sub = null; }}; 0")
    pc.say("push", key=b64(b"\4" + bytes(64)), on=True)
    until(page, lambda: pushed() == [ON])  # the one for another PC is gone, and he has the address of today
    pc.say("push", key=b64(b"\4" + bytes(64)), on=True)
    page.wait_for_timeout(200)
    assert len(pushed()) == 1
    pc.say("state", busy=False, locked=False, now=time.time() + 100, can=["jobs"])  # you took it away at the PC
    until(page, lambda: page.evaluate("sub") is None)
    page.evaluate("Notification.permission = 'denied'")  # you blocked them in the phone's settings
    pc.say("state", busy=False, locked=False, now=time.time() + 100, can=["jobs", "push"])
    until(page, lambda: len(pushed()) == 2)
    pc.say("push", key=b64(b"\4" + bytes(64)), on=True)
    until(page, lambda: pushed()[2:] == [{"t": "push", "on": False}])
    page.click("#menu")
    assert "Your phone blocks them" in page.inner_text("#page")
