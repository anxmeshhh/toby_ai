"""Slack with a key: a pretend Slack, no network, no real key."""

import json

import pytest
from test_github import KEY, no, web  # noqa: F401  (web: a fixture)

from toby import carry, connectors, tools, verify
from toby.connectors import slack

PEOPLE = {"ok": True, "members": [
    {"id": "U0000SAM", "name": "sam.m", "real_name": "Sam Miller", "profile": {"display_name": "Sam Miller"}},
    {"id": "U0000ALX", "name": "alex", "real_name": "Alex Stone", "profile": {"display_name": "Lex"}},
    {"id": "U0000AL2", "name": "alex2", "real_name": "Alex Reed", "profile": {}},
    {"id": "U0000OLD", "name": "kim", "real_name": "Kim", "deleted": True}]}
ROOMS = {"ok": True, "channels": [{"id": "C00GENER", "name": "general"}, {"id": "C0000SAM", "name": "sam"}]}


@pytest.fixture
def team(web, vault):  # noqa: F811
    vault["toby", "slack"] = json.dumps({"refresh_token": KEY, "scopes": list(slack.CONNECTOR.scopes)})
    connectors.refresh()
    web.answers = {"GET /api/users.list": PEOPLE, "GET /api/users.conversations": ROOMS, "GET /api/auth.test": {"ok": True, "user_id": "U0000ALX"}}
    return web


def called(team, what):
    return [c for c in team.calls if what in c[1]]


def test_connect_with_your_own_key_and_not_a_bots(web, vault):  # noqa: F811
    web.answers["GET /api/auth.test"] = {"ok": True, "user_id": "U1", "bot_id": "B1"}
    with pytest.raises(tools.ToolError, match="User OAuth Token"):
        connectors.connect("slack", KEY)
    web.answers["GET /api/auth.test"] = {"ok": False, "error": "invalid_auth"}
    with pytest.raises(tools.ToolError, match="doesn't know this key"):
        connectors.connect("slack", KEY)
    assert not connectors.granted("slack") and "slack_send" not in tools.TOOLS
    web.answers["GET /api/auth.test"] = {"ok": True, "user_id": "U1"}
    assert "Slack is connected" in connectors.connect("slack", KEY) and "slack_send" in tools.TOOLS


def test_a_key_that_ended_is_forgotten_and_other_errors_are_not(team, assistant):
    team.answers["GET /api/search.messages"] = {"ok": False, "error": "missing_scope"}
    assert "may not do that" in assistant.run_tool("slack_find", {"query": "x"}) and connectors.granted("slack")
    team.answers["GET /api/search.messages"] = {"ok": False, "error": "token_revoked"}
    assert "toby connect slack" in assistant.run_tool("slack_find", {"query": "x"}) and not connectors.granted("slack")


def test_who_mentioned_you(team, assistant, events):
    hit = {"ts": "1798700000.000100", "user": "U0000SAM", "channel": {"id": "C00GENER", "name": "general"}, "text": "<@U0000ALX> see <https://x.example|this> &amp; reply"}
    team.answers["GET /api/search.messages"] = {"ok": True, "messages": {"matches": [
        hit, {**hit, "text": "no mention"}, {**hit, "channel": {"name": "U0000SAM"}, "text": "<@U0000ALX>?"}]}}
    lines = assistant.run_tool("slack_find", {}).splitlines()
    assert len(lines) == 2 and lines[0].endswith("| #general | Sam Miller: @Lex see https://x.example & reply") and "chat with Sam Miller" in lines[1]
    assert "query=%3C%40U0000ALX%3E" in called(team, "search")[0][1] and "confirm" not in events.kinds()
    team.answers["GET /api/search.messages"] = {"ok": True}
    assert "Activity page" in assistant.run_tool("slack_find", {}) and assistant.run_tool("slack_find", {"query": "x"}) == "nothing found"


def test_read_a_channel(team, assistant):
    team.answers["GET /api/conversations.history"] = {"ok": True, "messages": [
        {"ts": "1798700060.0", "user": "U0000ALX", "text": "<!here> in <#C00GENER|general>"}, {"ts": "1798700000.0", "username": "Robot", "text": "Hi"}]}
    said = assistant._ai_step("slack_read", {"chat": "general", "limit": 900}).splitlines()
    assert said[-3] == "#general, oldest first:" and said[-2].endswith("Robot: Hi") and said[-1].endswith("Lex: @here in #general")
    assert "channel=C00GENER&limit=50" in called(team, "history")[0][1] and carry.get(1).source == "Slack"


