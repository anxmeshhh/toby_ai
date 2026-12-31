"""Google Drive, Docs and Sheets: a pretend Google, no network, no real account."""

import json
from urllib.parse import unquote

import pytest

from toby import carry, connectors, tools, verify
from toby.connectors import company, drive, oauth

ID, SHEET = "1AbCdEfGhIjKlMnOpQrStUv", "1ShEeTShEeTShEeTShEeTSh"


@pytest.fixture
def cloud(monkeypatch, vault):
    """answers by "METHOD path"; a list answers one after the other. calls: (method, url, body, safe, headers)."""
    vault["toby", "drive"] = json.dumps({"refresh_token": "r", "scopes": list(drive.CONNECTOR.scopes)})
    connectors.refresh()
    monkeypatch.setattr(company.Company, "access_token", lambda self, name: "secret-token")

    class Cloud:
        answers: dict = {}
        calls: list = []

    c = Cloud()
    c.calls, c.answers = [], {
        f"GET /drive/v3/files/{ID}": {"id": ID, "name": "Trip", "mimeType": drive.DOC, "isAppAuthorized": True},
        f"GET /drive/v3/files/{SHEET}": {"id": SHEET, "name": "Budget", "mimeType": drive.SHEET, "isAppAuthorized": True}}

    def fetch(method, url, headers, data=None, safe=True, raw=False):
        path = "/" + url.split("/", 3)[3]
        c.calls.append((method, path, data, safe, headers))
        answer = c.answers.get(f"{method} {path.split('?')[0]}", b"" if raw else {})
        if isinstance(answer, Exception):
            raise answer
        assert isinstance(answer, bytes) is raw
        return answer

    monkeypatch.setattr(oauth, "fetch", fetch)
    return c


def wrote(cloud):
    return [c for c in cloud.calls if c[0] != "GET"]


def test_the_rights_are_the_small_ones():
    assert set(drive.CONNECTOR.scopes) == {drive.READ, drive.OWN} and drive.OWN.endswith("drive.file") and drive.READ.endswith("readonly")


def test_only_the_tools_you_allowed(vault):
    vault["toby", "drive"] = json.dumps({"refresh_token": "r", "scopes": [drive.READ]})
    connectors.refresh()
    assert "drive_read" in tools.TOOLS and not {"drive_make", "drive_add", "drive_share"} & tools.TOOLS.keys()


def test_find(cloud, assistant, events):
    cloud.answers["GET /drive/v3/files"] = {"files": [
        {"id": ID, "name": "Trip", "mimeType": drive.DOC, "modifiedTime": "2026-12-30T10:00:00Z", "ownedByMe": True},
        {"id": "x", "name": "a.pdf", "mimeType": "application/pdf", "ownedByMe": False, "owners": [{"displayName": "Sam"}]}]}
    assert assistant.run_tool("drive_find", {"query": "mom's \\ trip"}).splitlines() == [
        f"id={ID} | Google Doc | Trip | changed 2026-12-30", "id=x | file | a.pdf | changed  | from Sam"]
    asked = unquote(cloud.calls[0][1]).replace("+", " ")
    assert r"(name contains 'mom\'s \\ trip' or fullText contains 'mom\'s \\ trip')" in asked and "orderBy" not in asked
    assistant.run_tool("drive_find", {})
    assert "orderBy=modifiedTime desc" in unquote(cloud.calls[1][1]).replace("+", " ") and "confirm" not in events.kinds()


@pytest.mark.parametrize("name", [ID, f"https://docs.google.com/document/d/{ID}/edit?tab=t.0", f"https://drive.google.com/open?id={ID}"])
def test_read_a_doc(cloud, assistant, name):
    cloud.answers[f"GET /drive/v3/files/{ID}/export"] = "\ufeffBring a coat.\r\nCafé at 9".encode()
    said = assistant._ai_step("drive_read", {"file": name})
    assert said.endswith("Trip, a Google Doc\n\nBring a coat.\r\nCafé at 9") and carry.get(1).label == "Trip" and carry.get(1).source == "Google Drive"
    assert cloud.calls[1][1].endswith("mimeType=text%2Fplain")


