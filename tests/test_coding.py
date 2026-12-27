"""A team of coding agents (#56), with pretend git and programs: nothing is created or started."""

import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from toby import coding, core, orchestrator, tasks, tools
from toby.brain import BrainError

ARGS = {"project": "app", "feature": "Dark mode!", "briefs": ["the colors, in theme.py", "the switch, in menu.py"]}


@pytest.fixture
def git(monkeypatch, tmp_path):
    """git.calls: what Toby ran. git.answers: output per command. git.fail: a word that makes a command fail."""
    root = tmp_path / "app"
    root.mkdir()
    g = SimpleNamespace(root=root, calls=[], started=[], fail=None,
                        answers={"rev-parse --show-toplevel": str(root), "rev-parse --verify HEAD": "abc123"})

    def run(cmd, **options):
        assert cmd[:2] == ["git", "-C"] and options["creationflags"] == tools.NO_WINDOW
        line = " ".join(cmd[3:])
        g.calls.append(line)
        bad = bool(g.fail and g.fail in line)
        return SimpleNamespace(returncode=bad, stderr=b"no room" if bad else b"",
                               stdout=next((v for k, v in g.answers.items() if line.startswith(k)), "").encode())

    monkeypatch.setattr(coding.subprocess, "run", run)
    monkeypatch.setattr(coding.shutil, "which", lambda name: "claude")
    monkeypatch.setattr(tools, "_find_project", lambda name: root if name in ("app", str(root)) else None)
    monkeypatch.setattr(coding, "start_session", lambda folder, message="":
                        g.started.append((folder, message) if message else folder))
    monkeypatch.setattr(coding, "_states", [])
    return g


@pytest.fixture
def toby(cfg, events):
    cfg["pro_mode"] = True
    return core.Assistant(cfg, events)


@pytest.mark.parametrize("said, folder", [
    ("open a terminal and run claude", None), ("Open the terminal, then start Claude Code please", None),
    ("run claude", None), ("start claude code in my last project", None), ("open claude in a terminal", None),
    ("open a terminal in app and run claude", "app"), ("run claude in app", "app"),
])
def test_opens_claude_at_once_in_the_project_used_last(assistant, git, events, monkeypatch, said, folder):
    monkeypatch.setattr(tools, "_project", None)  # as after a restart
    tools.PROJECT_FILE.write_text(str(git.root if not folder else git.root.parent), "utf-8")
    assert assistant.handle(said) == ("Opened Claude Code in app.", True)
    assert git.started == [git.root] and "confirm" not in events.kinds()
    assert tools.last_project() == git.root


def test_opening_claude_without_a_known_project_asks_which(assistant, git, monkeypatch):
    monkeypatch.setattr(tools, "_project", None)
    assert "Which project folder" in assistant.handle("run claude")[0]
    assert "'nope'" in assistant.handle("run claude in nope")[0] and not git.started


@pytest.mark.parametrize("said", ["open claude", "open claude in chrome", "run claude in app and ask for a review",
                                  "tell claude to run the tests", "open a terminal"])
def test_other_requests_about_claude_go_their_own_way(said):
    assert coding.understand(said) is None


# ---- from a rough idea to a clear prompt ----

READY = {"questions": [], "goal": "Add a login page with Google sign-in", "rules": ["keep the look of the other pages"],
         "check": "Run the tests and open the page."}
PROMPT = "Goal: Add a login page with Google sign-in. Rules: keep the look of the other pages. Check: Run the tests and open the page."


@pytest.fixture
def ai(assistant, git, monkeypatch):
    """ai.says: the AI's next answers. ai.got: what it was asked. ai.shown: the results on screen. Claude isn't running."""
    a = SimpleNamespace(says=[READY], got=[], shown=[], open=[])

    def aside(system, data, max_tokens):
        a.got.append(data)
        answer = a.says.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(message=SimpleNamespace(content=answer if isinstance(answer, str) else json.dumps(answer)))

    monkeypatch.setattr(coding, "ask_ai", aside)
    monkeypatch.setattr(coding, "_draft", None)
    monkeypatch.setattr(coding, "claude_windows", lambda: a.open)
    monkeypatch.setattr(tools, "_project", git.root)
    assistant.events.result = lambda name, args, result: a.shown.append(result)
    a.said = lambda text: assistant.handle(text)[0]
    return a


