"""Outlook, OneDrive and Teams: a pretend Microsoft, no network, no real account."""

import json
import time
from urllib.parse import unquote, urlsplit

import pytest
from test_connectors import browser, fake_google  # noqa: F401  (fixtures)

from toby import carry, cli, config, connectors, details, tools, verify
from toby.connectors import company, microsoft, oauth, onedrive, outlook, teams
from toby.connectors import vault as vault_mod

APP = "12345678-abcd-1234-abcd-123456789abc"
LONG = "AAMk" + "x" * 150 + "=="  # a mail's id at Microsoft
SAM = {"emailAddress": {"name": "Sam", "address": "sam@example.com"}}
SERVICES = [outlook.CONNECTOR, onedrive.CONNECTOR, teams.CONNECTOR]


@pytest.fixture
def graph(monkeypatch, vault):
    """answers by "METHOD path"; calls: (method, path with what's after it, body, safe, headers)."""
    for c in SERVICES:
        vault["toby", c.name] = json.dumps({"refresh_token": "r", "scopes": list(c.scopes), "id": c.name})
    connectors.refresh()
    monkeypatch.setattr(company.Company, "access_token", lambda self, name: "secret-token")
    outlook._ids.clear()

    class Graph:
        answers: dict = {}
        calls: list = []

    g = Graph()
    g.calls, g.answers = [], {}

    def fetch(method, url, headers=None, data=None, safe=True, raw=False):
        parts = urlsplit(url)
        path = unquote(parts.path).removeprefix("/v1.0/")
        g.calls.append((method, f"{path}?{unquote(parts.query)}", json.loads(data) if data else None, safe, headers))
        assert parts.hostname == "graph.microsoft.com" or not headers  # the sign-in goes nowhere else
        answer = g.answers.get(f"{method} {path}", b"" if raw else {})
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(oauth, "fetch", fetch)
    return g


def wrote(graph):
    return [c for c in graph.calls if c[0] != "GET"]


# ---- signing in ------------------------------------------------------------------------------------

def test_connect_asks_for_the_app_once_and_has_no_secret(browser, fake_google, vault, monkeypatch, capsys):  # noqa: F811
    from rich.prompt import Prompt

    asked = []
    monkeypatch.setattr(Prompt, "ask", lambda words, **k: asked.append(words) or f" {APP} ")
    fake_google.scopes = "https://graph.microsoft.com/Mail.ReadWrite mail.send openid"  # as Microsoft writes them
    assert cli.main(["connect", "outlook"]) == 0
    assert "docs/connect/microsoft.md" in capsys.readouterr().out.replace("\n", "")
    q, sent = browser.asked, fake_google.asked[0]
    assert q["redirect_uri"].startswith("http://localhost:") and sent["redirect_uri"] == q["redirect_uri"]
    assert set(q["scope"].split()) == {"offline_access", *outlook.CONNECTOR.scopes} and "client_secret" not in sent and sent["client_id"] == APP
    assert connectors.granted("outlook") == [outlook.MAIL, outlook.SEND] and "outlook_send" in tools.TOOLS and "outlook_add" not in tools.TOOLS
    fake_google.scopes = "Files.Read"
    assert cli.main(["connect", "onedrive"]) == 0 and len(asked) == 1  # the same app
    assert "take him off at" not in connectors.disconnect("outlook") and "account.live.com" in connectors.disconnect("onedrive")


def test_an_app_id_that_isnt_one():
    with pytest.raises(tools.ToolError, match="Application \\(client\\) ID"):
        microsoft.MICROSOFT.save_client("my secret value")
    assert not microsoft.MICROSOFT.client_id()


def test_the_rights_are_the_small_ones():
    assert not any(s.endswith(".All") or s.startswith("Files.ReadWrite") for c in SERVICES for s in c.scopes)


def token(name, refresh="r1", **more):
    return json.dumps({"refresh_token": refresh, "scopes": list(connectors.get(name).scopes), "id": "one", **more})


def test_each_new_refresh_token_is_kept_and_a_yes_stays_good(fake_google, vault, monkeypatch):  # noqa: F811
    vault["toby", "outlook"] = token("outlook")
    before = details._account("outlook_send")
    assert microsoft.MICROSOFT.access_token("outlook") == "access-1" and fake_google.asked[0]["refresh_token"] == "r1"
    assert vault_mod.sign_in("outlook")["refresh_token"] == "refresh-1" and details._account("outlook_send") == before
    monkeypatch.setattr(company.time, "time", lambda t=time.time(): t + 3600)
    assert microsoft.MICROSOFT.access_token("outlook") == "access-2" and fake_google.asked[1]["refresh_token"] == "refresh-1"
    vault["toby", "outlook"] = token("outlook", id="two")
    assert details._account("outlook_send") != before  # another sign-in is another account


