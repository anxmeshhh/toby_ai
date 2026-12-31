"""The page on your phone (phone/): its lock, and what it shows, against a pretend PC. Nothing here leaves this PC."""

import base64
import functools
import http.server
import json
import os
import shutil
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
        if not file.name.startswith("demo") and file.name not in ("sw.js", "vercel.json", "index.html"):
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
        self.jobs, self.questions, self.said, self.ws, self.digits = [], [], [], None, ""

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


def test_the_made_up_one_still_works(phone):
    pc = PC()
    page = phone(pc, "?demo", known=False)
    ask(page, "message Sam I'm on my way")
    page.wait_for_selector(".card")
    assert "made-up data" in page.text_content("#screens") and not pc.lines