def test_read_a_sheet_is_a_table_to_hand_on(cloud, assistant):
    cloud.answers[f"GET /drive/v3/files/{SHEET}/export"] = b'Lamp,30\r\n"Desk, big",120\r\n,\r\n'
    assert "Lamp,30" in assistant._ai_step("drive_read", {"file": SHEET})
    assert carry.get(1).kind == "table" and carry.get(1).value == (("Lamp", "30"), ("Desk, big", "120"))


def test_read_other_files_and_leave_nothing_behind(cloud, assistant, monkeypatch, tmp_path):
    monkeypatch.setattr(drive.files.tempfile, "tempdir", str(tmp_path))
    about = cloud.answers[f"GET /drive/v3/files/{ID}"]
    about.update(name="../../notes.txt", mimeType="text/plain", size="9")
    cloud.answers[f"GET /drive/v3/files/{ID}"] = about
    # the same path answers with the file itself when it's asked for that
    fetch = oauth.fetch
    monkeypatch.setattr(oauth, "fetch", lambda *a, raw=False, **k: b"Milk, eggs" if raw else fetch(*a, **k))
    assert assistant.run_tool("drive_read", {"file": ID}).endswith("Milk, eggs") and not list(tmp_path.iterdir())
    about["size"] = "6000000"
    assert "too big" in assistant.run_tool("drive_read", {"file": ID})
    about.update(name="film.mp4", size="9")
    assert "can't read film.mp4" in assistant.run_tool("drive_read", {"file": ID})
    about.update(name="Things", mimeType=drive.FOLDER)
    assert "is a folder" in assistant.run_tool("drive_read", {"file": ID})


@pytest.mark.parametrize("file", ["Trip", "../files", f"{ID}/../x", ""])
def test_only_an_id(cloud, file):
    with pytest.raises(tools.ToolError, match="isn't a Drive file"):
        drive.drive_read(file)
    assert cloud.calls == []


# ---- writing ------------------------------------------------------------------------------------

def test_a_new_doc_has_the_text_letter_for_letter(cloud, assistant, events):
    args = {"kind": "doc", "name": "Trip", "text": "Bring a coat.\n=1+1 & Café"}
    assistant.cfg.update(write_actions="auto", permissions={"drive_make": "auto"})
    events.allow = False
    assert "declined" in assistant.run_tool("drive_make", args) and cloud.calls == []
    assert 'make the Google doc "Trip" in your Drive, saying "Bring a coat. =1+1 & Café"' in events.log[-1][1]
    events.allow = True
    cloud.answers["POST /upload/drive/v3/files"] = {"id": ID, "webViewLink": "https://docs.google.com/d"}
    assert "https://docs.google.com/d" in assistant.run_tool("drive_make", args)
    (_, path, body, safe, headers), = wrote(cloud)
    edge = headers["Content-Type"].split("boundary=")[1]
    about, text = [part.split("\r\n\r\n", 1)[1].removesuffix("\r\n") for part in body.decode().split(f"--{edge}")[1:3]]
    assert "uploadType=multipart" in path and json.loads(about) == {"name": "Trip", "mimeType": drive.DOC} and text == args["text"] and not safe


def test_a_new_sheet_has_numbers_and_words_but_never_a_formula(cloud, assistant):
    cloud.answers["POST /v4/spreadsheets"] = {"spreadsheetId": SHEET, "spreadsheetUrl": "https://docs.google.com/s"}
    assert "https://docs.google.com/s" in assistant.run_tool("drive_make", {"kind": "sheet", "name": "Budget", "text": 'Lamp, "1,200", 007\n=IMPORTXML("x"),3.5'})
    rows = json.loads(wrote(cloud)[0][2])["sheets"][0]["data"][0]["rowData"]
    cells = [[c["userEnteredValue"] for c in r["values"]] for r in rows]
    assert cells[0] == [{"stringValue": "Lamp"}, {"numberValue": 1200}, {"stringValue": "007"}]
    assert cells[1][0]["stringValue"].startswith("=IMPORTXML") and cells[1][-1] == {"numberValue": 3.5} and "formulaValue" not in json.dumps(rows)


