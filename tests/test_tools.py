"""Tools: each one does the right thing, with the PC side effects faked (see conftest)."""

import json
from pathlib import Path

import numpy as np
import pytest

from toby import buddy, config, tools
from toby.connectors import links


def test_every_tool_has_a_valid_schema():
    for name, spec in tools.TOOLS.items():
        fn = spec["schema"]["function"]
        assert fn["name"] == name
        assert fn["description"]
        assert set(fn["parameters"]["required"]) <= set(fn["parameters"]["properties"])


def sent(request, cfg=None, named=""):
    return [s["function"]["name"] for s in tools.relevant(cfg or {}, request, named)]


def test_each_request_stays_small():
    """Groq's free tier is ~8K tokens/minute, however many skills Toby has."""
    from toby import evals

    for request, _, _ in evals.CASES:
        assert sum(map(tools._tokens, tools.relevant({}, request))) <= tools.REQUEST_TOKENS


def test_only_fitting_skills_are_sent_and_the_rest_are_listed():
    names = sent("control volume and media playback")
    assert set(tools.CORE) < set(names) and "media_keys" in names and names[-1] == tools.MORE
    rest = tools.relevant({}, "control volume and media playback")[-1]["function"]["parameters"]["properties"]["names"]
    assert set(rest["items"]["enum"]) == set(tools.names({})) - set(names)


@pytest.mark.parametrize("request_, in_app", [
    ("write about software testing in notepad", True), ("Open Notepad and write a poem", True), ("type hello into vs code", True),
    ("draft a letter in a new Word document", False),
    ("write a note about testing on my desktop", False), ("write a document about vs code on my desktop", False)])
def test_writing_in_an_app_you_name_is_typing_not_a_file(request_, in_app):
    names = sent(request_)
    assert ("desktop_doc" in names) != in_app and ("type_into" in names or not in_app)
    assert "desktop_doc" in sent(request_, named='{"names": ["desktop_doc"]}')  # the AI can still ask for it
    assert "type_into" not in sent(request_, {"permissions": {"type_into": "off"}})


def test_named_skills_are_always_sent_unless_off():
    request = "control volume and media playback"
    assert "watch" not in sent(request)
    assert "watch" in sent(request, named='{"names": ["watch"]}')
    assert "watch" not in sent(request, named="watch this")  # a plain word is not a skill
    cfg = {"permissions": {"watch": "off"}}
    *_, more = offered = tools.relevant(cfg, request, '"watch"')
    assert "watch" not in [s["function"]["name"] for s in offered]
    assert "watch" not in more["function"]["parameters"]["properties"]["names"]["items"]["enum"]


def test_skills_are_matched_by_words_without_the_model(monkeypatch):
    from toby import semantic

    monkeypatch.setattr(semantic, "available", lambda: False)
    assert "media_keys" in sent("control volume and media playback")


@pytest.mark.parametrize("model", [True, False])
def test_everyday_words_find_the_skill_and_the_examples_stay_here(monkeypatch, model):
    from toby import connectors, semantic

    asked = "write a mail to my boss that I'm on leave"  # the description says "email", not "mail"
    monkeypatch.setattr(semantic, "available", lambda: model)
    monkeypatch.setattr(tools, "_skill_vectors", ((), None))
    monkeypatch.setattr(semantic, "embed", lambda texts: np.array([[t == asked, t.startswith("compose: ")] for t in texts], float))
    assert tools._closest([asked], {n: t["schema"] for n, t in tools.TOOLS.items()})[0] == "compose"
    assert set(tools.SAYS) <= {*tools.TOOLS, *(n for c in connectors.every() for n in c.tools)}
    assert not [said for says in tools.SAYS.values() for said in says if said in json.dumps(tools.relevant({}, asked))]


def test_note_means_a_note():
    assert "notes" in sent("Note: call mom at 8") and "notes" not in sent("Note: call mom", {"permissions": {"notes": "off"}})


def test_clean_args_drops_made_up_arguments():
    assert tools.clean_args("notes", {"action": "add", "text": "x", "bogus": 1, "level": None}) == \
        {"action": "add", "text": "x"}


