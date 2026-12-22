"""A team of coding agents (#56), with pretend git and programs: nothing is created or started."""

import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from toby import coding, core, tools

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
    monkeypatch.setattr(tools, "_find_project", lambda name: root if name == "app" else None)
    monkeypatch.setattr(coding, "start_session", lambda folder, message: g.started.append((folder, message)))
    monkeypatch.setattr(coding, "_states", [])
    return g


@pytest.fixture
def toby(cfg, events):
    cfg["pro_mode"] = True
    return core.Assistant(cfg, events)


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
