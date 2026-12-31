"""Private mode: nothing leaves the PC and nothing is kept, until you end it at the PC. No real network, mic or voice:
every way out is a fake that fails the test when it's used."""

import ast
import json
import logging
import socket
import sys
import threading
import time
from functools import partial
from pathlib import Path
from types import SimpleNamespace as NS

import groq
import pytest
from test_overlay import hud_ov, ov, submit, texts, wait_until  # noqa: F401  (fixtures)

import toby
from toby import (
    ahead,
    automations,
    brain,
    buddy,
    chat,
    clips,
    coding,
    config,
    dictate,
    ears,
    hud,
    journal,
    kept,
    kokoro,
    learn,
    memory,
    orpheus,
    overlay,
    private,
    recipes,
    reminders,
    rewind,
    second,
    shield,
    showme,
    steps,
    tasks,
    tools,
    verify,
    watching,
    ways,
    winapi,
)
from toby.connectors import links, oauth

pull = second._get
install = kokoro.install
CODE = Path(toby.__file__).parent

# ---- every way out of the PC -------------------------------------------------------------

NETWORK = {"aiohttp", "asyncio", "ftplib", "groq", "http", "httpx", "imaplib", "poplib", "requests", "smtplib", "socket", "socketserver",
           "ssl", "urllib.request", "webbrowser", "websockets", "xmlrpc", "huggingface_hub", "fastembed"}
WAYS = {"urlopen", "urlretrieve", "Groq", "create_connection", "HTTPConnection", "HTTPSConnection", "TextEmbedding", "startfile", "Popen",
        "system", "popen", "check_call", "check_output", "ShellExecuteW", "ShellExecuteExW"}
MODULE_WAYS = {("subprocess", "run"), ("subprocess", "call"), ("webbrowser", "open"), ("models", "list"),
               ("completions", "create"), ("speech", "create"), ("transcriptions", "create")}

# The ones that don't ask private.out() themselves, and why that's fine. A new way out belongs behind private.out(), not here.
STAYS_HERE = {
    "brain.Brain.client": "only makes the client; _groq is the one who asks it, behind out()",
    "brain.Brain._call": "runs inside _groq's out(), or asks the brain on this PC",
    "orpheus.Orpheus.__init__": "only makes the client; make() asks it, behind out()",
    "second._ollama": "Ollama on this PC; a download by it is behind out() in _get",
    "second.graphics": "nvidia-smi tells the size of the graphics card",
    "ngrok.signed": "asks Windows who signed a file",
    "ngrok.Road._run": "ngrok, which the door ends while he is private",
    "cli.detached": "starts Toby himself, or his installer",
    "cli.shortcut": "makes his shortcuts",
    "install.remove": "deletes his own folder",
    "install._take_over": "opens the setup in a window of its own",
    "tools.launch": "opens a program or a page of Windows' settings; a link into another app goes through out()",
    "supervisor.run": "starts Toby himself",
    "coding._git": "looks at a folder on this PC",
    "hud.Hud.open_link": "shows a file in Explorer; a web page goes through browse()",
    "memory.open_file": "your own memory file, in your editor",
    "overlay.Overlay._on_result": "shows your notes in Explorer",
    "overlay.Overlay._fix": "opens the setup in a window of its own",
    "setups._open": "opens your own folders and programs",
    "tools.app_index": "asks Windows which apps there are",
    "tools.ask_to_close": "closes a program",
    "fixes._powershell": "reads and sets how bright the screen is",
    "tools.open_path": "opens your own file",
    "tools.vscode_open": "opens your own file or folder in VS Code",
    "tools.power": "locks, sleeps or shuts down",
    "tools.run_command": "refused as a whole while private (not in private.HERE)",
}


def _ways_out() -> dict[str, bool]:
    """{"module.function": does it ask private.out() or browse()?} for everything in Toby's code that can reach the outside."""
    found = {}
    for path in sorted(CODE.rglob("*.py")):
        name = path.relative_to(CODE).with_suffix("").as_posix().replace("/", ".")

        def look(node, where, asks, name=name):
            for child in ast.iter_child_nodes(node):
                inside, gated = where, asks
                if isinstance(child, (ast.FunctionDef, ast.ClassDef)):
                    inside = f"{where}.{child.name}"
                if isinstance(child, ast.With):
                    gated = asks or any(ast.unparse(item.context_expr).startswith("private.out(") for item in child.items)
                if isinstance(child, ast.Call):
                    called = ast.unparse(child.func).split(".")
                    if any(k.arg == "local_files_only" for k in child.keywords):  # what's here already
                        continue
                    if called[-1] in WAYS or tuple(called[-2:]) in MODULE_WAYS or called[-1] == "create" and "client" in called:
                        found[inside] = found.get(inside, True) and asks
                look(child, inside, gated)

        look(ast.parse(path.read_text("utf-8")), name, False)
    return found


