"""Keep an eye on it: fake clock, temp files, fake web pages and a fake Gmail."""

import io
import json
import os
import threading
import time
from email.message import Message
from types import SimpleNamespace

import pytest

from toby import buddy, config, connectors, tasks, tools, watching, winapi
from toby.connectors import gmail, google


class Clock:
    """Runs due checks as if time had passed."""

    def __init__(self):
        self.now = time.time()

    def pass_time(self, seconds):
        self.now += seconds
        tasks.watches.tick(self.now)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def said():
    out = []
    buddy.start(lambda m: out.append(m.text))
    yield out
    buddy.start(None)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path if name == "downloads" else None)
    return tmp_path


@pytest.fixture
def web(monkeypatch):
    page = SimpleNamespace(html="", asked=[], error=None)

    def urlopen(request, timeout=None):
        page.asked.append(request.full_url)
        if page.error:
            raise page.error
        answer = io.BytesIO(page.html.encode())
        answer.headers = Message()
        return answer

    monkeypatch.setattr(watching, "urlopen", urlopen)
    return page


# ---- the engine ----------------------------------------------------------------------

def test_silent_until_it_happens_then_once(clock):
    engine, now, said, answers = tasks.Watches(), time.time(), [], [None, None, "It happened.", "again"]
    w = engine.add("x", lambda: answers.pop(0), 10, said.append)
    engine.tick(now + 5)
    assert len(answers) == 4  # not due yet
    for i in range(1, 6):
        engine.tick(now + 11 * i)
    assert said == ["It happened."] and answers == ["again"] and w.status == "done" and engine.active() == []


def test_a_cancelled_watch_says_nothing_even_mid_check():
    engine, said = tasks.Watches(), []
    w = engine.add("x", lambda: engine.cancel(w.id) and "too late", 1, said.append)
    engine.tick(time.time() + 2)
    assert w.status == "cancelled" and said == [] and not engine.cancel(w.id)


def test_a_failing_watch_recovers_or_says_it_gave_up():
    engine, now, said = tasks.Watches(), time.time(), []
    down = [True] * (tasks.GIVE_UP - 1) + [False] + [True] * tasks.GIVE_UP

    def check():
        if down.pop(0):
            raise tools.ToolError("the page didn't open")

    engine.add("the page", check, 1, said.append)
    for i in range(1, tasks.GIVE_UP + 1):
        engine.tick(now + 2 * i)
    assert said == []  # it came back in time
    for i in range(tasks.GIVE_UP + 1, 2 * tasks.GIVE_UP + 1):
        engine.tick(now + 2 * i)
    assert said == ["I stopped watching the page: the page didn't open"] and engine.active() == []


def test_the_thread_checks_by_itself_and_ends():
    engine, done = tasks.Watches(), threading.Event()
    engine.add("x", lambda: "now", 0.01, lambda said: done.set())
    assert done.wait(5)
    for _ in range(100):
        if not engine.thread:
            break
        time.sleep(0.02)
    assert engine.thread is None
    done.clear()
    engine.add("y", lambda: "now", 0.01, lambda said: done.set())  # starts again when needed
    assert done.wait(5)


# ---- files and programs ----------------------------------------------------------------

def test_download(folder, clock, said):
    (folder / "old.zip").write_text("old")
    part = folder / "Unconfirmed 1.crdownload"
    part.write_text("half")
    assert "watching the download" in watching.watch("start")
    clock.pass_time(6)
    assert said == []
    part.rename(folder / "movie.mp4")
    clock.pass_time(6)
    assert said == ["Download finished: movie.mp4"]


def test_firefox_download_and_a_cancelled_one(folder, clock, said):
    (folder / "a.zip").write_text("")  # Firefox reserves the name first
    part = folder / "a.zip.part"
    part.write_text("half")
    watching.watch("start")
    (folder / "a.zip").write_text("whole")
    part.unlink()
    clock.pass_time(6)
    assert said == ["Download finished: a.zip"]
    part.write_text("half")
    watching.watch("start")
    part.unlink()
    clock.pass_time(6)
    assert "don't see a finished file" in said[-1]


def test_abandoned_downloads_do_not_count(folder):
    part = folder / "old.crdownload"
    part.write_text("x")
    os.utime(part, (time.time() - 3600,) * 2)
    with pytest.raises(tools.ToolError, match="nothing is downloading"):
        watching.watch("start")


def test_a_file_that_appears_and_stops_growing(folder, clock, said):
    watching.watch("start", "file", "render.mp4")
    clock.pass_time(6)
    for text in ("a", "ab"):
        (folder / "render.mp4").write_text(text)
        clock.pass_time(6)
    assert said == []
    clock.pass_time(6)
    assert said == ["render.mp4 is ready."]


def test_program_closes(monkeypatch, clock, said):
    p = SimpleNamespace(info={"name": "Blender.exe"}, up=True)
    p.is_running = lambda: p.up
    monkeypatch.setattr(watching.psutil, "process_iter", lambda attrs: [p])
    watching.watch("start", "app", "blender")
    clock.pass_time(6)
    assert said == []
    p.up = False
    clock.pass_time(6)
    assert said == ["blender has finished."]
    with pytest.raises(tools.ToolError, match="doesn't seem to be running"):
        watching.watch("start", "app", "photoshop")


# ---- web pages --------------------------------------------------------------------------

@pytest.mark.parametrize("text, number", [
    ("1999", 1999), ("1,99,999", 199999), ("1,999.50", 1999.5), ("1.999,50", 1999.5), ("2.499", 2499), ("1.5", 1.5),
])
def test_numbers(text, number):
    assert watching._number(text) == number


