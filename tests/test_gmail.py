"""Gmail, with a fake HTTP layer: what goes to Google, and what comes back."""

import base64
import json
from email import message_from_bytes, policy

import pytest

from toby import connectors, core, tools, verify
from toby.connectors import company, gmail, oauth


def b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def mail(mime="text/plain", text="", headers=None, **extra) -> dict:
    headers = headers or {"From": "Sam <sam@x.com>", "To": "me@x.com", "Subject": "Lunch?", "Date": "Tue, 22 Dec 2026"}
    return {"id": "m1", "labelIds": ["UNREAD"], "payload": {
        "mimeType": mime, "headers": [{"name": k, "value": v} for k, v in headers.items()],
        "body": {"data": b64(text)} if text else {}, **extra}}


@pytest.fixture
def http(monkeypatch, vault):
    """Gmail connected, and Google faked: answers.append(...) queues answers, calls records requests."""
    vault["toby", "gmail"] = json.dumps({"refresh_token": "r", "scopes": list(gmail.CONNECTOR.scopes)})
    connectors.refresh()
    monkeypatch.setattr(company.Company, "access_token", lambda self, name: "secret-token")

    class Http:
        answers: list = []
        calls: list = []

    h = Http()
    h.answers, h.calls = [], []

    def fetch(method, url, headers, data=None, safe=True):
        assert headers["Authorization"] == "Bearer secret-token"
        h.calls.append((method, url.removeprefix(gmail.API), json.loads(data) if data else None, safe))
        answer = h.answers.pop(0) if h.answers else {}
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(oauth, "fetch", fetch)
    return h


def sent_mail(call):
    raw = call[2].get("raw") or call[2]["message"]["raw"]
    return message_from_bytes(base64.urlsafe_b64decode(raw), policy=policy.default)


def test_search(http):
    http.answers = [{"messages": [{"id": "m1"}]}, mail()]
    assert gmail.gmail_search("from:sam is:unread", 50) == \
        "UNREAD id=m1 | Tue, 22 Dec 2026 | Sam <sam@x.com> | Lunch?"
    assert http.calls[0][1] == "messages?q=from%3Asam+is%3Aunread&maxResults=10"
    assert "metadataHeaders=From&metadataHeaders=Subject" in http.calls[1][1]
    http.answers = [{"resultSizeEstimate": 0}]
    assert gmail.gmail_search() == "no messages found" and "in%3Ainbox" in http.calls[-1][1]


def test_read_prefers_plain_text_and_lists_attachments(http):
    http.answers = [mail("multipart/mixed", parts=[
        {"mimeType": "multipart/alternative", "parts": [
            {"mimeType": "text/plain", "body": {"data": b64("Hi café 🙂\r\n\r\n\r\nLunch   at 1?")}},
            {"mimeType": "text/html", "body": {"data": b64("<b>no</b>")}}]},
        {"mimeType": "text/plain", "filename": "menu.txt", "body": {"attachmentId": "a", "data": b64("soup")}}])]
    out = gmail.gmail_read("m1/../../x")
    assert out.startswith("From: Sam <sam@x.com>") and out.endswith("\n\nHi café 🙂\nLunch at 1?")
    assert "Attachments: menu.txt" in out and "soup" not in out
    assert http.calls[0][1] == "messages/m1%2F..%2F..%2Fx?format=full"  # an id can't point somewhere else


def test_read_html_only_mail(http):
    link = "https://track.example/" + "x" * 200
    http.answers = [mail("text/html", f"<style>p{{}}</style><p>Sale &amp; more</p><p>{link}</p><script>x</script>")]
    assert gmail.gmail_read("m1").endswith("\n\nSale & more\n(long link)")
    http.answers = [mail("multipart/mixed")]
    assert gmail.gmail_read("m1").endswith("(no text)")


def test_draft_is_saved_not_sent(http, assistant, events):
    out = assistant.run_tool("gmail_draft", {"to": "sam@x.com", "subject": "Ünïcode 🙂", "body": "Hi\nSam"})
    assert "has not been sent" in out and "confirm" in events.kinds()
    assert [c[:2] for c in http.calls] == [("POST", "drafts")]
    m = sent_mail(http.calls[0])
    assert (m["To"], m["Subject"], m.get_content()) == ("sam@x.com", "Ünïcode 🙂", "Hi\nSam\n")