def test_every_way_out_asks_private_mode():
    """You added something that reaches the internet or starts a program? Put `with private.out("…"):` around it."""
    ways = _ways_out()
    assert len(ways) > 20  # the search itself still works
    forgotten = {where for where, asks in ways.items() if not asks and where not in STAYS_HERE and not where.startswith("private.")}
    assert not forgotten, f"these don't ask private.out(): {sorted(forgotten)}"
    assert not set(STAYS_HERE) - set(ways), "these aren't there any more"


def test_a_new_way_out_is_noticed(tmp_path, monkeypatch):
    (tmp_path / "new.py").write_text("from urllib.request import urlopen\n\ndef tell():\n    urlopen('https://example.com')\n")
    monkeypatch.setitem(globals(), "CODE", tmp_path)
    assert _ways_out() == {"new.tell": False}


def test_no_new_module_talks_to_the_network():
    """A library that can reach the internet, in a file where it wasn't: look at its ways out, and add it here."""
    known = {"brain": {"groq"}, "doctor": {"groq"}, "ears": {"groq"}, "orpheus": {"groq"}, "hud": {"socket"}, "kokoro": {"urllib.request"}, "push": {"http"}, "updates": {"urllib.request"},
             "private": {"socket", "webbrowser"}, "door": {"websockets"}, "ngrok": {"urllib.request"}, "second": {"http"}, "semantic": {"fastembed"}, "watching": {"urllib.request"},
             "connectors.oauth": {"http", "socketserver", "urllib.request"}}
    found = {}
    for path in CODE.rglob("*.py"):
        name = path.relative_to(CODE).with_suffix("").as_posix().replace("/", ".")
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            modules = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) and not node.level else []
            for module in modules:
                if module in NETWORK or module.split(".")[0] in NETWORK:
                    found.setdefault(name, set()).add(module if module in NETWORK else module.split(".")[0])
    assert found == known


def _fail(*a, **k):
    raise AssertionError("this left the PC")


@pytest.mark.parametrize("way", ["groq", "aside", "check", "ears", "voice", "connector", "page", "download", "packages", "model",
                                 "browser", "mail", "claude", "app"])
def test_nothing_leaves(way, cfg, events, monkeypatch, pc):
    private.go()
    sound = ears.to_wav(bytes(2 * ears.RATE))
    if way in ("groq", "aside"):
        b = brain.Brain(cfg, _fail, events)
        b.client = NS(chat=NS(completions=NS(create=_fail)))
        with pytest.raises(brain.BrainError, match=private.SORRY):
            b.ask("hi") if way == "groq" else b.aside("system", {}, 10)
    elif way == "check":
        monkeypatch.setattr(groq, "Groq", _fail)
        assert brain.check_connection(cfg)[1].startswith("private")
    elif way == "ears":
        with pytest.raises(ears.EarsError, match="microphone stays off"):
            ears.transcribe(cfg, sound, NS(audio=NS(transcriptions=NS(create=_fail))))
    elif way == "voice":
        voice = object.__new__(orpheus.Orpheus)
        voice.client, voice.voices = NS(audio=NS(speech=NS(create=_fail))), ["one"]
        with pytest.raises(private.Private):
            voice.make("hello")
        assert voice.reply(["hello"], 100, lambda: True) is False
    elif way == "connector":
        monkeypatch.setattr(oauth, "urlopen", _fail)
        with pytest.raises(tools.ToolError, match=private.SORRY):
            oauth.fetch("GET", "https://example.com")
    elif way == "page":
        monkeypatch.setattr(watching, "urlopen", _fail)
        with pytest.raises(private.Private):
            watching._get("example.com")
    elif way == "download":
        monkeypatch.setattr(kokoro, "urlopen", _fail)
        with pytest.raises(private.Private):
            kokoro.download(files={"a": ("https://example.com", 1, "")})
    elif way == "packages":
        monkeypatch.setattr(kokoro, "missing", lambda needs=None: ["misaki"])
        with pytest.raises(private.Private):
            install()
        assert not pc.run
    elif way == "model":
        monkeypatch.setattr(second, "_ollama", _fail)
        monkeypatch.setattr(second, "look", lambda fresh=None: None)
        pull("a model")
    elif way == "browser":
        with pytest.raises(private.Private):
            tools._browse("https://example.com")
    elif way == "mail":
        with pytest.raises(private.Private):
            links.compose("whatsapp", to="123", body="hi")
    elif way == "claude":
        with pytest.raises(private.Private):
            coding.start_session(config.HOME, "hi")
    else:
        monkeypatch.undo()
        monkeypatch.setattr(tools.os, "startfile", _fail)
        with pytest.raises(private.Private):
            tools.launch("uri", "spotify:search:one")
    assert not pc.browser and not pc.popen


