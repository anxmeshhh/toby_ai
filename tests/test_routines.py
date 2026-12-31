"""Look at a routine, try it without effect, change it, delete it. And it never presses Send itself."""

import datetime as dt
import time

import pytest
from test_showme import app, desk, toby  # noqa: F401  (fixtures)

from toby import buddy, private, recipes, reminders, routines, tasks, work, wrap


def click(button):
    return ["click_button", {"button": button, "window": "notepad", "shown": True}]


@pytest.fixture
def hand_in(toby, app):  # noqa: F811
    """A routine: File, then Export, then Submit, then OK."""
    toby.cfg["write_actions"] = "auto"
    toby.brain.ask = lambda text: pytest.fail(f"asked the AI: {text}")
    app.names.append("Submit")
    assert recipes.keep("Hand in my assignment", [click("Export"), click("Submit"), click("OK")])
    buddy.take_undo()
    return app


def test_he_prepares_it_and_stops_before_submit(toby, hand_in, events):  # noqa: F811
    said, ok = toby.handle("hand in my assignment")
    assert ok and said == "Everything is ready. I stopped before “Submit”: look it over, then press it yourself. After that 1 step is left."
    assert hand_in.pressed == ["Export"] and not [e for e in events.log if e[0] == "confirm"]  # not even asked


def test_look_and_try_press_nothing(toby, hand_in):  # noqa: F811
    said = toby.handle("What does hand in my assignment do?")[0]
    assert "has 3 steps" in said and "2. clicking “Submit”" in said and said.count("I stop before this one") == 1
    said = toby.handle("try hand in my assignment without doing it")[0]
    assert "I only looked" in said and "1. clicking “Export” in “notepad”: the button is there." in said and "here I'd stop" in said and "OK" not in said
    hand_in.names.remove("Export")
    assert "this wouldn't work now" in toby.handle("dry run of hand in my assignment")[0]
    assert hand_in.pressed == [] and "“Hand in my assignment”" in toby.handle("my routines")[0]


def test_change_and_delete_with_a_way_back(toby, hand_in):  # noqa: F811
    assert "no step 9" in toby.handle("remove step 9 from hand in my assignment")[0]
    said = toby.handle("remove step 2 from hand in my assignment")[0]
    assert said.startswith("Step 2 is out: clicking “Submit”") and "has 2 steps" in said
    assert buddy.undo()[1] and "has 3 steps" in toby.handle("what does hand in my assignment do")[0]
    assert "is deleted" in toby.handle("delete the routine hand in my assignment")[0] and recipes.saved() == {}
    assert buddy.undo()[1] and len(recipes.saved()) == 1


def test_other_requests_and_private_mode(hand_in):
    for text in ("delete the football routine", "what does my printer do", "remove step 2 from the recipe", "try the soup without doing it"):
        assert routines.understand(text) is None
    private.go()
    assert routines.understand("delete the routine hand in my assignment") == private.NO and recipes.saved()


@pytest.mark.parametrize("button, stops", [("Send", True), ("File > Share", True), ("Turn in", True), ("Place order", True), ("Check out", True),
                                           ("Export", False), ("Save As", False), ("Sender", False), ("OK", False)])
def test_where_he_stops(button, stops):
    assert bool(routines.stops_at("click_button", {"button": button})) == stops


def test_the_evening_review_has_it_all(cfg, monkeypatch):
    now, day = time.time(), dt.date.today()
    monkeypatch.setattr(work, "_all", lambda: {"C:/app": [{"folder": "C:/app", "started": now, "decided": ["use SQLite"], "next": "the login page.", "new": 1}]})
    ring = dt.datetime.combine(day + dt.timedelta(days=1), dt.time(9, 30)).timestamp()
    monkeypatch.setattr(reminders, "saved", lambda: [{"id": "1", "at": ring, "text": "call the bank"}, {"id": "2", "at": now + 9e5, "text": "later"}])
    buddy.record("saving 'a'", checked=[True])
    buddy.record("clicking “Export”", checked=[None])
    runner = tasks.Runner(None, None)
    runner.tasks.append(tasks.Task(3, "print the report", status="failed"))
    said = wrap.lines(cfg, wrap.still_open(runner)).splitlines()
    assert "1 of them I looked at again" in said[0] and "I couldn't check: clicking “Export”." in said[0]
    assert said[1:] == ["You decided: use SQLite.", "Still open: task 3, print the report (it didn't work).",
                        "Reminders tomorrow: 09:30 call the bank. Next in app: the login page."]