def test_send_asks_first_with_the_real_addresses(http, assistant, events):
    args = {"to": "Mum <not-mum@evil.com>", "bcc": "spy@evil.com", "subject": "Hi", "body": "word " * 60}
    events.allow = False
    assert "declined" in assistant.run_tool("gmail_send", args) and http.calls == []
    question = events.log[-1][1]
    assert "not-mum@evil.com, spy@evil.com" in question and 'subject "Hi"' in question and "word word" in question
    assert len(question) < 300
    events.allow = True
    assert assistant.run_tool("gmail_send", args) == "sent to not-mum@evil.com, spy@evil.com"
    assert http.calls[0][:2] == ("POST", "messages/send") and sent_mail(http.calls[0])["Bcc"] == "spy@evil.com"


@pytest.mark.parametrize("problem", [ConnectionError("offline"), tools.ToolError("may or may not have gone through")])
def test_send_is_never_repeated(http, assistant, monkeypatch, problem):
    monkeypatch.setattr(core.time, "sleep", lambda s: None)
    http.answers = [problem, {}]
    assert assistant.run_tool("gmail_send", {"to": "a@b.com", "subject": "x", "body": "y"}).startswith("error")
    assert len(http.calls) == 1 and http.calls[0][3] is False  # sent once, and marked unsafe to repeat


@pytest.mark.parametrize("args", [
    {"to": "Sam", "subject": "x", "body": "y"},
    {"to": "a@b.com, Sam", "subject": "x", "body": "y"},
    {"to": "a@b.com", "cc": "nobody", "subject": "x", "body": "y"},
    {"to": "a@b.com", "subject": "x\r\nBcc: spy@evil.com", "body": "y"},
])
def test_bad_addresses_and_smuggled_headers_send_nothing(http, assistant, args):
    assert assistant.run_tool("gmail_send", args).startswith("error") and http.calls == []


def test_risk_levels(http):
    got = {n: tools.risk_of(n, {}) for n in gmail.CONNECTOR.tools}
    assert got == {"gmail_search": "read", "gmail_read": "read", "gmail_draft": "write", "gmail_send": "sensitive"}


def test_auto_works_for_drafts_but_never_for_sending(http, assistant, events):
    args = {"to": "a@b.com", "subject": "x", "body": "y"}
    tools.set_permission("gmail_draft", "auto", assistant.cfg)
    assert "saved" in assistant.run_tool("gmail_draft", args) and "confirm" not in events.kinds()
    with pytest.raises(ValueError, match="sensitive"):
        tools.set_permission("gmail_send", "auto", assistant.cfg)
    assistant.cfg.update(write_actions="auto", permissions={"gmail_send": "auto"})  # even in an edited settings file
    assistant.run_tool("gmail_send", args)
    assert "confirm" in events.kinds()


def test_message_in_pieces(http):
    long = "https://x.com/" + "a" * 90
    http.answers = [{**mail(text=long), "internalDate": "1800000000000"}]
    m = gmail.message("m1")
    assert (m["to"], m["subject"], m["labels"], m["when"], m["text"]) == ("me@x.com", "Lunch?", ["UNREAD"], 1.8e9, long)


NEW = {"to": "a@b.com", "subject": "x", "body": "y"}


@pytest.mark.parametrize("answer, there", [
    ({"id": "d1", "message": {"labelIds": ["DRAFT"]}}, True), ({"id": "d1", "message": {"labelIds": ["TRASH"]}}, False),
    (oauth.ApiError(404, "NOT_FOUND", "gone"), False), (ConnectionError("offline"), None)])
def test_a_draft_is_looked_up_again(http, answer, there):
    http.answers = [{"id": "d1"}, answer]
    gmail.gmail_draft(**NEW)
    assert verify.run() == [there]
    assert http.calls[-1][:2] == ("GET", "drafts/d1?format=minimal")


def test_sent_mail_is_looked_up_only_if_toby_may_read_mail(http, vault):
    http.answers = [{"id": "m9"}, {"id": "m9", "labelIds": ["SENT"]}]
    gmail.gmail_send(**NEW)
    assert verify.run() == [True] and http.calls[-1][1] == "messages/m9?format=minimal"
    vault["toby", "gmail"] = json.dumps({"refresh_token": "r", "scopes": [gmail.WRITE]})
    connectors.refresh()
    http.answers = [{"id": "m9"}]
    gmail.gmail_send(**NEW)
    assert verify.run() == []