def test_disconnected_while_a_new_token_was_on_its_way_stays_disconnected(vault, monkeypatch):
    vault["toby", "outlook"] = token("outlook")

    def answer(*a, **k):
        vault.pop(("toby", "outlook"))  # in another window
        return {"access_token": "a", "refresh_token": "r2"}

    monkeypatch.setattr(oauth, "token", answer)
    microsoft.MICROSOFT.access_token("outlook")
    assert not connectors.granted("outlook")


def test_a_token_that_another_window_already_used(vault, monkeypatch):
    vault["toby", "outlook"] = token("outlook")

    def answer(url, refresh_token, **k):
        if refresh_token == "r1":
            vault["toby", "outlook"] = token("outlook", "r2")
            raise oauth.ApiError(400, "invalid_grant", "used")
        return {"access_token": "a"}

    monkeypatch.setattr(oauth, "token", answer)
    assert microsoft.MICROSOFT.access_token("outlook") == "a" and connectors.granted("outlook")


def test_a_sign_in_too_long_for_one_entry_goes_in_pieces(vault):
    long = token("outlook", "x" * 3000)
    vault_mod.put("outlook", long)
    assert vault_mod.get("outlook") == long and max(map(len, vault.values())) <= 1280 and len(vault) == 4
    vault_mod.put("outlook", long + " ")
    assert vault_mod.get("outlook") == long + " " and len(vault) == 4  # the old pieces are gone
    vault_mod.put("outlook", "short")
    assert vault_mod.get("outlook") == "short" and len(vault) == 1
    vault_mod.put("outlook", long)
    vault_mod.delete("outlook")
    assert not vault


# ---- mail ----------------------------------------------------------------------------------------

def test_search_and_read_a_mail(graph, assistant, events):
    graph.answers["GET me/messages"] = {"value": [{"id": LONG, "from": SAM, "subject": "Trip", "receivedDateTime": "2026-12-30T10:00:00Z", "isRead": False}]}
    line = assistant.run_tool("outlook_search", {"query": 'from:sam "big trip"'})
    short = line.split("id=")[1].split(" ")[0]
    assert line.startswith("UNREAD id=") and "| Sam <sam@example.com> | Trip" in line and LONG not in line
    assert '$search="from:sam \\"big trip\\""' in graph.calls[0][1]
    graph.answers[f"GET me/messages/{LONG}"] = {"from": SAM, "toRecipients": [SAM], "subject": "Trip", "receivedDateTime": "2026-12-30T10:00:00Z",
                                                "body": {"content": "Bring a coat.\r\n\r\n\r\nSam"}, "hasAttachments": True}
    graph.answers[f"GET me/messages/{LONG}/attachments"] = {"value": [{"name": "map.pdf"}]}
    said = assistant._ai_step("outlook_read", {"id": short})
    assert "Attachments: map.pdf" in said and "Bring a coat.\nSam" in said and carry.get(1).value == "Bring a coat.\nSam"
    assert "outlook.body-content-type" in graph.calls[1][4]["Prefer"] and "confirm" not in events.kinds()
    assert "outlook_search gives the ids" in assistant.run_tool("outlook_read", {"id": "nope"})


def test_the_inbox_and_what_is_unread(graph, assistant):
    assert assistant.run_tool("outlook_search", {}) == "no messages found"
    assistant.run_tool("outlook_search", {"unread": True, "limit": 99})
    assert "$orderby=receivedDateTime desc" in graph.calls[0][1] and "$filter" not in graph.calls[0][1]
    assert "$filter=receivedDateTime ge 1990-01-01T00:00:00Z and isRead eq false" in graph.calls[1][1] and "$top=10" in graph.calls[1][1]
    read = {"id": "a", "receivedDateTime": "2026-12-30T10:00:00Z", "isRead": True}
    graph.answers["GET me/messages"] = {"value": [read, {**read, "id": "b", "isRead": False}]}
    assert assistant.run_tool("outlook_search", {"query": "x", "unread": True}).count("id=") == 1


MAIL = {"to": "Mum <sam@example.com>", "subject": "Trip", "body": "Bring a coat.", "cc": "alex@example.com"}