def test_python_itself_refuses_what_was_forgotten():
    """sys.audit() is what Python calls first, so nothing goes out here, not even when this fails."""
    line, away = socket.socket(), ("192.0.2.1", 9)
    asks = [("socket.connect", line, away), ("socket.sendto", line, away), ("socket.sendmsg", line, away),
            ("socket.getaddrinfo", "example.invalid", 80, 0, 0, 0), ("socket.gethostbyname", "example.invalid"),
            ("webbrowser.open", "https://example.invalid"), ("os.startfile", "mailto:sam@example.invalid", "open")]
    with line:
        for ask in asks:
            sys.audit(*ask)  # normally fine
        private.go()
        for ask in asks:
            with pytest.raises(private.Private):
                sys.audit(*ask)
        sys.audit("os.startfile", "C:/notes.txt", "open")
    with socket.create_server(("127.0.0.1", 0)) as server:  # Ollama is on this PC
        socket.create_connection(server.getsockname(), timeout=2).close()


@pytest.mark.parametrize("address, here", [(("127.0.0.1", 1), True), (("::1", 1, 0, 0), True), (("localhost", 1), True), ("", True), (None, True),
                                           (("10.0.0.5", 1), False), (("example.com", 1), False), (b"example.com", False)])
def test_what_counts_as_this_pc(address, here):
    assert private._here(address) is here


def test_the_watcher_ends_with_private_mode_and_comes_back_with_it(monkeypatch):
    """Windows may give the number of a connection to a new one, and that one isn't cut after he stopped being private."""
    tried, made = [], threading.Event()  # made: the connection is there now, so it can be cut
    monkeypatch.setattr(private, "_cut", lambda line: tried.append((line, private._on)) or made.is_set())
    watchers = lambda: [t for t in threading.enumerate() if t.name == "toby-private"]  # noqa: E731
    private._lines.add(987654)
    private.go()
    private.leave()
    for t in watchers():
        t.join(5)
    assert not watchers() and all(on for _, on in tried) and 987654 in private._lines  # not forgotten
    tried.clear()
    private.go()  # private again, and it still wasn't made: somebody has to go on looking
    assert tried and watchers()
    made.set()
    for t in watchers():
        t.join(5)
    assert not watchers() and 987654 not in private._lines


def test_a_running_request_is_cut_off(monkeypatch):
    monkeypatch.setattr(private, "_here", lambda address: False)  # the pretend server is on this PC
    ended = threading.Event()

    def ask(at):
        with private.out("a request to Groq's AI"):
            line = socket.create_connection(at, timeout=20)
            line = socket.socket(fileno=line.detach())  # as an encrypted connection does
            asking.set()
            with line:
                try:
                    assert line.recv(10) == b""
                except OSError:
                    pass
        ended.set()

    with socket.create_server(("127.0.0.1", 0)) as server:
        asking = threading.Event()
        threading.Thread(target=ask, args=(server.getsockname(),), daemon=True).start()
        assert asking.wait(5)
        going, saved = private.go()
        assert ended.wait(5)
    assert going == ["a request to Groq's AI"] and saved


def test_what_another_program_does_for_him_is_stopped_too():
    stopped = []
    with private.out("a download", lambda: stopped.append(1)):
        assert private.go()[0] == ["a download"]
    assert stopped == [1]


# ---- the switch ------------------------------------------------------------------------------

@pytest.mark.parametrize("said, wants", [
    ("go private", True), ("private mode", True), ("private mode on", True), ("turn on private mode", True), ("be private now", True),
    ("end private mode", False), ("private mode off", False), ("stop being private", False), ("turn off private mode", False),
    ("open my private folder", None), ("is my chat private", None), ("send sam a private message", None)])