@pytest.mark.parametrize("query, expected", [
    ("spotify", "Spotify"),
    ("the whatsapp app", "WhatsApp"),
    ("visual studio", "Visual Studio Code"),
    ("word", "Word"),
])
def test_find_app_from_start_menu(query, expected):
    label, kind, _ = tools.find_app(query)
    assert (label, kind) == (expected, "appsfolder")


def test_find_app_aliases_and_settings_pages():
    assert tools.find_app("bluetooth settings")[1:] == ("uri", "ms-settings:bluetooth")
    assert tools.find_app("settings")[1:] == ("uri", "ms-settings:")
    assert tools.find_app("notepad")[1:] == ("cmd", "notepad")


def test_find_app_rejects_nonsense():
    assert tools.find_app("xyzzy flux capacitor") is None


def test_open_app_launches_and_reports(pc):
    assert tools.open_app("spotify").startswith("asked Windows to open Spotify")
    assert pc.launched == [("appsfolder", "SpotifyAB.SpotifyMusic!Spotify")]


@pytest.mark.parametrize("installed, name, label, kind", [
    (["Slack"], "slack", "Slack", "appsfolder"), ([], "slack", "Slack", "web"),
    (["Microsoft Teams (work or school)"], "teams", "Microsoft Teams (work or school)", "appsfolder"),
    (["Outlook (new)"], "microsoft outlook", "Outlook (new)", "appsfolder"),
    (["Telegram Desktop"], "telegram", "Telegram Desktop", "appsfolder"),
    (["Zoom Workplace"], "the zoom app", "Zoom Workplace", "appsfolder"),
    # another program whose name only starts the same
    (["Google Chrome"], "google", "google", "web"), (["Xbox"], "x", "x", "web"), (["GitHub Desktop"], "github", "github", "web"),
    (["Notion Calendar"], "notion", "Notion", "web"), (["Calendar"], "google calendar", "google calendar", "web"),
    (["Calendar"], "calendar", "Calendar", "appsfolder"), (["Google Chrome"], "google docs", "google docs", "web"),
])
def test_the_app_if_you_have_it_else_its_website(monkeypatch, installed, name, label, kind):
    monkeypatch.setattr(tools, "app_index", lambda refresh=False: [(n, f"{n}!App") for n in ["Word", *installed]])
    assert tools.way_to(name)[:2] == (label, kind)


def test_open_app_takes_the_website_when_there_is_no_app(pc):
    said = tools.open_app("slack")
    assert said.startswith("Slack isn't on this PC, so I opened its website. opened https://app.slack.com")
    assert pc.browser == ["https://app.slack.com"] and not pc.launched


@pytest.mark.parametrize("apps, name, said", [
    (["Slack"], "slack", "Opening Slack."), (["Word"], "slack", "Slack isn't on this PC, so I opened its website."),
    (["Word"], "youtube", "Opening youtube in the browser."),  # nobody expects an app for that
    ([], "slack", "Opening Slack in the browser."),  # the list couldn't be read: don't claim it isn't there
])
def test_says_which_way_it_took(monkeypatch, apps, name, said):
    monkeypatch.setattr(tools, "app_index", lambda refresh=False: [(n, n) for n in apps])
    assert tools.opening(tools.way_to(name)) == said


def test_open_app_opens_no_website_if_you_turned_that_off(pc):
    config.save({**config.load(), "permissions": {"open_web": "off"}})
    with pytest.raises(tools.ToolError, match="isn't an app on this PC"):
        tools.open_app("slack")
    assert not pc.browser and "asked Windows to open Spotify" in tools.open_app("spotify")


def test_open_app_unknown_suggests_closest():
    with pytest.raises(tools.ToolError, match="Closest"):
        tools.open_app("xyzzy")


@pytest.mark.parametrize("kwargs, url", [
    ({"url": "youtube"}, "https://www.youtube.com"),
    ({"url": "github.com/anxmeshhh"}, "https://github.com/anxmeshhh"),
    ({"url": "https://example.com"}, "https://example.com"),
    ({"url": "Slack"}, "https://app.slack.com"), ({"url": "google docs"}, "https://docs.google.com/document/"),
    ({"url": "docs"}, "https://docs.google.com/document/"), ({"url": "Microsoft Teams"}, "https://teams.microsoft.com"),
    ({"query": "lofi beats", "site": "youtube"}, "https://www.youtube.com/results?search_query=lofi+beats"),
    ({"query": "black holes"}, "https://www.google.com/search?q=black+holes"),
])
def test_open_web(pc, kwargs, url):
    tools.open_web(**kwargs)
    assert pc.browser == [url]