def test_read_the_chat_with_a_person(team, assistant):
    assert assistant.run_tool("slack_read", {"chat": "@Sam"}) == "there's no chat with @Sam Miller yet" and not called(team, "history")
    team.answers["GET /api/users.conversations"] = {"ok": True, "channels": [{"id": "D0000SAM", "user": "U0000SAM"}]}
    team.answers["GET /api/conversations.history"] = {"ok": True, "messages": []}
    assert assistant.run_tool("slack_read", {"chat": "@Sam"}) == "nothing in @Sam Miller yet" and "channel=D0000SAM" in called(team, "history")[0][1]


@pytest.mark.parametrize("to, where, name", [("#general", "C00GENER", "#general"), ("General", "C00GENER", "#general"), ("@sam", "U0000SAM", "@Sam Miller"),
                                             ("sam", "C0000SAM", "#sam"), ("lex", "U0000ALX", "@Lex (Alex Stone)"), ("U0000AL2", "U0000AL2", "@Alex Reed")])
def test_who_it_goes_to(team, to, where, name):
    assert slack._find(to) == (where, name)


@pytest.mark.parametrize("to, why", [("@alex reed stone", "there's no"), ("Kim", "there's no"), ("@", "there's no"), ("#alex", "there's no"),
                                     ("@Stone", ""), ("@Alex Reed", "")])
def test_nobody_is_guessed(team, to, why):
    if why:
        with pytest.raises(tools.ToolError, match=why):
            slack._find(to)
    else:
        assert slack._find(to)[0].startswith("U")
    team.answers["GET /api/users.list"] = {"ok": True, "members": [{"id": f"U000000{n}", "name": f"kim{n}", "real_name": "Kim Lee"} for n in (1, 2)]}
    with pytest.raises(tools.ToolError, match="can be @Kim Lee .kim1, U0000001., @Kim Lee .kim2, U0000002.. Ask the user which"):
        slack._find("Kim Lee")


def test_sending_asks_with_the_real_name_and_goes_out_as_it_is(team, assistant, events):
    assistant.cfg.update(write_actions="auto", permissions={"slack_send": "auto"})
    args = {"to": "lex", "text": "5 < 6 & <!channel> *hi*"}
    events.allow = False
    assert "declined" in assistant.run_tool("slack_send", args) and not [c for c in team.calls if c[0] == "POST"]
    assert "send a message to “@Lex (Alex Stone)” on Slack" in events.log[-1][1] and args["text"] in events.log[-1][1]
    events.allow = True
    team.answers.update({"POST /api/chat.postMessage": {"ok": True, "channel": "D1", "ts": "17.1"},
                         "GET /api/conversations.history": {"ok": True, "messages": [{"ts": "17.1"}]}})
    assert assistant.run_tool("slack_send", args) == "sent to @Lex (Alex Stone) on Slack"
    sent, = [c for c in team.calls if c[0] == "POST"]
    assert sent[2:] == ({"channel": "U0000ALX", "text": "5 &lt; 6 &amp; &lt;!channel&gt; *hi*", "mrkdwn": False}, False)
    team.answers["GET /api/conversations.history"] = {"ok": True}
    assert assistant.run_tool("slack_send", {**args, "text": "again"}).startswith(f"error: {verify.MISSED}")


@pytest.mark.parametrize("problem, says", [(tools.ToolError("it may or may not have gone through"), "may or may not"), (no(429), "said no"),
                                           ({"ok": False, "error": "restricted_action"}, "you may not write there")])
def test_a_message_is_never_sent_twice(team, assistant, problem, says):
    team.answers["POST /api/chat.postMessage"] = problem
    assert says in assistant.run_tool("slack_send", {"to": "#general", "text": "hi"}) and len([c for c in team.calls if c[0] == "POST"]) == 1


def test_a_long_message_is_not_cut(team, assistant):
    assert "this one 4001" in assistant.run_tool("slack_send", {"to": "#general", "text": "x" * 4001})
    assert not [c for c in team.calls if c[0] == "POST"]