def test_what_you_can_say(said, wants):
    assert private.asked(said) is wants


def test_it_stays_on_after_a_restart():
    private.go()
    private.reset()  # Toby starts again
    assert private.on()
    private.leave()
    private.reset()
    assert not private.on()


def test_when_it_cannot_be_read_he_is_private(monkeypatch):
    monkeypatch.setattr(private, "FILE", NS(stat=lambda: (_ for _ in ()).throw(PermissionError())))
    assert private.on()


def test_he_is_private_even_when_it_cannot_be_saved(monkeypatch):
    monkeypatch.setattr(config, "write_file", lambda *a: (_ for _ in ()).throw(OSError("full")))
    assert private.go() == ([], False)
    assert private.on()


def test_he_stays_private_when_the_end_cannot_be_saved(ov, monkeypatch):  # noqa: F811
    ov.set_private(True)
    monkeypatch.setattr(config, "_patiently", lambda do: (_ for _ in ()).throw(PermissionError()))
    ov.set_private(False)
    assert private.on() and "still private" in texts(ov)


@pytest.mark.parametrize("how", ["typed", "spoken", "command", "click"])
def test_by_voice_by_text_and_with_the_switch(ov, how):  # noqa: F811
    assert ov.signs["private"].cget("text") == "Go private" and ov.signs["private"].winfo_manager()
    if how == "spoken":
        ov._on_heard("Go private.")
    elif how == "click":
        ov.signs["private"].event_generate("<Button-1>")
        ov.root.update()
        private.on() or ov.set_private(True)  # Tk sends no clicks to a hidden window
    else:
        submit(ov, "Hey Toby, go private" if how == "typed" else "/private")
    assert private.on() and "Private" in ov.signs["private"].cget("text")
    assert "nothing leaves this PC" in texts(ov) and "Claude Code" in texts(ov)
    submit(ov, "end private mode")
    assert not private.on() and ov.signs["private"].cget("text") == "Go private" and "over" in texts(ov)


def test_a_note_or_an_old_sentence_never_ends_it(ov):  # noqa: F811
    ov.set_private(True)
    ov._on_handoff("end private mode")
    ov._on_heard("end private mode")  # said just before, understood just after
    assert private.on()


def test_going_private_stops_everything(ov, monkeypatch):  # noqa: F811
    closed, started = [], []
    ov.wake = NS(close=lambda: closed.append("wake"), phrase="Hey")
    ov.voice = NS(stop=lambda: closed.append("voice"))
    ov.recorder._stream = NS(stop=lambda: closed.append("mic"), close=lambda: None)
    ov.cfg.update(wake_word=True, dictation=True)
    monkeypatch.setattr(ov, "_start_wake", lambda: started.append("wake"))
    monkeypatch.setattr(dictate, "start", lambda *a: started.append("dictation"))
    monkeypatch.setattr(dictate, "stop", lambda: closed.append("dictation"))
    monkeypatch.setattr(showme, "_now", showme.Recording())
    going = threading.Event()
    task = ov.runner.submit("mail Sam", work=lambda _: (going.wait(5), ("sent", True))[1])
    ov.set_private(True)
    assert set(closed) == {"wake", "voice", "mic", "dictation"} and not started and ov.wake is None and showme.recording() is None
    assert task.cancelled.is_set()
    going.set()
    assert wait_until(ov, lambda: not task.active)
    wait_until(ov, lambda: False, timeout=0.2)
    assert task.status == "cancelled" and "Sam" not in texts(ov) and not ov.recorder.recording
    ov._on_talk_start("click")
    assert not ov.recorder.recording and "microphone stays off" in texts(ov)
    ov.voice = None
    ov.set_private(False)
    assert wait_until(ov, lambda: "wake" in started) and "dictation" in started


def test_he_says_what_was_on_its_way(ov):  # noqa: F811
    with private.out("a request to Groq's AI"):
        ov.set_private(True)
    assert "On its way when you said it: a request to Groq's AI" in texts(ov) and "may have arrived" in texts(ov)


# ---- what still works, and what doesn't -----------------------------------------------------------

def test_only_known_skills_run(assistant, pc):
    assert set(private.HERE) <= set(tools.TOOLS)
    private.go()
    for name in tools.TOOLS:
        if name not in private.HERE:
            assert private.refuses(name, {}), name
    for name, args in (("open_web", {"url": "example.com"}), ("memory", {"action": "remember", "fact": "x"}), ("run_command", {"command": "dir"}),
                       ("web_answer", {"question": "x"})):
        assert assistant.run_tool(name, args, approved=True).startswith(f"error: {private.SORRY}"), name
    assert not pc.browser and not pc.popen


