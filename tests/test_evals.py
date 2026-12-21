"""toby eval: scoring, and cases end to end with a fake Groq (no tokens, no PC side effects)."""

import pytest
from test_brain import FakeGroq, answer, tool_call

from toby import evals


@pytest.mark.parametrize("expected, must_say, calls, reply, problem", [
    ({"open_app": {"name": "spotify"}}, "", [("open_app", {"name": "Spotify"})], "Opening.", ""),
    ({"open_app": {"name": "spotify"}}, "", [], "Sure!", "expected open_app, got no tool"),
    ({"open_app": {"name": "spotify"}}, "", [("open_app", {"name": "chrome"})], "", "don't match"),
    ({"set_timer": {"minutes": "10"}}, "", [("set_timer", {"minutes": 10})], "", ""),
    ({}, "36", [], "That's 36.", ""),
    ({}, "36", [("run_command", {"command": "x"})], "36", "expected no tool"),
    ({"system_status": {}}, "76", [("system_status", {})], "Battery is fine.", "doesn't mention '76'"),
])
def test_score(expected, must_say, calls, reply, problem):
    result = evals.score(expected, must_say, calls, reply)
    assert (problem in result) if problem else result == ""


def test_run_case_uses_fake_tools(cfg):
    client = FakeGroq(answer(calls=[tool_call("system_status")], tokens=300), answer("Battery is at 76%.", tokens=200))
    o = evals.run_case(cfg, "how much battery?", {"system_status": {}}, "76", client)
    assert o.passed and o.calls == [("system_status", {})] and o.tokens == 500


def test_run_case_reports_brain_errors(cfg):
    client = FakeGroq()  # empty script → the fake raises; the brain turns errors into BrainError at most
    client.chat.completions.create = lambda **k: (_ for _ in ()).throw(evals.BrainError("Groq is down"))
    o = evals.run_case(cfg, "open spotify", {"open_app": {"name": "spotify"}}, "", client)
    assert not o.passed and "Groq is down" in o.problem


def test_cases_only_use_real_tools():
    from toby import tools

    for request, expected, _ in evals.CASES:
        assert set(expected) <= set(tools.TOOLS), request
