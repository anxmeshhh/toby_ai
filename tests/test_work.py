"""Work mode (#240), with pretend windows, git and programs: nothing is opened, minimized or played."""

import time
from types import SimpleNamespace

import pytest

from toby import buddy, chat, coding, core, focus, tools, winapi, work


@pytest.fixture
def desk(assistant, monkeypatch, tmp_path):
    """desk.did: the skills that ran. desk.said(text): Toby's answer. desk.commits: the log of the project."""
    d = SimpleNamespace(did=[], commits=[], folder=tmp_path / "my_app", song=None, claude=[], fails=())
    d.folder.mkdir()
    monkeypatch.setattr(tools, "_find_project", lambda name: d.folder if name in ("my app", str(d.folder)) else None)
    monkeypatch.setattr(tools, "_project", None)
    monkeypatch.setattr(work, "_repos", lambda: [])
    monkeypatch.setattr(work.shutil, "which", lambda name: name)
    monkeypatch.setattr(work.time, "sleep", lambda s: None)
    monkeypatch.setattr(work.spotify, "window", lambda: SimpleNamespace(hwnd=1))
    monkeypatch.setattr(work.spotify, "playing", lambda win: d.song)
    monkeypatch.setattr(coding, "claude_windows", lambda: d.claude)
    monkeypatch.setattr(coding, "finished", [])
    monkeypatch.setattr(coding, "_git", lambda folder, *args: "\n".join(d.commits))

    def run_tool(name, args, approved=False):
        d.did.append((name, args))
        if name == "media_keys":
            d.song = "a song"
        return "error: no" if name in d.fails else "ok"

    assistant.run_tool = run_tool
    d.said = lambda text: assistant.handle(text)[0]
    d.assistant = assistant
    return d


def test_one_sentence_opens_everything(desk):
    focus.save_usual(["Discord", "youtube.com"])
    said = desk.said("Let's work on my app")
    assert [name for name, _ in desk.did] == ["media_keys", "open_claude", "vscode_open"]  # the project ends up in front
    assert all(args["folder"] == str(desk.folder) for name, args in desk.did if name == "open_claude")
    assert "Ready: your music, Claude Code and VS Code" in said and "I keep Discord and youtube.com away" in said
    assert said.endswith("What's today's goal?") and work.current().name == "my_app"
    assert "We're on it" in desk.said("let's work")


def test_what_already_runs_is_left_alone_and_a_problem_is_named(desk):
    desk.song, desk.claude, desk.fails = "a song", [1], ("vscode_open",)
    said = desk.said("let's work on my app")
    assert [name for name, _ in desk.did] == ["vscode_open"]
    assert "Claude Code (it was open already)" in said and "I couldn't get VS Code going" in said


def test_distracting_apps_go_away_until_you_allow_them(desk, monkeypatch):
    away = []
    desk.said("let's work on my app")
    monkeypatch.setattr(winapi, "windows", lambda: [SimpleNamespace(hwnd=1, exe="Discord.exe", title="x"),
                                                    SimpleNamespace(hwnd=2, exe="Code.exe", title="x")])
    monkeypatch.setattr(winapi, "minimized", lambda hwnd: False)
    monkeypatch.setattr(winapi, "show", lambda hwnd, how: away.append((hwnd, how)))
    work.tick()
    assert not away and "keep Discord away" in desk.said("block Discord")
    assert "goal: Fix the menu" in desk.said("Fix the menu")  # his question for the goal still stood
    work.tick()
    assert away == [(1, "minimize")] and focus.usual() == ["Discord"]
    assert desk.said("i need discord for a minute") == "Okay, Discord may stay open today."
    work.tick()
    assert len(away) == 1
    desk.said("block reddit")
    assert focus.usual() == ["Discord", "reddit"]  # "allow" was only for today