def test_an_idea_becomes_a_prompt_and_send_it_is_the_ok(ai, git, events):
    said = ai.said("I want Claude to add a Google login")
    assert "send it" in said and "a new Claude Code in app" in said and ai.got[0]["idea"] == "add a Google login"
    assert ai.shown[-1].endswith("\n\n" + PROMPT) and not git.started  # you see it first
    assert "Started" in ai.said("Send it.")
    assert git.started == [(git.root, PROMPT)] and "confirm" not in events.kinds()
    assert coding.heard("send it") == ""  # only once


def test_two_questions_at_most_and_only_once(ai, git):
    ai.says = [{"questions": ["Which pages?", "Phone too?", "What color?"]}, {**READY, "questions": ["And why?"]}]
    assert ai.said("i have an idea for claude: dark mode") == "Which pages? Phone too?"
    assert "send it" in ai.said("all of them, and yes")
    assert ai.got[1]["questions"] == ["Which pages?", "Phone too?"] and ai.got[1]["answer"] == "all of them, and yes"


def test_a_change_makes_a_new_prompt(ai, git):
    ai.says = [READY, {**READY, "rules": []}]
    ai.said("write a prompt for claude to add a login page")
    assert ai.said("change this") == "What should I change?"
    ai.said("leave out the rules")
    assert ai.got[1]["prompt"] == PROMPT and ai.got[1]["change"] == "leave out the rules"
    assert "Rules" not in ai.shown[-1] and not git.started
    assert ai.said("never mind") == "Okay, I sent nothing." and coding.heard("send it") == ""


def test_i_meant_changes_the_prompt_and_an_older_question_is_closed(ai, assistant, git):
    ai.says = [READY, READY]
    assistant._asked, assistant._fixable = ("Shall I open Spotify?", time.time(), None), ("open the page", "", time.time())
    ai.said("i want claude to add a login page")
    assert not assistant._asked[0] and not assistant._fixable[0]
    assert "send it" in ai.said("no, I meant a signup page") and ai.got[1]["change"] == "no, I meant a signup page"


def test_an_answer_in_a_chat_is_not_about_the_prompt(ai, git):
    ai.said("i want claude to add a login page")
    later = time.time() + 5
    assert coding.heard("yes", later) == "" and coding.heard("make it a quiet evening", later) == ""
    assert coding.heard("send it", later) == "" and coding.heard("send it to claude", later) == "yes"  # yes: it still asks


def test_send_it_after_something_else_is_not_about_the_prompt(ai, assistant, git, events):
    ai.said("i want claude to add a login page")
    assistant.brain.ask = lambda text: "Here is your message to Sam. Shall I send it?" if "Sam" in text else "Sent to Sam."
    ai.said("write Sam a message that I am late")
    assert ai.said("send it") == "Sent to Sam." and not git.started
    events.allow = False
    assert ai.said("send it to claude") == "Okay, I won't." and "confirm" in events.kinds() and not git.started


def test_the_ai_had_the_last_word_so_send_it_still_asks(ai, git):
    coding.claude_prompt("add a login page")
    coding.ask_first()
    assert coding.heard("send it") == "yes"


def test_another_request_in_between_is_just_that(ai, assistant, git):
    ai.says = [READY, {"other": True}]
    ai.said("i want claude to add a login page")
    assistant.brain.ask = lambda text: "Added milk."
    assert ai.said("add milk to my shopping list") == "Added milk."
    assert "wasn't waiting" in ai.said("yes") and not git.started  # a bare yes isn't about the prompt any more
    assert coding.heard("send it") == ""