def test_open_web_needs_something():
    with pytest.raises(tools.ToolError):
        tools.open_web()


def test_open_path_asks_first_only_for_runnable_files(tmp_path):
    ask = tools.TOOLS["open_path"]["confirm"]
    assert ask({"path": str(tmp_path / "setup.exe")})
    assert ask({"path": str(tmp_path / "script.ps1")})
    assert not ask({"path": str(tmp_path / "notes.txt")})
    assert not ask({"path": "downloads"})


def test_open_path_missing_file():
    with pytest.raises(tools.ToolError, match="doesn't exist"):
        tools.open_path("C:/definitely/not/here.txt")


def test_find_files(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "My_Resume.pdf").write_text("x")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "resume.js").write_text("x")  # skipped folder
    out = tools.find_files("resume", folder=str(tmp_path))
    assert "My_Resume.pdf" in out and "node_modules" not in out


def test_set_volume_presses_the_right_keys(pc):
    assert "to about 30%; I can't read the volume back" in tools.media_keys("set_volume", 30)
    assert pc.keys == [(0xAE, 50), (0xAF, 15)]  # all the way down, then up 15 × 2%


def test_media_keys(pc):
    tools.media_keys("play_pause")
    tools.media_keys("volume_up")
    assert pc.keys == [(0xB3, 1), (0xAF, 5)]


def test_power_confirms_everything_except_lock(pc):
    ask = tools.TOOLS["power"]["confirm"]
    assert not ask({"action": "lock"})
    for action in ("sleep", "restart", "shutdown", "sign_out"):
        assert ask({"action": action})
    tools.power("lock")
    assert pc.locked == 1
    tools.power("shutdown")
    assert pc.popen[-1][:3] == ["shutdown", "/s", "/t"]


def test_run_command_asks_unless_it_only_looks(pc):
    assert "fake output" in tools.run_command("Get-Date")
    with pytest.raises(ValueError):
        tools.set_permission("run_command", "auto", {})
    for fine in ("tasklist", "Get-Process", "get-process -Name chrome", "Get-Date -Format 'yyyy-MM-dd HH:mm'", "Get-Service | where Status -eq Running",
                 "Get-Process | Sort-Object CPU -Descending | Select-Object -First 10 Name, Id, CPU",
                 "Get-Process | Where-Object {$_.WS -gt 100} | ft Name,WS -AutoSize"):
        assert tools.risk_of("run_command", {"command": fine}) == "read", fine


@pytest.mark.parametrize("command", [
    "dir", "", "Get-Process; del x", "Get-Process\ndel x", "Get-Process & calc", "Get-Process | Stop-Process", "Get-Process > a.txt",
    "Get-Process $(del x)", "Get-Process (del x)", "Get-Process `n del", "Get-Process -ComputerName evil", "Get-Process -Name a -Comp evil",
    "tasklist /S evil", "tasklist /v", "Get-Process | select MainWindowTitle", "Get-Process | select *", "Get-Process | select main*",
    "Get-Process | select -ExpandProperty StartInfo", "Get-Process | where {$_.Kill()}", "Get-Process | where {$_.CPU -gt $(del x)}",
    "Get-Process | where {del x}", "Get-Process | % {$_.Kill()}", "Get-Content a.txt", "Get-Process \u2013ComputerName evil",
    "Get-Process \u201c$(del x)\u201d", "Get-Date -Date x", "Set-Date 1", "Get-Process #x", "Get-Process -Name \\\\evil\\x", "gsv", "Get-Service env:",
])
def test_anything_more_than_looking_asks(command):
    assert tools.risk_of("run_command", {"command": command}) == "sensitive"


def test_close_app_never_touches_system_processes(monkeypatch, pc):
    fake = [type("P", (), {"info": {"name": n}})() for n in ("explorer.exe", "chrome.exe", "svchost.exe")]
    monkeypatch.setattr(tools.psutil, "process_iter", lambda attrs: fake)
    assert "chrome.exe" in tools.close_app("chrome")
    with pytest.raises(tools.ToolError):
        tools.close_app("explorer")
    assert all("/F" not in cmd for cmd in pc.run)  # graceful close, never forced