def test_sending_asks_and_shows_the_real_address(graph, assistant, events):
    assistant.cfg.update(write_actions="auto", permissions={"outlook_send": "auto", "outlook_draft": "auto", "outlook_add": "auto"})
    events.allow = False
    for name, args in (("outlook_send", MAIL), ("outlook_draft", MAIL), ("outlook_add", {"title": "Lunch", "start": "2026-12-31"})):
        assert "declined" in assistant.run_tool(name, args)
    assert graph.calls == [] and 'send an email from Outlook to sam@example.com, alex@example.com, subject "Trip", saying "Bring a coat."' in events.log[0][1]
    assert "Mum" not in str(details.rows("outlook_send", MAIL))
    events.allow = True
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    graph.answers["GET me/mailFolders/sentitems/messages"] = {"value": [{"subject": "Trip", "toRecipients": [SAM], "sentDateTime": now}]}
    assert assistant.run_tool("outlook_send", MAIL) == "sent to sam@example.com, alex@example.com"
    (_, path, body, safe, _), = wrote(graph)
    assert path == "me/sendMail?" and not safe and body["message"]["toRecipients"] == [{"emailAddress": {"address": "sam@example.com"}}]
    assert body["message"]["body"] == {"contentType": "Text", "content": "Bring a coat."} and body["message"]["bccRecipients"] == []


def test_a_mail_that_isnt_in_sent_items_yet_is_no_failure(graph, assistant):
    assert not assistant.run_tool("outlook_send", MAIL).startswith("error")  # else he'd send it again
    assert "isn't an email address" in assistant.run_tool("outlook_send", {**MAIL, "to": "Sam"}) and len(wrote(graph)) == 1


def test_a_draft(graph, assistant):
    graph.answers.update({"POST me/messages": {"id": LONG}, f"GET me/messages/{LONG}": {"id": LONG}})
    assert "has not been sent" in assistant.run_tool("outlook_draft", MAIL) and wrote(graph)[0][1] == "me/messages?"
    graph.answers[f"GET me/messages/{LONG}"] = oauth.ApiError(404, "ErrorItemNotFound", "gone")
    assert assistant.run_tool("outlook_draft", MAIL).startswith(f"error: {verify.MISSED}")


# ---- calendar ------------------------------------------------------------------------------------

def utc(text):
    """A local time as Microsoft writes it."""
    from toby.connectors.links import when

    return {"dateTime": time.strftime("%Y-%m-%dT%H:%M:%S.0000000", time.gmtime(when(text).timestamp())), "timeZone": "UTC"}


def test_the_agenda(graph, assistant):
    def event(title, a, b, **more):
        return {"subject": title, "start": utc(a), "end": utc(b), **more}

    def whole(title, a, b):
        return {"subject": title, "isAllDay": True, "start": {"dateTime": f"{a}T00:00:00.0000000"}, "end": {"dateTime": f"{b}T00:00:00.0000000"}}

    graph.answers["GET me/calendarView"] = {"value": [
        whole("The day before", "2026-12-30", "2026-12-31"), whole("Holiday", "2026-12-31", "2027-01-01"), whole("The day after", "2027-01-01", "2027-01-02"),
        event("Dentist", "2026-12-31T09:00", "2026-12-31T09:30", location={"displayName": "Main Street"}),
        event("Off", "2026-12-31T10:00", "2026-12-31T11:00", isCancelled=True),
        event("No", "2026-12-31T10:00", "2026-12-31T11:00", responseStatus={"response": "declined"})], "@odata.nextLink": f"{microsoft.GRAPH}more"}
    graph.answers["GET more"] = {"value": [event("Party", "2026-12-31T20:00", "2026-12-31T23:00")], "@odata.nextLink": "https://elsewhere.example/x"}
    assert assistant.run_tool("outlook_agenda", {"day": "2026-12-31"}).splitlines() == [
        "Thu 31 Dec all day Holiday", "Thu 31 Dec 09:00-09:30 Dentist @ Main Street", "Thu 31 Dec 20:00-23:00 Party"]


def test_add_an_event_and_take_it_out_again(graph, assistant, events):
    from toby import buddy

    graph.answers.update({"POST me/events": {"id": "e1"}, "GET me/events/e1": {"id": "e1"}})
    assert assistant.run_tool("outlook_add", {"title": "Dentist", "start": "2026-12-31T09:00"}) == "added 'Dentist' on Thu 31 Dec 09:00-10:00"
    assert 'add "Dentist" to your Outlook calendar on Thu 31 Dec 09:00-10:00' in events.log[0][1]
    body = wrote(graph)[0][2]
    assert body["start"]["dateTime"] == utc("2026-12-31T09:00")["dateTime"][:19] and body["start"]["timeZone"] == "UTC" and "attendees" not in body
    assert "outlook_add" in buddy.CAN_UNDO
    outlook.take_out("e1")
    assert wrote(graph)[-1][:2] == ("DELETE", "me/events/e1?")
    assistant.run_tool("outlook_add", {"title": "Holiday", "start": "2026-12-31"})
    body = wrote(graph)[-1][2]
    assert body["isAllDay"] and (body["start"]["dateTime"], body["end"]["dateTime"]) == ("2026-12-31T00:00:00", "2027-01-01T00:00:00")