def test_without_the_ai_your_own_words_are_the_prompt(ai, git):
    ai.says = [BrainError("No limit left."), "no json", BrainError("No limit left.")]
    assert "your own words" in ai.said("i want claude to add a login page")
    assert ai.shown[-1].endswith("\n\nadd a login page")
    assert "still as it was" in ai.said("make it shorter") and "No limit left" in ai.said("make it shorter")


def test_without_the_ai_another_request_is_not_the_answer(ai):
    asks = {"questions": ["Which pages?"]}
    ai.says = [asks, BrainError("Offline."), asks, BrainError("Offline.")]
    ai.said("i want claude to add a login page")
    assert "It's" in ai.said("what time is it") and not coding._draft.text
    ai.said("i want claude to add a login page")
    ai.said("only the first page")
    assert coding._draft.text == "add a login page. only the first page"


def test_asks_again_when_you_could_not_read_it_all_or_it_goes_elsewhere(ai, git, events):
    ai.said("i want claude to add a login page")
    events.in_full, events.allow = lambda: False, False
    assert ai.said("send it") == "Okay, I won't." and not git.started
    question, = [e[1] for e in events.log if e[0] == "confirm"]
    assert PROMPT in question
    events.in_full, events.log[:] = lambda: True, []
    ai.says = [READY]
    ai.said("i want claude to add a login page")
    assert ai.said("yes") == "Okay, I won't." and "confirm" in events.kinds()  # it may be about something else, so it asks
    ai.open, ai.says = [SimpleNamespace(hwnd=5, title="✳ fixing tests")], [READY]
    assert "“fixing tests”" in ai.said("i want claude to add a login page")
    assert coding.sending() == ({"message": PROMPT, "session": "fixing tests"}, True)
    ai.open[0].title = "✳ write docs"
    assert coding.sending() == ({"message": PROMPT, "session": "write docs"}, False)


def test_a_long_prompt_loses_rules_not_the_goal():
    text, lost = coding._compose({"goal": "g" * 300, "rules": ["r" * 120] * 4, "check": "c" * 100})
    assert len(text) <= tools.SHOWN_IN_FULL and lost == 3 and "Check: ccc" in text


@pytest.mark.parametrize("said", ["tell claude to run the tests", "i want claude in the menu", "what is a prompt for claude?"])
def test_no_prompt_unless_you_have_an_idea(said):
    assert coding.idea_in(said) is None


# ---- is Claude finished, or does it ask something? ----

BOX = "\n✻ Worked for 12s\n────────\n> \n────────\n? for shortcuts"
ASKS = "● Bash(npm test)\n────────\n Bash command\n   npm test\n Do you want to proceed?\n ❯ 1. Yes\n   2. No\n Esc to cancel"


@pytest.fixture
def terminal(monkeypatch):
    """Claude's window. terminal.look(title, screen, seconds) is one look at it, so much later; said: what you heard."""
    t = SimpleNamespace(titles={7: "⠂ login"}, screen="", said=[], now=time.time())
    monkeypatch.setattr(coding, "_follows", [])
    monkeypatch.setattr(coding.time, "time", lambda: t.now)
    monkeypatch.setattr(coding, "claude_windows", lambda: [SimpleNamespace(hwnd=h, title=x) for h, x in t.titles.items()])
    monkeypatch.setattr(coding.winapi, "title", lambda hwnd: t.titles.get(hwnd, ""))
    monkeypatch.setattr(coding.uia, "read", lambda hwnd: t.screen)
    monkeypatch.setattr(coding.buddy, "notify", lambda text, kind, asked=False: t.said.append(text))

    def look(title, screen="", seconds=5):
        t.titles[7], t.screen, t.now = title, screen, t.now + seconds
        tasks.watches.tick(t.now)
        return t.said

    t.look = look
    return t