def test_simple_commands_still_work(assistant, pc):
    private.go()
    assistant.cfg["brain"] = "smart"
    assert assistant.handle("open spotify") == ("Opening Spotify.", True) and pc.launched
    assert "It's " in assistant.handle("what time is it")[0]
    assert assistant.handle("remember that my exam is on Friday")[0].startswith(private.SORRY)
    assert not memory.facts()


def test_without_an_ai_on_this_pc_he_says_so(assistant):
    del assistant.brain.ask  # the real one
    private.go()
    assert assistant.handle("write a poem about rain") == (private.NO_AI, False)


def test_the_ai_on_this_pc_may_answer(assistant, monkeypatch):
    del assistant.brain.ask
    monkeypatch.setattr(second, "look", lambda fresh=None: [{"name": "small", "here": True, "size": 1, "fits": True}])
    monkeypatch.setattr(second, "make_room", lambda model: None)
    monkeypatch.setattr(second, "chosen", lambda cfg, models: "small")
    monkeypatch.setattr(second, "create", lambda **kw: NS(usage=NS(total_tokens=1), choices=[NS(
        on_pc=True, finish_reason="stop", message=NS(content="Rain falls.", tool_calls=None))]))
    assistant.brain.client = None
    private.go()
    assert assistant.handle("write a poem about rain") == ("Rain falls.", True)
    assert not assistant.brain.history


# ---- nothing is kept -------------------------------------------------------------------------------

def _everything_kept() -> str:
    return " ".join(p.read_bytes().decode("latin-1") for p in config.HOME.rglob("*") if p.is_file())


def test_nothing_of_it_is_kept(hud_ov, monkeypatch):  # noqa: F811
    o = hud_ov
    log = logging.FileHandler(config.HOME / "toby.log", encoding="utf-8")
    log.addFilter(private.Quiet())
    logging.getLogger().addHandler(log)
    logging.getLogger("toby").setLevel(logging.INFO)
    try:
        o.set_private(True)
        o.assistant.brain.ask = lambda text: f"about {text}"
        o.cfg.update(rewind=True, clipboard_history=True, learn=True)
        monkeypatch.setattr(winapi, "front_window", lambda: _fail())
        for said in ("tell me about SECRET one", "open SECRET", "remember that SECRET is here", "set a 5 minute timer for SECRET"):
            submit(o, said)
            assert wait_until(o, lambda: not o.busy and o.typing is None)
        for keep in (lambda: memory.remember("SECRET"), lambda: memory.observe("music", "SECRET", "About"), lambda: memory.remember_chat("SECRET", "x"),
                     lambda: learn.heard("SECRET is what I like most"), lambda: recipes.keep("SECRET", [["open_app", {"name": "x"}]]),
                     lambda: recipes.learn("open SECRET", [("open_app", {"name": "SECRET"}, "ok")]), lambda: buddy.record("SECRET"),
                     lambda: kept.keep("voice", "done", None, 1), lambda: clips.look(o.cfg),
                     lambda: journal.begin(tasks.Task(1, "SECRET", private=False)), lambda: journal.keep_copy(b"SECRET"),
                     lambda: ways.save("1", partial(memory.forget, "SECRET", exact=True))):
            keep()
        monkeypatch.setattr(winapi, "front_window", lambda: None)
        rewind.tick(o.cfg)
        logging.getLogger("toby").warning("SECRET %s", "SECRET", exc_info=ValueError("SECRET"))
        journal.close()
        assert not journal._try(lambda db: [r for t in ("task", "step", "undo", "copy") for r in db.execute(f"SELECT * FROM {t}")])
        assert not learn._said and not rewind._entries and not o.history and not o.results and not o.related and not o.decisions
        assert not o.assistant.last_request and not o.assistant.brain.history and not buddy.actions()
        o.set_private(False)
        wait_until(o, lambda: False, timeout=0.2)
        o.hud._frame()
        assert "SECRET" not in texts(o) and not [a for a in o.hud.activity if "SECRET" in a[2]] and not o.runner.tasks
    finally:
        logging.getLogger().removeHandler(log)
        log.close()
        for timer in tools.active_timers():
            timer.cancel()
    assert "SECRET" not in _everything_kept()