def test_timer_validation():
    with pytest.raises(tools.ToolError):
        tools.set_timer(0)
    with pytest.raises(tools.ToolError):
        tools.set_timer(60 * 24 * 400)


def test_timer_fires():
    got = []
    buddy.start(lambda message: got.append(message.text))  # a timer comes to the bar like any other message now
    assert "ends at" in tools.set_timer(0.0005, "tea")  # 30 ms
    import time

    time.sleep(0.3)
    assert got == ["Time's up: tea"]


def test_notes_round_trip():
    assert tools.notes("read") == "no notes yet"
    tools.notes("add", "buy milk")
    tools.notes("add", "call mom")
    out = tools.notes("read")
    assert "buy milk" in out and "call mom" in out
    assert config.NOTES_FILE.exists()
    with pytest.raises(tools.ToolError):
        tools.notes("add", "   ")


def test_system_summary_mentions_the_basics():
    s = tools.system_summary()
    assert "CPU" in s and "memory" in s and "disk" in s


# ---- argument checks ---------------------------------------------------------------

@pytest.mark.parametrize("name, args, fixed", [
    ("set_timer", {"minutes": "5"}, {"minutes": 5.0}),
    ("media_keys", {"action": "Volume Up"}, {"action": "volume_up"}),
    ("media_keys", {"action": "set_volume", "level": 40.0}, {"action": "set_volume", "level": 40}),
    ("open_app", {"name": 7}, {"name": "7"}),
])
def test_check_args_fixes_obvious_things(name, args, fixed):
    assert tools.check_args(name, args) == (fixed, [])


@pytest.mark.parametrize("name, args, problem", [
    ("set_timer", {"minutes": "five"}, "minutes must be a number"),
    ("close_app", {}, "name is required"),
    ("open_app", {"name": ""}, "name is required"),
    ("power", {"action": "explode"}, "action must be one of"),
    ("open_app", {"name": ["a"]}, "name must be text"),
])
def test_check_args_problems(name, args, problem):
    _, problems = tools.check_args(name, args)
    assert any(problem in p for p in problems), problems


# ---- risk levels -------------------------------------------------------------------

def test_every_tool_has_a_risk_level():
    for name, spec in tools.TOOLS.items():
        assert spec["risk"] in tools.RISKS, name


@pytest.mark.parametrize("name, args, risk", [
    ("find_files", {"name": "cv"}, "read"),
    ("close_app", {"name": "chrome"}, "write"),
    ("run_command", {"command": "dir"}, "sensitive"),
    ("power", {"action": "lock"}, "read"),
    ("power", {"action": "shutdown"}, "sensitive"),
    ("open_path", {"path": "C:/x/setup.exe"}, "sensitive"),
    ("open_path", {"path": "C:/x/notes.txt"}, "read"),
])
def test_risk_of_a_call(name, args, risk):
    assert tools.risk_of(name, args) == risk


@pytest.mark.parametrize("floor, confirm, risk", [
    ("write", False, "write"), ("write", lambda a: "read", "write"),  # confirm can't lower it
    ("read", lambda a: "write", "write"), ("write", lambda a: True, "sensitive"), ("sensitive", False, "sensitive"),
])
def test_confirm_only_raises_the_risk(monkeypatch, floor, confirm, risk):
    monkeypatch.setitem(tools.TOOLS, "x", {"risk": floor, "confirm": confirm})
    assert tools.risk_of("x", {}) == risk


# ---- desktop documents -------------------------------------------------------------

@pytest.fixture
def desktop(tmp_path, monkeypatch):
    folder = tmp_path / "Desktop"
    folder.mkdir()
    monkeypatch.setattr(tools, "known_folder", lambda name: folder if name in ("desktop", "documents") else None)
    return folder


def test_desktop_doc_create_append_replace(desktop):
    assert "created" in tools.desktop_doc("create", "ideas.md", "one")
    file = desktop / "ideas.md"
    tools.desktop_doc("append", "ideas", "two")
    assert file.read_text("utf-8") == "one\ntwo\n"
    file.write_text("no newline", "utf-8")
    tools.desktop_doc("append", "ideas.md", "next")
    assert file.read_text("utf-8") == "no newline\nnext\n"
    tools.desktop_doc("replace", "ideas", "new")
    assert file.read_text("utf-8") == "new\n"