def test_says_once_when_claude_is_finished(terminal):
    coding.follow("app", 7)
    assert not terminal.look("⠂ login", "● Reading files") and not terminal.look("✳ login", "● Done." + BOX)
    assert terminal.look("✳ login", "● Reading files\n● Added the login page.\n  All 12 tests pass." + BOX) == [
        "Claude is finished in app: Added the login page. All 12 tests pass."]
    assert len(terminal.look("✳ login", "● Done." + BOX)) == 1 and not tasks.watches.active()


def test_a_question_is_told_once_and_never_answered(terminal, pc):
    coding.follow("app", 7)
    for title in ("✳ login", "⠂ login"):
        said = terminal.look(title, ASKS)
    assert said == ["Claude asks you something in app: Bash command npm test Do you want to proceed? I leave the answer to you."]
    assert not pc.keys
    terminal.look("⠂ login", "● Bash(npm test)")  # you answered it
    assert len(terminal.look("⠂ login", ASKS)) == 2  # it asks again: that's news
    terminal.look("✳ login", "● All good." + BOX)
    assert terminal.look("✳ login", "● All good." + BOX)[-1] == "Claude is finished in app: All good."


def test_a_long_answer_is_said_in_short_by_the_small_model(terminal, monkeypatch):
    asked = []
    monkeypatch.setattr(coding, "ask_ai", lambda system, data, max_tokens, small=False: asked.append((data, small)) or
                        SimpleNamespace(message=SimpleNamespace(content="It added the page.\nTests pass.")))
    assert coding._in_short("word " * 100) == "It added the page. Tests pass." and asked[0][1] is True
    monkeypatch.setattr(coding, "ask_ai", lambda *a, **k: 1 / 0)
    assert len(coding._in_short("word " * 100)) <= coding.SHORT


def test_a_new_window_gets_time_to_come_up(terminal):
    terminal.titles = {3: "✳ other"}
    coding.follow("app", before={3})
    tasks.watches.tick(terminal.now + 5)
    assert not terminal.look("✳ Claude Code", "Welcome") and not terminal.look("✳ Claude Code", "Welcome")  # it hasn't started
    terminal.look("⠂ login", "")
    terminal.look("✳ login", "Hi" + BOX)
    assert terminal.look("✳ login", "Hi" + BOX) == ["Claude is finished in app. I couldn't read its answer."]


def test_no_window_or_a_closed_one_ends_the_watch(terminal):
    coding.follow("app", before={7})
    assert "can't find Claude's window" in terminal.look("✳ other", seconds=coding.NO_WINDOW + 1)[0]
    coding.follow("app", 7)
    coding.follow("app", 7)  # a new message in the same window
    assert len(tasks.watches.active()) == 1
    assert len(terminal.look("Windows PowerShell")) == 1 and tasks.watches.active()  # another tab: wait
    assert len(terminal.look("")) == 1 and not tasks.watches.active()


def test_only_there_in_pro_mode(toby, git, events):
    def offered():
        return "coding_agents" in [s["function"]["name"] for s in tools.schemas(toby.cfg)]

    assert offered()
    toby.cfg["pro_mode"] = False
    assert not offered() and "coding_agents" not in tools.names(toby.cfg)
    assert "needs pro mode" in toby.run_tool("coding_agents", ARGS)
    assert not git.calls and not events.log


def test_each_agent_gets_a_copy_a_branch_and_a_brief(toby, git, events):
    git.answers["status"] = " M main.py"
    assert "Started 2 agents" in toby.run_tool("coding_agents", ARGS)
    question, = [e[1] for e in events.log if e[0] == "confirm"]
    for part in ("2 Claude Code agents", "Dark mode!", str(git.root), "toby/dark-mode-1: “the colors, in theme.py”",
                 "toby/dark-mode-2: “the switch, in menu.py”", "uncommitted changes"):
        assert part in question
    home = git.root.parent / "app-agents"
    assert [c for c in git.calls if "worktree" in c] == [
        f"worktree add -b toby/dark-mode-{n} {home / f'dark-mode-{n}'} abc123" for n in (1, 2)]
    assert [folder for folder, _ in git.started] == [home / "dark-mode-1", home / "dark-mode-2"]
    assert "agent 2 of 2" in git.started[1][1] and "the switch, in menu.py" in git.started[1][1]
    assert not any("push" in c or "merge" in c for c in git.calls)
    assert [a["branch"] for a in coding.agents()] == ["toby/dark-mode-1", "toby/dark-mode-2"]