def test_a_question_is_not_kept_either(ov):  # noqa: F811
    ov.set_private(True)
    ov._post = lambda kind, question, done, box, entry: (box.update(ok=True), done.set())
    task = tasks.Task(1, chat.HIDDEN)
    tasks._local.task = task
    try:
        task.asking = ("close_app", {"name": "SECRET"})
        assert ov.confirm("Toby wants to: close SECRET. Allow?")
    finally:
        tasks._local.task = None
    assert not ov.decisions and not config.decisions()


def test_what_you_asked_for_in_private_stays_so_after_the_end(assistant):
    private.go()
    task = tasks.Task(1, chat.HIDDEN)
    private.leave()
    tasks._local.task = task
    try:
        assert private.quiet() and private.refuses("open_web", {})
        with pytest.raises(private.Private), private.out("x"):
            pass
        memory.remember("SECRET")
    finally:
        tasks._local.task = None
    assert not private.quiet() and not memory.facts()


def test_undo_still_works_but_names_nothing():
    private.go()
    undone = []
    buddy.record("SECRET", lambda: undone.append(1))
    assert buddy.undo() == ("Undone: something you asked for in private mode.", True) and undone


def test_what_needs_the_internet_can_be_undone_later():
    buddy.record("adding a date", lambda: (_ for _ in ()).throw(tools.ToolError(private.NO)) if private.on() else None)
    private.go()
    assert not buddy.undo()[1]
    private.leave()
    assert buddy.undo()[1]


# ---- what goes on by itself waits ---------------------------------------------------------------------

def test_rules_watches_and_reminders_wait(monkeypatch):
    ran, told = [], []
    monkeypatch.setattr(automations, "_run", ran.append)
    monkeypatch.setattr(automations, "_happened", lambda *a: True)
    config.write_file(automations.RULES_FILE, json.dumps([{"id": "1", "trigger": "at", "does": "x", "paused": False, "steps": []}]))
    monkeypatch.setattr(automations, "_rules", None)
    watches = tasks.Watches()
    watch = tasks.Watch(1, "a page", lambda: watching._get("example.com"), 1, told.append)
    watches.all = [watch]
    reminders._save([{"at": time.time() - 1, "text": "SECRET"}])
    buddy.start(lambda m: told.append(m.text))
    private.go()
    due: dict = {}
    for n in range(8):
        automations.tick(time.time())
        watches.tick(time.time() + n * 10)
        ahead.tick({}, due)
    assert not ran and watch.status == "watching" and watch.failures == 0
    assert told == ["You have a reminder. I'll show it when you end private mode."]
    private.leave()
    ahead.tick({}, due)
    assert told[-1] == "Reminder: SECRET"


def test_a_reminder_that_is_due_meanwhile_comes_exactly_once(monkeypatch):
    came = []
    buddy.start(came.append)
    monkeypatch.setattr(reminders, "_here", lambda: True)
    reminders.put({"at": time.time() + 60, "text": "SECRET"})
    private.go()
    later = time.time() + 61
    monkeypatch.setattr(reminders.time, "time", lambda: later)
    due: dict = {}
    for _ in range(3):
        ahead.tick({}, due)
        buddy.pump(natural_break=True)
    assert [m.text for m in came] == ["You have a reminder. I'll show it when you end private mode."]
    assert "shown" not in reminders._load()[0] and not reminders._shown and not reminders._seen and not reminders.rang()
    assert not buddy.goodbye()  # Toby sleeps and wakes up, still private
    reminders.reset()
    ahead.tick({}, due)
    private.leave()
    for _ in range(3):
        ahead.tick({}, due)
        buddy.pump(natural_break=True)
        came[-1].drawn = time.monotonic() - 5  # the bar showed it, and you were there
    assert [m.text for m in came[1:]] == ["Reminder: SECRET"]
    assert not reminders._load()  # and never again


def test_a_reminder_on_its_way_as_you_go_private_waits(ov):  # noqa: F811
    reminders.put({"at": time.time() - 1, "text": "SECRET"})
    came = []
    buddy.start(came.append)
    reminders.tick()
    ov.set_private(True)
    ov._on_buddy(came[0])
    assert "SECRET" not in texts(ov) and not came[0].drawn
    buddy.pump(natural_break=True)
    reminders.tick()
    assert len(came) == 1 and reminders._load()
    ov.set_private(False)
    buddy.pump(natural_break=True)
    ov._on_buddy(came[1])
    assert len(came) == 2 and "Reminder: SECRET" in texts(ov) and came[1].drawn