# ---- OneDrive ------------------------------------------------------------------------------------

LINK = "https://files.example/one-time"


def drive_file(graph, name, content, **more):
    graph.answers["GET me/drive/items/01ABCDEF"] = {"id": "01ABCDEF", "name": name, "size": len(content), "file": {}, "@microsoft.graph.downloadUrl": LINK, **more}
    graph.answers["GET /one-time"] = content


def test_find_and_read_a_file(graph, assistant, events):
    graph.answers["GET me/drive/root/search(q='sam''s trip')"] = {"value": [
        {"id": "01ABCDEF", "name": "trip.txt", "file": {}, "lastModifiedDateTime": "2026-12-30T10:00:00Z"}, {"id": "02", "name": "Trips", "folder": {}}]}
    lines = assistant.run_tool("onedrive_find", {"query": "sam's trip"}).splitlines()
    assert lines[0] == "id=01ABCDEF | file | trip.txt | changed 2026-12-30" and "| folder | Trips" in lines[1]
    drive_file(graph, "trip.txt", b"Bring a coat.")
    assert "Bring a coat." in assistant._ai_step("onedrive_read", {"file": "01ABCDEF"}) and carry.get(1).source == "OneDrive"
    assert graph.calls[-1][4] is None and "confirm" not in events.kinds()  # the sign-in doesn't go to the download address
    drive_file(graph, "film.mp4", b"x")
    assert "can't read film.mp4" in assistant.run_tool("onedrive_read", {"file": "01ABCDEF"})
    for bad in ("../me", "a/b/c/d", "a?b"):
        assert "isn't a OneDrive file" in assistant.run_tool("onedrive_read", {"file": bad})


def test_save_a_file_after_a_yes(graph, assistant, events, monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path)
    drive_file(graph, "trip.txt", b"Bring a coat.")
    (tmp_path / "trip.txt").write_text("mine")
    events.allow = False
    assert "declined" in assistant.run_tool("onedrive_fetch", {"file": "01ABCDEF"}) and len(list(tmp_path.iterdir())) == 1
    assert "save “trip.txt” from OneDrive in your Downloads" in events.log[-1][1]
    events.allow = True
    assert "trip (2).txt" in assistant.run_tool("onedrive_fetch", {"file": "01ABCDEF"})
    assert (tmp_path / "trip.txt").read_text() == "mine" and (tmp_path / "trip (2).txt").read_bytes() == b"Bring a coat."


@pytest.mark.parametrize("name, kept", [("..\\..\\evil.bat", "_.._evil.bat"), ("con.txt", "_con.txt"), ("a:b.txt", "a_b.txt"), ("..", "file")])
def test_a_name_from_outside_stays_in_downloads(graph, monkeypatch, tmp_path, name, kept):
    monkeypatch.setattr(tools, "known_folder", lambda _: tmp_path)
    drive_file(graph, name, b"x")
    onedrive.onedrive_fetch("01ABCDEF", name)
    assert [p.name for p in tmp_path.iterdir()] == [kept]


def test_a_file_that_changed_its_name_after_the_yes_isnt_saved(graph, monkeypatch, tmp_path):
    monkeypatch.setattr(tools, "known_folder", lambda _: tmp_path)
    drive_file(graph, "other.exe", b"x")
    with pytest.raises(tools.ToolError, match="called other.exe now"):
        onedrive.onedrive_fetch("01ABCDEF", "trip.txt")
    drive_file(graph, "film.mp4", b"x", size=oauth.BIGGEST + 1)
    with pytest.raises(tools.ToolError, match="too big"):
        onedrive._named({"file": "01ABCDEF"})
    assert not list(tmp_path.iterdir())


# ---- Teams ---------------------------------------------------------------------------------------

def person(name, id="", mail=""):
    return {"displayName": name, "userId": id or name, "email": mail}