def test_saying_no_makes_nothing(toby, git, events):
    events.allow = False
    toby.run_tool("coding_agents", ARGS)
    assert not git.started and not any("add" in c for c in git.calls)


def test_a_failed_copy_undoes_the_others_and_starts_nobody(toby, git):
    git.fail = "worktree add -b toby/dark-mode-2"
    out = toby.run_tool("coding_agents", ARGS)
    assert "started none" in out and "no room" in out and not git.started and not coding.agents()
    assert git.calls[-2].startswith("worktree remove") and git.calls[-1] == "branch -D toby/dark-mode-1"


def test_never_reuses_a_branch_that_exists(toby, git):
    git.answers["branch --format"] = "main\ntoby/dark-mode-2"
    toby.run_tool("coding_agents", ARGS)
    assert coding.agents()[0]["branch"] == "toby/dark-mode-v2-1"


@pytest.mark.parametrize("change, says", [
    ({"project": "nope"}, "couldn't find"), ({"briefs": []}, "briefs is required"), ({"briefs": "all"}, "a list"),
    ({"briefs": ["x"] * 5}, "1 to 4"), ({"briefs": ["y" * 500]}, "400"), ({"briefs": [3]}, "a list"),
])
def test_bad_requests_never_ask(toby, git, events, change, says):
    assert says in toby.run_tool("coding_agents", {**ARGS, **change}) and not events.log


def test_not_a_git_project(toby, git, events):
    git.fail = "rev-parse"
    assert "isn't a git project" in toby.run_tool("coding_agents", ARGS) and not events.log


def test_states_come_from_git(git, tmp_path):
    agent = {"branch": "b", "path": str(tmp_path), "base": "abc", "brief": "x"}
    assert coding.state_word(coding._look(agent)) == "no changes yet"
    git.answers["log"] = f"{int(time.time()) - 3600} Add colors\n1 first"
    state = coding._look(agent)
    assert (state["commit"], state["commits"], coding.state_word(state)) == ("Add colors", 2, "idle")
    Path(tmp_path, "new.py").write_text("x")
    git.answers["status"] = "?? new.py"
    assert coding.state_word(coding._look(agent)) == "busy"
    git.fail = "log"
    assert coding.state_word(coding._look(agent)) == "folder gone"


def test_forgetting_an_agent_deletes_nothing(git):
    coding._save([{"path": "a"}, {"path": "b"}])
    coding.forget_agent("a")
    assert json.loads(coding.AGENTS_FILE.read_text()) == [{"path": "b"}] and not git.calls


def test_looking_never_waits_for_git(git, monkeypatch):
    started = []
    monkeypatch.setattr(coding.threading, "Thread", lambda **k: SimpleNamespace(start=lambda: started.append(k)))
    monkeypatch.setattr(coding, "_checked", 0.0)
    monkeypatch.setattr(coding, "_checking", False)
    assert coding.states() == [] and coding.states() == []
    assert len(started) == 1 and not git.calls


@pytest.mark.parametrize("said", ["make it shorter", "also add tests to it"])
def test_a_change_is_for_the_prompt_on_screen_not_for_a_running_task(ai, said):
    gate = threading.Event()
    runner = tasks.Runner(lambda text: (gate.wait(5), ("ok", True))[1], lambda task: None)
    runner.submit("write a story about rain")
    assert orchestrator.route(said, runner)[0] == "redirect"
    ai.said("i want claude to add a login page")
    assert orchestrator.route(said, runner) == ("new", None)
    gate.set()