def test_desktop_doc_create_never_overwrites(desktop):
    (desktop / "ideas.md").write_text("precious", "utf-8")
    with pytest.raises(tools.ToolError, match="already exists"):
        tools.desktop_doc("create", "ideas", "x")  # that's the one you mean, not a new ideas.docx
    assert (desktop / "ideas.md").read_text("utf-8") == "precious"


@pytest.mark.parametrize("name, file", [
    ("notes.txt", "notes.txt"), ("MCP.docx", "MCP.docx"), ("MCP", "MCP.docx"), ("a: b?", "a  b.docx"), ("plan v1.2", "plan v1.2.docx"),
    ("Talk.ppt", "Talk.pptx"), ("costs.XLSX", "costs.XLSX"), ("old.doc", "old.docx"),
    ("..\\..\\evil", "evil.docx"), ("C:/Windows/x.txt", "C Windows x.txt"), ("ideas.md:hidden", "ideas.md hidden.docx"),
])
def test_desktop_doc_names_stay_on_the_desktop(desktop, name, file):
    tools.desktop_doc("create", name, "x")
    assert [p.name for p in desktop.iterdir()] == [file]
    assert [p.name for p in desktop.parent.iterdir()] == ["Desktop"]


@pytest.mark.parametrize("name", ["", " .. ", "???", "con", "NUL.txt", "com1.x", "page.html", "run.bat", "song.mp3"])
def test_desktop_doc_bad_names(desktop, name):
    with pytest.raises(tools.ToolError):
        tools.desktop_doc("create", name, "x")
    assert not list(desktop.iterdir())  # no "report.pdf.md" that only looks like it


def test_a_living_document_stays_plain_text(desktop):
    assert tools._doc_path("news").name == "news.md" and tools._doc_path("news.docx").name == "news.docx.md"


def test_desktop_doc_wont_garble_or_invent_files(desktop):
    (desktop / "old.txt").write_text("hé", "utf-16")
    with pytest.raises(tools.ToolError, match="UTF-8"):
        tools.desktop_doc("append", "old.txt", "x")
    for action in ("append", "replace"):
        with pytest.raises(tools.ToolError, match="there is no"):
            tools.desktop_doc(action, "missing", "x")


def test_desktop_doc_risk():
    assert tools.risk_of("desktop_doc", {"action": "create"}) == "write"
    assert tools.risk_of("desktop_doc", {"action": "append"}) == "write"
    assert tools.risk_of("desktop_doc", {"action": "replace"}) == "sensitive"


# ---- VS Code -----------------------------------------------------------------------

@pytest.fixture
def project(desktop, monkeypatch):
    monkeypatch.setattr(tools, "_vscode", lambda: "Code.exe")
    monkeypatch.setattr(tools, "_project", None)
    root = desktop / "Toby_AI"
    (root / "src").mkdir(parents=True)
    (root / "node_modules").mkdir()
    (root / "node_modules" / "a.js").write_text("function run_tool() {}")
    (root / "src" / "core.py").write_text("import x\n\nclass Brain:\n    def run_tool(self):\n        run_tool()\n")
    (root / "src" / "app.ts").write_text("// parseArgs\nexport async function parseArgs() {}\n")
    return root


@pytest.mark.parametrize("target, file, line", [
    ("run_tool", "core.py", 4), ("run tool", "core.py", 4), ("Brain.run_tool()", "core.py", 4),
    ("the class Brain", "core.py", 3), ("parse args", "app.ts", 2), ("core.py:5", "core.py", 5),
    ("src/core.py:2", "core.py", 2),
])
def test_vscode_jumps_to_a_line(pc, project, target, file, line):
    tools.vscode_open(target, "toby ai")
    assert pc.popen == [["Code.exe", str(project), "-g", f"{project / 'src' / file}:{line}"]]


def test_vscode_opens_a_project_and_remembers_it(pc, project):
    tools.vscode_open("my toby-ai project")
    assert pc.popen == [["Code.exe", str(project)]]
    assert "line 4" in tools.vscode_open("run_tool")
    tools.vscode_open(str(project / "src" / "app.ts"))
    assert pc.popen[-1][-2:] == ["-g", str(project / "src" / "app.ts")]