def test_the_goal_and_decisions_are_kept_and_go_along_with_every_request(desk):
    desk.said("let's work on my app")
    assert "today's goal: Finish the Login page" in desk.said("Finish the Login page.")
    assert desk.said("We decided to use SQLite.") == "Noted: use SQLite."
    desk.assistant.brain.ask = lambda text: "Fine by me."
    assert desk.said("okay, let's go with the blue one") == "Fine by me."  # noted, and still answered
    assert work.current().decided == ["use SQLite", "go with the blue one"]
    assert "goal: finish the login page" in work.for_prompt().lower() and "use SQLite; go with the blue one" in work.for_prompt()
    assert "Today's goal: Finish the Login page." in desk.said("where were we?")
    buddy.undo()
    assert work.current().decided == ["use SQLite"]


def test_a_request_right_after_the_question_is_not_the_goal(desk):
    desk.said("let's work on my app")
    desk.assistant.brain.ask = lambda text: "It's sunny."
    assert desk.said("what's the weather like?") == "It's sunny." and not work.current().goal
    desk.said("open spotify")
    assert not work.current().goal
    assert "today's goal: Test it" in desk.said("the goal is: Test it")


@pytest.mark.parametrize("said", ["start a timer for 10 minutes", "add milk to my list", "read my mail", "stop the music",
                                  "I want to message Sam", "next song", "check my mail", "find my resume"])
def test_a_job_after_his_question_is_done_not_noted(desk, said):
    desk.assistant.brain.ask = lambda text: "Did it."
    for end in ((), ("stop working",)):  # "What's today's goal?", then "What's next?"
        for words in ("let's work on my app", *end, said):
            answer = desk.said(words)
        kept = work._last(str(desk.folder))
        assert not kept["goal"] and not kept["next"] and "goal" not in answer and "Noted" not in answer


@pytest.mark.parametrize("said", ["add a login page", "read the docs of SQLite", "start with the menu", "I want to open the first beta"])
def test_a_goal_may_sound_like_a_job(desk, said):
    desk.said("let's work on my app")
    assert "today's goal" in desk.said(said) and work.current().goal


def test_only_apps_and_sites_are_blocked(desk):
    desk.assistant.brain.ask = lambda text: "It's in your calendar."
    desk.said("let's work on my app")
    assert desk.said("block two hours on my calendar tomorrow") == "It's in your calendar." and not focus.usual()
    assert "keep Discord and news.example.com away" in desk.said("block Discord and news.example.com")


def test_suggestions_wait_for_a_break_but_claude_does_not(desk, monkeypatch):
    shown, idle = [], [0.0]
    buddy.start(lambda m: shown.append(m.text))
    monkeypatch.setattr(winapi, "idle_seconds", lambda: idle[0])
    desk.said("let's work on my app")
    desk.said("fix the menu")
    work.tick()
    buddy.notify("A tip", "tips")
    buddy.pump(natural_break=True)
    assert not shown and buddy.notify("Claude is finished", "claude", asked=True)
    for idle[0] in (work.BREAK + 1, 1.0):  # away, and back
        work.tick()
    buddy.pump()
    assert shown == ["Claude is finished", "A tip"]


def test_the_end_says_what_happened_and_the_next_time_starts_there(desk):
    desk.said("let's work on my app")
    desk.said("finish the login page")
    desk.said("we decided to use SQLite")
    desk.commits = ["Add tests", "Add the login page"]  # newest first, as git gives them
    said = desk.said("that's it for today")
    assert "Done: Add the login page; Add tests." in said and "We decided: use SQLite." in said and "What's next?" in said
    assert work.current() is None and buddy.at_break is None and work.for_prompt() == ""
    assert desk.said("Write the docs") == "Noted. Next time we start with this: Write the docs."
    said = desk.said("let's work on my app")
    assert "Last time we decided: use SQLite." in said and "Write the docs. Is that today's goal?" in said
    assert "today's goal: Write the docs" in desk.said("yes")
    desk.said("stop working")
    assert "Good night" in desk.said("good night") and not work._last(str(desk.folder))["next"]
    assert len(work._all()[str(desk.folder)]) == 2


