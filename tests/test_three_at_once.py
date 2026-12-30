"""Three tasks at once end the way they would one after the other: also when you pause, change or stop one, when a window
is gone or a tool breaks. And what may be tried again, and in which other way."""

import threading
import time
from urllib.parse import quote

import pytest
from test_claims import nothing_held, until  # noqa: F401  (nothing_held: a fixture)
from test_journal import desktop, killed_at  # noqa: F401  (desktop: a fixture)

from toby import buddy, claims, core, journal, limits, tasks, tools
from toby.connectors import gmail


class Day:
    """A made-up PC with one document, one messenger window and one mailbox, and three tasks that need all of them.
    It notices when two steps use the same thing at once."""

    def __init__(self, cfg, events, folder, monkeypatch):
        self.sent, self.typed, self.now, self.clashes, self.asked = [], [], [], [], []
        self.gates, self.broken, self.folder, self.allow = {}, {}, folder, lambda question: True
        self.a = core.Assistant(cfg, events)
        monkeypatch.setattr(events, "confirm", self.confirm)
        doc = tools.TOOLS["desktop_doc"]["fn"]
        (folder / "log.txt").write_text("the log")
        monkeypatch.setitem(tools.TOOLS["desktop_doc"], "fn",
                            lambda action, name, text="": self.use("file", text, lambda: doc(action, name, text)))
        monkeypatch.setitem(tools.TOOLS, "gmail_send", {**gmail.CONNECTOR.tools["gmail_send"], "fn": self.mail})
        monkeypatch.setitem(tools.TOOLS, "message_contact", {**tools.TOOLS["message_contact"], "prepare": None, "fn": self.message})
        self.a.brain.ask = self.ai
        self.done = []
        self.runner = tasks.Runner(self.a.go_on, self.done.append)

    def confirm(self, question):
        self.asked.append(question)
        return self.allow(question)

    def use(self, thing, what, do):
        if thing in self.now:
            self.clashes.append(what)
        self.now.append(thing)
        try:
            if what in self.gates:
                self.gates[what].wait(5)
            time.sleep(0.005)
            if what in self.broken:
                raise self.broken[what]
            return do()
        finally:
            self.now.remove(thing)

    def mail(self, to, subject, body, cc="", bcc=""):
        return self.use("mail", body, lambda: self.sent.append(("mail", to, body)) or "sent")

    def message(self, to, text, app=""):
        return self.use("window", text, lambda: self.sent.append(("message", to, text)) or "sent")

    def ai(self, text):
        """It does its three steps, and follows a change: "not Kim" leaves Kim out."""
        who, me = text.split()[-1], tasks.current()
        steps = [("desktop_doc", {"action": "append", "name": "log.txt", "text": f"about {who}"}),
                 ("message_contact", {"to": who, "text": f"hi {who}"}),
                 ("gmail_send", {"to": f"{who.lower()}@example.com", "subject": "x", "body": f"mail {who}"})]
        while steps:
            result = self.a._ai_step(*steps[0])
            if result.startswith(tasks.CHANGED):
                if "no mail" in me.changes[-1]["note"]:
                    steps = [s for s in steps if s[0] != "gmail_send"]
                continue
            if "cancelled" in result:
                break
            steps.pop(0)
        return f"Done with {who}."

    def start(self, *who):
        return [self.runner.submit(f"write to {w}") for w in who]

    def end(self, n=3):
        assert until(lambda: len(self.done) == n, 20), [(t.text, t.status, t.behind) for t in self.runner.tasks]
        assert not self.clashes and not claims._held and not claims._line
        file = self.folder / "log.txt"
        return sorted(self.sent), sorted(line for line in file.read_text().split("\n") if line)


@pytest.fixture
def day(cfg, events, desktop, monkeypatch):  # noqa: F811
    return Day(cfg, events, desktop, monkeypatch)


ALL = (sorted((kind, to if kind == "message" else f"{to.lower()}@example.com", f"{'hi' if kind == 'message' else 'mail'} {to}")
              for to in ("Alex", "Kim", "Sam") for kind in ("mail", "message")), ["about Alex", "about Kim", "about Sam", "the log"])


def without(*texts):
    return [s for s in ALL[0] if s[2] not in texts], [line for line in ALL[1] if line not in texts]


def test_one_after_the_other_and_at_once_end_the_same(day):
    for who in ("Alex", "Kim", "Sam"):
        day.start(who)
        until(lambda: not day.runner.active())
    assert day.end() == ALL
    day.done.clear(), day.sent.clear(), (day.folder / "log.txt").write_text("the log")
    day.start("Alex", "Kim", "Sam")
    assert day.end() == ALL and all(t.ok for t in day.done)


def test_pause_one_and_the_others_go_on(day):
    gate = day.gates["about Kim"] = threading.Event()
    _, kim, _ = day.start("Alex", "Kim", "Sam")
    assert until(lambda: "file" in day.now and kim.behind == 0 and any(t is kim for t in claims._held.values()))
    day.runner.pause(kim.id)
    gate.set()
    assert until(lambda: len(day.done) == 2) and kim.status == "paused" and not any("Kim" in s[2] for s in day.sent)
    day.runner.resume(kim.id)
    assert day.end() == ALL


def test_change_one_that_waits_for_another(day):
    gate = day.gates["mail Alex"] = threading.Event()
    day.start("Alex")
    assert until(lambda: "mail" in day.now)
    kim, _ = day.start("Kim", "Sam")
    assert until(lambda: kim.behind)
    day.runner.redirect(kim.id, "no mail please")
    gate.set()
    assert day.end() == without("mail Kim")