def test_vscode_says_what_is_missing(pc, project, monkeypatch):
    monkeypatch.setattr(tools.Path, "home", lambda: project)
    with pytest.raises(tools.ToolError, match="which project"):
        tools.vscode_open("nope")
    with pytest.raises(tools.ToolError, match="project folder called"):
        tools.vscode_open("run_tool", "nope")
    with pytest.raises(tools.ToolError, match="couldn't find 'nope' in"):
        tools.vscode_open("nope", "toby ai")
    monkeypatch.setattr(tools, "_vscode", lambda: None)
    with pytest.raises(tools.ToolError, match="installed"):
        tools.vscode_open("toby ai")
    assert pc.popen == []


def test_vscode_is_started_without_the_batch_file(tmp_path, monkeypatch):
    (tmp_path / "bin").mkdir()
    (tmp_path / "Code.exe").write_text("")
    monkeypatch.setattr(tools.shutil, "which", lambda name: str(tmp_path / "bin" / "code.cmd"))
    assert tools._vscode() == tmp_path / "Code.exe"


@pytest.mark.parametrize("text", ["open vs code at run_tool", "open toby ai in vs code"])
def test_vscode_targets_are_not_taken_for_just_opening_the_app(text):
    from toby import intents

    assert intents.NOT_APPS.search(text) and not intents.NOT_APPS.search("open the thing I write code in")


# ---- windows -----------------------------------------------------------------------

@pytest.fixture
def screen(monkeypatch):
    """Fake open windows, most recently used first; returns the list of what was done."""
    from toby import winapi

    done = []
    monkeypatch.setattr(winapi, "windows", lambda: [
        winapi.Window(1, "Why Chrome is slow - Edge", "msedge.exe"),
        winapi.Window(2, "Mail - Google Chrome", "chrome.exe"),
        winapi.Window(3, "Docs - Google Chrome", "chrome.exe"),
        winapi.Window(4, "core.py - Visual Studio Code", "Code.exe"),
        winapi.Window(5, "Downloads", "explorer.exe"),
    ])
    monkeypatch.setattr(winapi, "placement", lambda hwnd: f"where {hwnd} was")
    monkeypatch.setattr(winapi, "put_back", lambda hwnd, where: done.append((where, hwnd)))
    monkeypatch.setattr(winapi, "focus", lambda hwnd: done.append(("focus", hwnd)) or True)
    monkeypatch.setattr(winapi, "show", lambda hwnd, how: done.append((how, hwnd)))
    monkeypatch.setattr(winapi, "snap", lambda hwnd, side: done.append((side, hwnd)))
    monkeypatch.setattr(winapi, "close", lambda hwnd: done.append(("close", hwnd)))
    return done


@pytest.mark.parametrize("action, name, did, said", [
    ("focus", "chrome", ("focus", 2), "switched to Google Chrome"),  # the app, not a page about it
    ("minimize", "the VS Code window", ("minimize", 4), "minimized Visual Studio Code"),
    ("maximize", "docs", ("maximize", 3), "maximized "),
    ("restore", "CORE.PY", ("restore", 4), "restored"),
    ("snap_left", "edge", ("left", 1), "to the left"),
    ("snap_right", "downloads", ("right", 5), "to the right"),
    ("close", "mail", ("close", 2), "asked Google Chrome"),
])
def test_window_control(screen, action, name, did, said):
    assert said in tools.window_control(action, name)
    assert screen == [did]


def test_window_control_refusals(screen, monkeypatch):
    for name in ("photoshop", "", "window"):
        with pytest.raises(tools.ToolError, match="no open window"):
            tools.window_control("focus", name)
    with pytest.raises(tools.ToolError, match="don't close explorer"):
        tools.window_control("close", "downloads")
    monkeypatch.setattr(tools.winapi, "focus", lambda hwnd: False)
    with pytest.raises(tools.ToolError, match="wouldn't let me"):
        tools.window_control("focus", "chrome")
    assert screen == []


def test_only_closing_a_window_asks():
    assert tools.risk_of("window_control", {"action": "close", "name": "x"}) == "write"
    assert tools.risk_of("window_control", {"action": "snap_left", "name": "x"}) == "read"


# ---- permissions -------------------------------------------------------------------

