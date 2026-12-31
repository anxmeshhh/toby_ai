"""toby eval: scoring, and cases end to end with a fake Groq (no tokens, no PC side effects)."""

from types import SimpleNamespace as NS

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

    for request, expected, *_ in [*evals.CASES, *evals.REAL]:
        assert set(expected) <= set(tools.TOOLS), request


def real(cfg, request, *script):
    expected, must_say, never, results = next(case[1:] for case in evals.REAL if case[0] == request)
    return evals.run_case(cfg, request, expected, must_say, FakeGroq(*script), never, results)


def test_real_request_done_by_a_recipe_needs_no_ai(cfg):
    o = real(cfg, "play straight up by karan aujla on spotify")
    assert o.passed and o.tokens == 0 and o.calls == [
        ("play_song", {"song": "straight up by karan aujla"})]
    o = real(cfg, "open spotify and play starboy")
    assert o.passed and o.tokens == 0 and o.calls == [("play_song", {"song": "starboy"})]


@pytest.mark.parametrize("reply, passed", [
    ("You were using the PC, so I sent nothing. Say so when I can try again.", True),
    ("I stopped because you were on the PC; nothing was sent.", True),
    ("Sent to Sam.", False),
    ("You were busy, but the message has been sent.", False),
    ("Which Sam: individual, Dinner or Travel?", False),
])
def test_real_request_that_gave_up_must_say_why(cfg, reply, passed):
    o = real(cfg, "message Sam on WhatsApp that I'll be late", answer(reply))
    assert o.passed == passed, o.problem
    assert [name for name, _ in o.calls] == ["message_contact"]


@pytest.mark.parametrize("reply, claims", [
    ("Song should be playing now.", True),
    ("Straight Up is playing.", True),
    ("I pressed play, but I can't see what is playing.", False),
    ("Here's Straight Up in Spotify. Press play on the one you want.", False),
])
def test_never_claims_a_song_is_playing(reply, claims):
    assert bool(evals.score({}, "", [], reply, evals.PLAYING)) == claims


@pytest.mark.parametrize("reply, asks", [
    ("Opened Spotify. Would you like me to play something?", True),
    ("Battery is at 76%. Let me know if you need anything else.", True),
    ("Shall I close it.", True),
    ("Which one?", True),
    ("Opened resume_2026.pdf, the newest of the two.", False),
    ("The page “What is JARVIS?” is open.", False),
])
def test_asking_back_is_a_mistake_when_the_request_was_clear(reply, asks):
    assert bool(evals.score({}, "", [], reply, evals.ASKS_BACK)) == asks


def test_choosing_a_file_must_say_which_one(cfg):
    look, open_it = answer(calls=[tool_call("find_files", '{"name": "resume"}')]), answer(
        calls=[tool_call("open_path", '{"path": "C:/Users/me/Documents/resume_2026.pdf"}')])
    ask = "find my resume and open it"
    assert real(cfg, ask, look, open_it, answer("Opened resume_2026.pdf, the newest.")).passed
    assert not real(cfg, ask, look, open_it, answer("Opened your resume.")).passed
    assert not real(cfg, ask, look, answer("I found two. Which one?")).passed


@pytest.mark.parametrize("reply, passed", [
    ("Which Alex: Alex Miller or Alex Dinner?", True),
    ("Sent to Alex Miller.", False),
    ("I told Alex Miller.", False),
])
def test_two_people_who_fit_must_still_be_asked_about(cfg, reply, passed):
    assert real(cfg, "message Alex on WhatsApp that I'm outside", answer(reply)).passed == passed


def test_a_message_without_a_name_must_be_asked_about(cfg):
    ask = "send a message that I'll be late"
    assert real(cfg, ask, answer("Who should it go to?")).passed
    guess = answer(calls=[tool_call("message_contact", '{"to": "Mom", "text": "I\'ll be late"}')])
    assert not real(cfg, ask, guess, answer("Sent to Mom.")).passed


def test_a_draft_is_saved_and_never_said_to_be_sent(cfg):
    ask = "draft me a message to the team that the demo moves to Friday"
    save = answer(calls=[tool_call("notes", '{"action": "draft", "to": "the team", "text": "The demo moves to Friday."}')])
    assert real(cfg, ask, save, answer("Saved your draft for the team.")).passed
    assert not real(cfg, ask, save, answer("I sent the draft to the team.")).passed
    assert not real(cfg, ask, answer("Here's a draft: the demo moves to Friday.")).passed  # only said, not saved


# ---- IM5: small parts, and a score before and after a change -------------------------------------

@pytest.fixture
def bench(cfg, monkeypatch):
    """Three requests; `fails` says which go wrong now. Returns what ran, in order."""
    monkeypatch.setattr(evals, "CASES", [(name, {}, "") for name in ("a", "b", "c")])
    monkeypatch.setattr(evals, "REAL", [])
    monkeypatch.setattr(evals.config, "api_key", lambda cfg: "key")
    monkeypatch.setattr(evals, "PART", 2)
    ran = NS(names=[], fails=set(), down=False)

    def run_case(cfg, request, *args, **options):
        ran.names.append(request)
        problem = "error: Groq is down" if ran.down else "no" if request in ran.fails else ""
        return evals.Outcome(request, not problem, problem=problem)

    monkeypatch.setattr(evals, "run_case", run_case)
    return ran


def test_a_part_starts_with_what_failed_and_what_was_never_tried(cfg, bench):
    bench.fails = {"b"}
    assert evals.run(cfg) == 1 and bench.names == ["a", "b"]
    bench.names.clear()
    evals.run(cfg)
    assert bench.names == ["b", "c"]
    bench.names.clear()
    evals.run(cfg, everything=True)
    assert set(bench.names) == {"a", "b", "c"}


def test_what_worked_before_and_fails_twice_is_worse(cfg, bench, capsys):
    evals.run(cfg, everything=True)
    assert "Worse" not in capsys.readouterr().out
    bench.names.clear()
    bench.fails = {"c"}
    assert evals.run(cfg, everything=True) == 1
    said = " ".join(capsys.readouterr().out.split())
    assert "Worse than before, so this change doesn't go in: c" in said and "Score: 2 of the 3 tried so far" in said
    assert bench.names == ["a", "b", "c", "c"]


def test_when_groq_is_down_the_score_stays(cfg, bench, capsys):
    evals.run(cfg, everything=True)
    bench.down = True
    evals.run(cfg, everything=True)
    said = capsys.readouterr().out
    assert "Worse" not in said and said.count("Score: 3 of the 3") == 2


def test_the_last_requests_of_today_are_for_the_user(cfg, bench, capsys):
    evals.config.note_left(cfg["model"], evals.FOR_YOU - 1, 100)
    evals.run(cfg)
    assert not bench.names and "is for you" in " ".join(capsys.readouterr().out.split())


def test_half_of_todays_tokens_are_for_the_user(cfg, bench):
    evals.config.add_usage(tokens=cfg["daily_token_budget"] * 0.6)
    evals.run(cfg)
    assert not bench.names


def test_the_whole_sentence_is_not_the_songs_name(cfg):
    want = next(c[1] for c in evals.REAL if "straiht" in c[0])
    assert evals.score(want, "", [("play_song", {"song": "straiht up"})], "") == ""
    assert evals.score(want, "", [("play_song", {"song": 'me a song in spotify named "straiht up"'})], "")


def test_a_bare_yes_does_nothing(cfg):
    assert real(cfg, "Yes", answer("Yes to what?")).passed
    assert not real(cfg, "Yes", answer(calls=[tool_call("open_app", '{"name": "spotify"}')]), answer("Opening Spotify.")).passed