def test_stop_one_that_waits_for_another(day):
    gate = day.gates["hi Alex"] = threading.Event()
    day.start("Alex")
    assert until(lambda: "window" in day.now)
    kim, _ = day.start("Kim", "Sam")
    assert until(lambda: kim.behind)
    day.runner.cancel(kim.id)
    assert until(lambda: kim.status == "cancelled")  # at once, not when the other one is done
    gate.set()
    assert day.end() == without("hi Kim", "mail Kim")


def test_a_yes_from_before_a_change_does_not_count(day):
    def allow(question):
        if "mail" in question and "kim" in question and not kim[0].changes:
            day.runner.redirect(kim[0].id, "no mail please")
        return True

    day.allow = allow
    kim = [None]
    kim[0] = day.start("Alex", "Kim", "Sam")[1]
    assert day.end() == without("mail Kim")


def test_a_window_that_is_gone_fails_only_that_step(day):
    day.broken["hi Kim"] = tools.ToolError("WhatsApp's window is gone")
    day.start("Alex", "Kim", "Sam")
    assert day.end() == without("hi Kim")
    assert ["Kim" in a["what"] for a in buddy.actions() if not a["ok"]] == [True]


def test_a_task_that_breaks_leaves_the_others_alone(day, monkeypatch):
    ai = day.a.brain.ask

    def breaks(text):
        if text.endswith("Kim"):
            with claims.hold("message_contact", {}, tasks.current(), lambda: None):
                raise RuntimeError("a bug")
        return ai(text)

    day.a.brain.ask = breaks
    day.start("Alex", "Kim", "Sam")
    assert day.end() == without("hi Kim", "mail Kim", "about Kim")
    assert sorted(t.ok for t in day.done) == [False, True, True] and journal.left() == []


@pytest.mark.parametrize("spot", ["three, saved 2", "three, sent", "three, saved 5", "three, noted 6"])
def test_killed_with_three_at_once_nothing_is_done_twice(tmp_path, spot):
    killed_at(tmp_path, spot)
    killed_at(tmp_path, "back, three, stubborn", "DONE")
    sent = (tmp_path / "outbox.txt").read_text().split() if (tmp_path / "outbox.txt").exists() else []
    assert len(sent) == len(set(sent)) <= 3
    assert "This is where we were" in (tmp_path / "words.txt").read_text("utf-8")


# ---- once more, and another way ------------------------------------------------------------------------

@pytest.fixture
def flaky(monkeypatch):
    calls = []

    def fails(action="", level=0):
        calls.append(time.time())
        raise ConnectionError("reset")

    for name in ("system_status", "media_keys"):
        monkeypatch.setitem(tools.TOOLS[name], "fn", fails)
    return calls


def mine(monkeypatch, **more):
    task = tasks.Task(1, "x", status="running", started=time.time(), **more)
    monkeypatch.setattr(tasks._local, "task", task, raising=False)
    return task


def test_looking_is_tried_again_and_then_he_gives_up(assistant, flaky, monkeypatch):
    task = mine(monkeypatch)
    monkeypatch.setattr(task.cancelled, "wait", lambda seconds: False)
    assert assistant.run_tool("system_status", {}).startswith("error") and len(flaky) == 1 + limits.RETRIES == 1 + task.retries


def test_the_next_song_is_not_skipped_twice(assistant, flaky, monkeypatch):
    mine(monkeypatch)
    assistant.run_tool("media_keys", {"action": "next"})
    assert len(flaky) == 1


def test_stop_and_the_time_limit_end_the_tries(assistant, flaky, monkeypatch):
    task = mine(monkeypatch)
    threading.Timer(0.1, task.cancelled.set).start()
    start = time.time()
    assistant.run_tool("system_status", {})
    assert len(flaky) == 1 and time.time() - start < 0.45
    flaky.clear()
    mine(monkeypatch, max_seconds=0.3)
    assistant.run_tool("system_status", {})
    assert len(flaky) == 1


def test_a_change_ends_the_tries(assistant, flaky, monkeypatch):
    task = mine(monkeypatch)
    monkeypatch.setattr(task.cancelled, "wait", lambda seconds: task.inbox.append("never mind the battery") or False)
    assert assistant.run_tool("system_status", {}).startswith(tasks.CHANGED) and len(flaky) == 1


def test_spotify_fails_so_he_offers_the_web_player(assistant, monkeypatch):
    def gone(song):
        raise tools.ToolError("Spotify's app isn't installed")

    monkeypatch.setitem(tools.TOOLS["play_song"], "fn", gone)
    told = assistant.run_tool("play_song", {"song": "Halo & more"})
    assert "https://open.spotify.com/search/" + quote("Halo & more") in told and "never say it plays" in told
    tools.set_permission("open_web", "off", assistant.cfg)  # not a way around what you turned off
    assert "web player" not in assistant.run_tool("play_song", {"song": "Halo"})
    assert limits.other_way("gmail_send", {}, assistant.cfg) == ""


def test_an_open_page_is_not_called_playing():
    from toby import verify

    said = verify.guard("Halo is playing in the web player.", [("play_song", {}, "error: Spotify didn't open"), ("open_web", {}, "opened")], False)
    assert "I can't tell if it's playing" in said