def test_permission_defaults_follow_the_risk():
    assert tools.permission("find_files", {}) == "auto"
    assert tools.permission("close_app", {}) == "ask"
    assert tools.permission("close_app", {"write_actions": "auto"}) == "auto"
    for name in ("run_command", "power"):
        assert tools.permission(name, {"write_actions": "auto"}) == "ask"


def test_sensitive_skills_can_never_be_auto():
    cfg = {}
    for name in ("run_command", "power"):
        with pytest.raises(ValueError):
            tools.set_permission(name, "auto", cfg)
        assert cfg == {}
        assert tools.permission(name, {"permissions": {name: "auto"}}) == "ask"  # e.g. an edited config file
        assert tools.needs_ok(name, {"action": "shutdown", "command": "x"}, {"permissions": {name: "auto"}})
    with pytest.raises(ValueError):
        tools.set_permission("find_files", "sometimes", cfg)


@pytest.mark.parametrize("name, args, mode, write_actions, asks", [
    ("find_files", {}, "ask", "auto", True),
    ("close_app", {}, "auto", "ask", False),
    ("close_app", {}, "ask", "auto", True),
    ("open_path", {"path": "C:/x/setup.exe"}, "auto", "auto", True),  # auto never covers running programs
    ("window_control", {"action": "close"}, "auto", "ask", True),
    ("window_control", {"action": "focus"}, "auto", "ask", False),
    ("desktop_doc", {"action": "replace"}, "auto", "auto", True),
    ("power", {"action": "lock"}, "ask", "ask", False),
])
def test_your_choice_beats_the_default(name, args, mode, write_actions, asks):
    cfg = {"write_actions": write_actions}
    tools.set_permission(name, mode, cfg)
    assert tools.needs_ok(name, args, cfg) == asks


def test_off_hides_the_skill_from_the_ai():
    cfg = {}
    tools.set_permission("open_web", "off", cfg)
    offered = [s["function"]["name"] for s in tools.schemas(cfg)]
    assert "open_web" not in offered and len(offered) == len(tools.names({})) - 1


# ---- clipboard ---------------------------------------------------------------------

def test_clipboard_read_and_write(monkeypatch):
    box = {"text": "héllo"}
    monkeypatch.setattr(tools.winapi, "get_clipboard", lambda: box["text"])
    monkeypatch.setattr(tools.winapi, "set_clipboard", lambda text: box.update(text=text))
    assert tools.clipboard("read") == "héllo"
    assert "replaced the clipboard" in tools.clipboard("write", "fixed")
    assert box["text"] == "fixed"
    box["text"] = "a" * 9000
    out = tools.clipboard("read")
    assert out.startswith("a" * 8000 + "\n(only the first 8000 of 9000")
    box["text"] = " "
    with pytest.raises(tools.ToolError, match="no text"):
        tools.clipboard("read")
    with pytest.raises(tools.ToolError, match="nothing to put"):
        tools.clipboard("write")
    assert box["text"] == " "


def test_clipboard_risk():
    assert tools.risk_of("clipboard", {"action": "read"}) == "read"
    assert tools.risk_of("clipboard", {"action": "write", "text": "x"}) == "write"


def test_a_result_never_says_more_than_what_was_done(pc):
    pressed = tools.media_keys("play_pause")  # it was once told as "Song should be playing now"
    assert pressed.startswith("pressed play/pause") and "can't see what's playing" in pressed and "done" not in pressed
    assert "clicked or played" in tools.open_web(query="straight up", site="youtube")
    assert "Nothing is playing yet" in links.compose("spotify", subject="straight up")


def test_the_first_steps_guide_has_an_example_for_every_skill():
    guide = (Path(__file__).parents[1] / "docs/learn/first-steps.md").read_text("utf-8")
    assert not [name for name in tools.TOOLS if f"\n| {name.replace('_', ' ')} | " not in guide]


def test_each_job_in_a_sentence_gets_its_skill(monkeypatch):
    def closest(requests, offered):  # as one text it's close to neither, each part is close to its own
        own = {"read out the battery status": "system_status", "convert photo.png to jpg": "convert_file"}.get(requests[0])
        return sorted(offered, key=lambda n: (n != own, n in ("system_status", "convert_file")))

    monkeypatch.setattr(tools, "_closest", closest)
    assert {"system_status", "convert_file"} <= set(sent("read out the battery status, then convert photo.png to jpg"))