def test_what_he_refuses_is_not_a_failure(ov, monkeypatch):  # noqa: F811
    ov.set_private(True)
    monkeypatch.setitem(tools.TOOLS["system_status"], "fn", lambda **k: private.browse("https://example.com"))
    task = tasks.Task(1, "x", private=True)
    monkeypatch.setattr(tasks, "current", lambda: task)
    for result in (ov.assistant.run_tool("open_web", {"url": "https://example.com"}), ov.assistant.run_tool("system_status", {})):
        assert result.startswith(f"error: {private.SORRY}")
        for reply in ("Done.", "I couldn't."):
            answer = verify.guard(reply, [("x", {}, result)], unseen=False)
            assert "didn't work" not in answer
        assert private.SORRY in verify.guard("Done.", [("x", {}, result)], unseen=False)
    task.status = "done"
    assert len(task.steps) == 1 and verify.outcome(task.steps[0]) == verify.CANCELLED
    assert not steps.problems(task) and verify.result(task) not in (verify.FAILED, verify.PARTLY, verify.CHECK_FAILED)


def test_a_timer_works_but_its_name_is_not_saved():
    rang = []
    buddy.start(rang.append)
    private.go()
    tools.set_timer(5, "SECRET")
    assert [t.label for t in tools.active_timers()] == ["SECRET"] and "SECRET" not in _everything_kept()
    with pytest.raises(tools.ToolError, match="keep nothing"):
        tools.set_timer(3 * 24 * 60, "SECRET")
    reminders._running[tools.active_timers()[0].id].until = time.monotonic()
    reminders.tick()
    assert [m.text for m in rang] == ["Time's up: SECRET"] and "SECRET" not in _everything_kept()  # the bar covers it
    reminders.reset()  # a restart
    assert [i["text"] for i in reminders._load()] == ["a timer from private mode"]


def test_no_small_talk_and_no_tips():
    told = []
    buddy.start(lambda m: told.append(m.text))
    private.go()
    assert not buddy.notify("Shall we chat?", "chat") and not buddy._held
    assert not buddy.notify("Here is your page", "watch", asked=True)  # you asked for it: it waits
    private.leave()
    buddy.pump()
    assert told == ["Here is your page"]


# ---- the screen and the voice -----------------------------------------------------------------------------