def test_a_late_answer_or_one_in_a_chat_is_not_the_next_task(desk):
    for late, chatted in ((work.ANSWER_WITHIN + 1, 0.0), (0, time.time() + 5)):
        desk.said("let's work on my app")
        desk.said("stop working")
        work._waiting = (*work._waiting[:3], time.time() - late)
        assert work.handle("the pasta was great", "the pasta was great", None, chatted) is None
        assert not work._last(str(desk.folder))["next"]


def test_no_chat_is_written_while_you_work(desk, monkeypatch):
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 1.0)
    assert chat._calm(False)
    desk.said("let's work on my app")
    desk.said("fix the menu")
    assert not chat._calm(False)  # so no AI request is spent on words that would only be held back
    monkeypatch.setattr(work, "_back", time.time())
    assert chat._calm(False)


def test_another_goal_than_the_one_offered(desk, monkeypatch):
    monkeypatch.setattr(tools, "last_project", lambda: desk.folder)
    desk.said("let's work on my app")
    desk.said("stop working")
    desk.said("next is the docs")
    assert "the docs. Is that today's goal?" in desk.said("let's work")
    assert desk.said("no") == "Then what's the goal today?"
    assert "fix the menu" in desk.said("fix the menu")


def test_without_commits_claude_tells_what_was_done(desk):
    desk.said("let's work on my app")
    coding.finished += [(0, "old"), (time.time() + 1, "Added the login page.")]
    assert "Done: Added the login page." in desk.said("stop working")


def test_a_short_name_finds_a_known_project_and_asks_between_two(desk, monkeypatch, tmp_path):
    a, b = tmp_path / "site_web", tmp_path / "site_api"
    monkeypatch.setattr(work, "_repos", lambda: [a, b])
    assert desk.said("let's work on site") == "Which one do you mean: site_web or site_api?"
    monkeypatch.setattr(work, "_repos", lambda: [a])
    assert work.find("site") == a and work.find("my app") == desk.folder


@pytest.mark.parametrize("said", ["i need to work", "i'm done", "that's all", "does it work", "work on it later", "we decided to use SQLite",
                                  "block discord", "stop the music", "let's work out the budget"])
def test_ordinary_sentences_start_and_end_nothing(said):
    assert work.handle(said, core.normalize(said), None) is None


def test_toby_asks_one_thing_at_a_time(desk, monkeypatch):
    shown = []
    buddy.start(lambda message: shown.append(message.text), desk.assistant.cfg)
    monkeypatch.setattr(winapi, "idle_seconds", lambda: 5.0)
    desk.said("let's work on my app")
    desk.said("fix the menu")
    assert "next" in desk.said("stop working")
    assert not chat._calm(False) and not buddy.notify("Shall I tidy up?", "tidy")
    desk.assistant.brain.ask = lambda text: "I found two. Shall I open the newest?"
    desk.said("tell me about my resume")
    assert not chat._calm(False)
    buddy.pump(True)
    assert shown == []
    later = time.time() + buddy.NUDGE_SECONDS + 1
    monkeypatch.setattr(time, "time", lambda: later)  # you didn't answer
    assert chat._calm(False)
    buddy.pump(True)
    assert shown == ["Shall I tidy up?"]


def test_what_you_allow_may_stay_in_a_focus_session_too(desk, monkeypatch):
    away = []
    focus.save_usual(["Discord"])
    desk.said("let's work on my app")
    session = focus.Session(45, ["Discord", "reddit"], time.time() + 2700)
    monkeypatch.setattr(focus, "_session", session)
    monkeypatch.setattr(winapi, "windows", lambda: [SimpleNamespace(hwnd=1, exe="Discord.exe", title="x")])
    monkeypatch.setattr(winapi, "minimized", lambda hwnd: False)
    monkeypatch.setattr(winapi, "show", lambda hwnd, how: away.append(hwnd))
    assert "Discord may stay" in desk.said("i need discord")
    focus.tick(session)
    work.tick()
    assert not away and session.block == ["reddit"]