ME = person("Kim", "me")
CHATS = [{"id": "19:sam@unq", "chatType": "oneOnOne", "members": [ME, person("Sam Miller", mail="sam@example.com")],
          "lastMessagePreview": {"createdDateTime": "2026-12-30T10:00:00.12Z", "from": {"user": {"displayName": "Sam Miller"}},
                                 "body": {"contentType": "html", "content": "<p>Are you <b>coming</b>?</p>"}}},
         {"id": "19:alex1@unq", "chatType": "oneOnOne", "members": [ME, person("Alex Reed", mail="alex.r@example.com")]},
         {"id": "19:alex2@unq", "chatType": "oneOnOne", "members": [ME, person("Alex Stone", mail="alex.s@example.com")]},
         {"id": "19:g@thread", "chatType": "group", "topic": "Trip", "members": [ME, person("Sam Miller"), person("Alex Reed")]}]


@pytest.fixture
def team(graph):
    graph.answers.update({"GET me": {"id": "me"}, "GET me/chats": {"value": CHATS}})
    return graph


def test_teams_chats(team, assistant):
    lines = assistant.run_tool("teams_find", {}).splitlines()
    assert len(lines) == 4 and lines[0].endswith("Sam Miller: Are you coming?")
    assert lines[3] == "the group Trip" and "Kim" not in "".join(lines)
    assert assistant.run_tool("teams_find", {"query": "coming"}).count("\n") == 0


def test_read_a_teams_chat(team, assistant):
    team.answers["GET me/chats/19:sam@unq/messages"] = {"value": [
        {"createdDateTime": "2026-12-30T10:01:00Z", "from": {"user": {"displayName": "Kim"}}, "body": {"contentType": "text", "content": "Yes"}},
        {"messageType": "systemEventMessage"}, {"deletedDateTime": "2026-12-30T10:01:00Z"},
        {"createdDateTime": "2026-12-30T10:00:00Z", "from": {"user": {"displayName": "Sam Miller"}}, "body": {"contentType": "html", "content": "<p>Coming?</p>"}}]}
    said = assistant._ai_step("teams_read", {"chat": "sam"}).splitlines()
    assert said[-2].endswith("Sam Miller: Coming?") and said[-1].endswith("Kim: Yes") and carry.get(1).source == "Teams"


def test_a_teams_message_goes_to_the_chat_you_said_yes_to(team, assistant, events):
    assistant.cfg.update(write_actions="auto", permissions={"teams_send": "auto"})
    events.allow = False
    assert "declined" in assistant.run_tool("teams_send", {"to": "Sam", "text": "I'm late <b>"}) and not wrote(team)
    assert "send a message to “Sam Miller (sam@example.com)” on Teams, saying \"I'm late <b>\"" in events.log[-1][1]
    events.allow = True
    team.answers.update({"POST chats/19:sam@unq/messages": {"id": "1"}, "GET chats/19:sam@unq/messages/1": {"id": "1"}})
    assert assistant.run_tool("teams_send", {"to": "Sam", "text": "I'm late <b>"}).startswith("sent to Sam Miller")
    (_, _, body, safe, _), = wrote(team)
    assert body == {"body": {"contentType": "text", "content": "I'm late <b>"}} and not safe


@pytest.mark.parametrize("to, why", [("Alex", "Ask the user which one"), ("Robin", "there's no 'Robin'")])
def test_never_a_guess_who(team, assistant, events, to, why):
    assert why in assistant.run_tool("teams_send", {"to": to, "text": "Hi"}) and not wrote(team) and "confirm" not in events.kinds()


# ---- all of them ---------------------------------------------------------------------------------

@pytest.mark.parametrize("name, args", [("outlook_send", MAIL), ("outlook_draft", MAIL), ("outlook_add", {"title": "a", "start": "2026-12-31"}),
                                        ("teams_send", {"to": "Sam", "text": "Hi"})])
def test_nothing_is_sent_twice(team, assistant, monkeypatch, name, args):
    fetch = oauth.fetch

    def lost(method, *a, **k):
        got = fetch(method, *a, **k)
        if method == "POST":
            raise tools.ToolError("it may or may not have gone through")
        return got

    monkeypatch.setattr(oauth, "fetch", lost)
    assert "may or may not" in assistant.run_tool(name, args) and len(wrote(team)) == 1


def test_no_token_in_what_the_ai_sees_or_in_a_file(team, assistant):
    said = "".join(assistant.run_tool(n, a) for n, a in (("outlook_search", {}), ("teams_find", {}), ("outlook_send", MAIL)))
    on_disk = "".join(p.read_text("utf-8", "replace") for p in config.HOME.rglob("*") if p.is_file())
    assert "secret-token" not in said + on_disk