def on_screen(h) -> str:
    h._frame()
    return " | ".join(h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text")


@pytest.mark.parametrize("mini", [False, True])
@pytest.mark.parametrize("why", ["private", "presenting"])
def test_the_hud_shows_nothing_private(hud_ov, mini, why):  # noqa: F811
    o, h = hud_ov, hud_ov.hud
    h.mini = mini
    h.log("MEMORY", "SECRET memory")
    o._line("SECRET line")
    assert "Private" not in on_screen(h).replace("Go private", "")
    o.cfg["screen_shield"] = False  # that switch is about what he notices by himself
    o.set_private(True) if why == "private" else o.set_presenting(True)
    shown = on_screen(h)
    assert "SECRET" not in shown and shield.WORDS[why][1] in shown
    assert hud.spaced(f"● {why}: end".upper()) in shown if mini else f"● {why.capitalize()}: end" in shown
    h._strip_click("SHOW ANYWAY")
    assert shield.WORDS[why][1] not in on_screen(h) and shield.silent(o.cfg)
    o.set_private(False) if why == "private" else o.set_presenting(False)
    assert not shield.silent(o.cfg)


def test_the_next_frame_is_covered_already(hud_ov, monkeypatch):  # noqa: F811
    """On a calm screen most frames move only the core; the one after the switch may not be such a frame."""
    h = hud_ov.hud
    monkeypatch.setattr(hud.Hud, "mood", "idle")
    monkeypatch.setattr(h.c, "again", lambda draw: True)
    h._frame()
    h.core_now, h.whole = ({}, 0), time.time() + 60
    assert h._core_only(time.time(), 1.0, 0.05)
    private.go()
    assert not h._core_only(time.time(), 1.0, 0.05)


def test_a_new_reason_covers_again(cfg, monkeypatch):
    monkeypatch.setattr(shield, "LOOK_EVERY", 0)
    private.go()
    shield.show_anyway(cfg)
    assert not shield.on(cfg)
    monkeypatch.setattr(winapi, "window_names", lambda: [("meet.google.com is sharing your screen.", "Chrome_WidgetWin_1")])
    assert shield.on(cfg) and shield.why(cfg) == "sharing" and shield.watched(cfg)


def test_he_says_nothing_aloud(ov):  # noqa: F811
    said = []
    ov.voice, ov.muted = NS(say=lambda text, **how: said.append(text), stop=lambda: None, talking=lambda: False), False
    ov.set_presenting(True)
    overlay.Overlay.speak(ov, "Sam wrote")
    ov.set_presenting(False)
    ov.set_private(True)
    overlay.Overlay.speak(ov, "Sam wrote")
    assert said == []
    ov.voice = None


def test_a_question_is_not_shown_to_others(ov):  # noqa: F811
    ov.set_presenting(True)
    done, box = threading.Event(), {}
    ov._on_confirm("Toby wants to: mail SECRET. Allow?", done, box)
    assert "SECRET" not in texts(ov) and "Allow" not in texts(ov)
    ov._answer_confirm(True)  # Enter: never a yes to what you can't read
    assert not done.is_set() and ov.pending_confirm
    ov._on_confirm("Toby wants to: mail SECRET. Allow?", done, box, None, True)  # Show it
    assert "SECRET" in texts(ov) and "Allow" in texts(ov)
    ov._answer_confirm(True)
    assert done.is_set() and box["ok"]


@pytest.mark.parametrize("switch", ["private", "presenting"])
def test_switching_while_a_question_is_open(ov, switch):  # noqa: F811
    done, box = threading.Event(), {}
    entry = {"question": "Toby wants to: mail SECRET. Allow?", "shown": True, "asked": time.time(), "tool": "", "args": {}}
    ov.confirm_waiting.append(entry)
    ov._on_confirm(entry["question"], done, box, entry)
    submit(ov, "go private" if switch == "private" else "i'm presenting")
    assert "SECRET" not in texts(ov) and not box.get("ok")
    if switch == "private":  # it's over: a yes ends with private mode
        assert done.is_set() and not ov.pending_confirm
    else:  # still open, but it doesn't say what for
        assert not done.is_set() and ov.pending_confirm and "isn't shown" in texts(ov)
    ov.confirm_waiting.clear()


def test_the_bar_says_which_ai_is_left(ov, monkeypatch):  # noqa: F811
    monkeypatch.setattr(second, "look", lambda fresh=None: [])
    ov.set_private(True)
    assert wait_until(ov, lambda: ov.brain_status["text"].cget("text") == "Private · simple commands only")


def test_a_timer_does_not_say_what_for(ov):  # noqa: F811
    ov.set_private(True)
    ov._on_notify("Time's up: SECRET")
    assert "SECRET" not in texts(ov) and "when private mode ends" in texts(ov)


@pytest.mark.parametrize("said, wants", [("i'm presenting", True), ("presentation mode on", True), ("i'm done presenting", False),
                                         ("stop presenting", False), ("open my presentation", None)])
def test_the_presenting_switch_by_words(ov, said, wants):  # noqa: F811
    assert shield.asked(said) is wants
    if wants:
        submit(ov, said)
        assert ov.cfg["presenting"] and config.load()["presenting"] and "Presenting" in ov.signs["presenting"].cget("text")
        assert "not Discord" in texts(ov)


# ---- when he listens ---------------------------------------------------------------------------------------

def test_a_sign_while_the_microphone_is_on(ov):  # noqa: F811
    assert not ov.signs["mic"].winfo_manager()
    ov.recorder._stream = NS(stop=lambda: None, close=lambda: None)
    ov._tick()
    assert ov.signs["mic"].winfo_manager() and "Mic on" in ov.signs["mic"].cget("text")
    ov._close_mic()
    ov._tick()
    assert not ov.recorder.recording and not ov.signs["mic"].winfo_manager()
    ov.dictating = True
    ov._tick()
    assert ov.signs["mic"].winfo_manager()
    ov.dictating = False


@pytest.mark.parametrize("saved, told", [(True, 1), (False, 0), (None, 0)])
def test_listening_after_a_question_is_yours_to_switch_on(ov, saved, told):  # noqa: F811
    heard = []
    buddy.start(lambda m: heard.append(m.text))
    assert config.DEFAULTS["listen_after"] is False
    if saved is not None:
        ov.cfg["answer_aloud"] = saved
    ov._tell_listening()
    ov._tell_listening()
    assert len(heard) == told and "answer_aloud" not in config.load() and not ov.cfg["listen_after"]
    submit(ov, "/settings")
    ov._toggle_listen_after()
    assert config.load()["listen_after"]