@pytest.mark.parametrize("page, price", [
    ('<script>{"price": "0", "x": {"price": "1849.00"}}</script><p>Save ₹500 today</p>', 1849),
    ('<meta property="product:price:amount" content="2,499.00">', 2499),
    ("<p>In stock: 12</p><span>₹</span><span>1,999</span>", 1999),
    ("<p>19,99 €</p>", 19.99),
    ("<p>Only 12 left</p>", None),
])
def test_finding_the_price(page, price):
    assert watching._price(page) == price


def test_price_drops(web, clock, said):
    web.html = "<p>₹2,499</p>"
    assert "now 2,499.00" in watching.watch("start", "price", "shop.test/phone", below=2000)
    assert web.asked == ["https://shop.test/phone"]
    clock.pass_time(60)
    assert len(web.asked) == 1  # polite: not every minute
    clock.pass_time(300)
    assert said == []
    web.html = "<p>₹1,899</p>"
    clock.pass_time(301)
    assert said == ["The price is now 1,899.00: shop.test/phone"]


def test_price_problems(web):
    web.html = "<p>₹1,899</p>"
    assert "already" in watching.watch("start", "price", "shop.test", below=2000) and not tasks.watches.active()
    with pytest.raises(tools.ToolError, match="below or above"):
        watching.watch("start", "price", "shop.test")
    web.html = "<p>Loading…</p>"
    with pytest.raises(tools.ToolError, match="can't find a price"):
        watching.watch("start", "price", "shop.test", below=2000)
    web.error = OSError()
    with pytest.raises(tools.ToolError, match="didn't open"):
        watching.watch("start", "page", "shop.test")


def test_page_changes_but_not_clocks_and_counters(web, clock, said):
    web.html = "<p>Results: not out yet</p><p>12:01, 345 views</p><script>1</script>"
    watching.watch("start", "page", "https://uni.test/results")
    web.html = "<p>Results: not out yet</p><p>12:06, 350 views</p><script>2</script>"
    clock.pass_time(301)
    assert said == []
    web.html = "<p>Results: published today</p><p>12:11, 360 views</p>"
    clock.pass_time(301)
    assert said == ["https://uni.test/results changed: Results: published today"]


# ---- mail ---------------------------------------------------------------------------------

@pytest.fixture
def mail(monkeypatch, vault):
    vault["toby", "gmail"] = json.dumps({"refresh_token": "r", "scopes": [gmail.READ]})
    connectors.refresh()
    inbox = SimpleNamespace(found=[], asked=[])

    def api(name, method, url, params=None, body=None):
        inbox.asked.append(params)
        if url.endswith("messages"):
            return {"messages": inbox.found} if inbox.found else {}
        return {"payload": {"headers": [{"name": "Subject", "value": "Dinner?"}]}}

    monkeypatch.setattr(google, "api", api)
    return inbox


def test_someone_writes(mail, clock, said):
    watching.watch("start", "mail", 'Mom" OR (x')
    assert mail.asked[0]["q"].startswith("from:(Mom  OR  x) after:")  # can't break out of the search
    clock.pass_time(121)
    assert said == []
    mail.found = [{"id": "m1"}]
    clock.pass_time(121)
    assert said == ['Mom" OR (x wrote to you: Dinner?']


def test_mail_follows_the_gmail_permission(mail, clock, said):
    watching.watch("start", "mail", "sam")
    cfg = config.load()
    tools.set_permission("gmail_search", "off", cfg)
    config.save(cfg)
    asked = len(mail.asked)
    with pytest.raises(tools.ToolError, match="must be on Auto"):
        watching.watch("start", "mail", "sam")
    for _ in range(tasks.GIVE_UP):
        clock.pass_time(121)
    assert len(mail.asked) == asked and "I stopped watching mail from sam" in said[0]


def test_mail_needs_gmail():
    with pytest.raises(tools.ToolError, match="toby connect gmail"):
        watching.watch("start", "mail", "sam")


# ---- list, stop, Permissions ----------------------------------------------------------------

def test_list_and_stop(folder):
    assert watching.watch("list") == "not watching anything"
    watching.watch("start", "file", "a.mp4")
    watching.watch("start", "file", "b.mp4")
    assert watching.watch("list") == "watching: a.mp4; b.mp4"
    with pytest.raises(tools.ToolError, match="which one"):
        watching.watch("stop")
    assert watching.watch("stop", target="A.mp4") == "stopped watching a.mp4"
    assert watching.watch("stop", target="zzz") == "I wasn't watching that"
    assert watching.watch("stop", target="all") == "stopped watching b.mp4" and not tasks.watches.active()


def test_turned_off_in_permissions_means_it_stops_looking(folder, clock, said):
    (folder / "a.mp4").write_text("x")
    watching.watch("start", "file", "a.mp4")
    cfg = config.load()
    tools.set_permission("watch", "off", cfg)
    config.save(cfg)
    for _ in range(4):
        clock.pass_time(6)
    assert said == []


def test_the_ai_can_start_one_without_asking(folder, assistant, events):
    assert "watching a.mp4" in assistant.run_tool("watch", {"action": "start", "kind": "file", "target": "a.mp4"})
    assert "confirm" not in events.kinds()


def test_the_news_waits_while_you_share_your_screen(clock, said, folder, monkeypatch):
    monkeypatch.setattr(winapi, "window_names", lambda: [("meet.google.com is sharing your screen.", "")])
    (folder / "big.zip.crdownload").write_text("")
    watching.watch("start", "file")
    (folder / "big.zip.crdownload").rename(folder / "big.zip")
    for _ in range(4):
        clock.pass_time(60)
    assert said == []
    monkeypatch.setattr(winapi, "window_names", lambda: [])
    buddy.pump()
    assert len(said) == 1 and "big.zip" in said[0]