def test_add_to_a_doc_and_a_sheet(cloud, assistant, events):
    cloud.answers[f"GET /drive/v3/files/{ID}/export"] = b"Trip\nBring a coat."
    assert assistant.run_tool("drive_add", {"file": ID, "text": "Bring a coat."}) == "added to the end of Trip"
    assert "add to “Trip” in your Drive" in events.log[0][1]
    assert wrote(cloud)[0][1] == f"/v1/documents/{ID}:batchUpdate"
    assert json.loads(wrote(cloud)[0][2]) == {"requests": [{"insertText": {"text": "\nBring a coat.", "endOfSegmentLocation": {}}}]}
    cloud.answers[f"POST /v4/spreadsheets/{SHEET}/values/A1:append"] = {"updates": {"updatedRange": "'My Page'!A3:B4"}}
    cloud.answers[f"GET /v4/spreadsheets/{SHEET}/values/'My%20Page'!A3:B4"] = {"values": [["Pen", 2], ["=1+1", 1]]}
    assert assistant.run_tool("drive_add", {"file": SHEET, "text": "Pen,2\n=1+1,1"}) == "added 2 rows to Budget"
    assert "valueInputOption=RAW" in wrote(cloud)[1][1] and json.loads(wrote(cloud)[1][2]) == {"values": [["Pen", 2], ["=1+1", 1]]}
    cloud.answers[f"GET /drive/v3/files/{ID}/export"] = b"Trip"
    assert assistant.run_tool("drive_add", {"file": ID, "text": "More"}).startswith(f"error: {verify.MISSED}")


@pytest.mark.parametrize("name, more", [("drive_add", {"text": "x"}), ("drive_share", {"to": "sam@example.com"})])
def test_a_file_he_did_not_make_is_left_alone(cloud, assistant, events, name, more):
    cloud.answers[f"GET /drive/v3/files/{ID}"].update(isAppAuthorized=False, webViewLink="https://docs.google.com/d")
    said = assistant.run_tool(name, {"file": ID, **more})
    assert "files I made myself" in said and "https://docs.google.com/d" in said and not wrote(cloud) and "confirm" not in events.kinds()


def test_sharing_asks_with_the_file_the_address_and_what_they_can_do(cloud, assistant, events):
    args = {"file": ID, "to": "sam@example.com", "role": "writer"}
    assistant.cfg.update(write_actions="auto", permissions={"drive_share": "auto"})
    events.allow = False
    assert "declined" in assistant.run_tool("drive_share", args) and not wrote(cloud)
    assert "share “Trip” with sam@example.com, who can then edit it" in events.log[-1][1]
    events.allow = True
    where = f"/drive/v3/files/{ID}/permissions"
    cloud.answers.update({f"POST {where}": {"id": "p1"}, f"GET {where}": {"permissions": [{"id": "p1", "role": "writer"}]}})
    assert assistant.run_tool("drive_share", args).startswith("shared Trip with sam@example.com, who can edit it")
    assert json.loads(wrote(cloud)[0][2]) == {"type": "user", "role": "writer", "emailAddress": "sam@example.com"}


@pytest.mark.parametrize("to", ["Sam", "a@b.com, c@d.com", "anyone", "a@b.com\nx@y.com", "Sam <a@b.com>"])
def test_sharing_goes_to_one_real_address(cloud, assistant, to):
    assert "isn't one email address" in assistant.run_tool("drive_share", {"file": ID, "to": to}) and not wrote(cloud)


@pytest.mark.parametrize("name, args", [("drive_make", {"kind": "doc", "name": "a", "text": "b"}), ("drive_add", {"file": ID, "text": "b"}),
                                        ("drive_share", {"file": ID, "to": "sam@example.com"})])
def test_nothing_is_done_twice(cloud, assistant, monkeypatch, name, args):
    fetch = oauth.fetch

    def lost(method, *a, **k):
        got = fetch(method, *a, **k)
        if method == "POST":
            raise tools.ToolError("it may or may not have gone through")
        return got

    monkeypatch.setattr(oauth, "fetch", lost)
    assert "may or may not" in assistant.run_tool(name, args) and len(wrote(cloud)) == 1
