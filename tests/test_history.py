"""Jobs from before, and running one again."""

# ruff: noqa: F811  (pytest fixtures are used by name)

from types import SimpleNamespace as NS

import pytest
from test_overlay import hud_ov, ov, submit, wait_until  # noqa: F401  (fixtures)

from toby import chat, history, tasks


def job(text="sort my bills", status="done", **more):
    return tasks.Task(1, text, status=status, **{"steps": [["a", True, ""]], "started": 10.0, "finished": 70.0, "tokens": 50, **more})


def test_finished_jobs_are_kept_newest_first():
    history.remember(job("one"))
    history.remember(job("two", status="failed"))
    history.remember(job("ONE", finished=99.0))
    assert [(e["text"], e["status"]) for e in history.past()] == [("ONE", "done"), ("two", "failed")]
    assert history.past()[1]["seconds"] == 60 and history.past()[1]["tokens"] == 50
    history.forget(history.past()[0]["id"])
    assert [e["text"] for e in history.past()] == ["two"]


@pytest.mark.parametrize("no", [job(status="cancelled"), job(steps=[]), job(secret="s"), job(chat.HIDDEN), job(work=print)])
def test_private_and_small_things_are_not_kept(no):
    history.remember(no)
    assert history.past() == []


def test_only_so_many(monkeypatch):
    monkeypatch.setattr(history, "KEEP", 3)
    for n in range(5):
        history.remember(job(f"job {n}"))
    assert [e["text"] for e in history.past()] == ["job 4", "job 3", "job 2"]


def test_the_bar_remembers_what_it_did(ov, pc):
    submit(ov, "open spotify")
    assert wait_until(ov, lambda: not ov.busy)
    submit(ov, "hello")
    assert wait_until(ov, lambda: not ov.busy)
    assert [e["text"] for e in history.past()] == ["open spotify"]


def test_off_the_record_leaves_nothing(ov, monkeypatch):
    monkeypatch.setattr(chat, "reply", lambda text, brain: "ok")
    submit(ov, "just between us")
    submit(ov, "open spotify")
    assert wait_until(ov, lambda: not ov.busy)
    assert history.past() == [] and not history.TASKS_FILE.exists()


# ---- "do the report one again" ----------------------------------------------------------------------------

@pytest.fixture
def before():
    for text in ("Make the May report from my notes", "find a flight to Goa", "find a hotel in Goa"):
        history.remember(job(text))


@pytest.mark.parametrize("said, got", [
    ("do the report one again", ("Make the May report from my notes", "")),
    ("run the one about hotel again", ("find a hotel in Goa", "")),
    ("do the report one again but for june", ("Make the May report from my notes", "for june")),
    ("do the report one again, with more detail", ("Make the May report from my notes", "more detail")),
    ("do the goa one again", None),  # two fit: the AI asks which
    ("do the pizza one again", None), ("do the dishes again", None), ("open the report", None)])
def test_which_job_you_mean(before, said, got):
    assert history.asked_again(said) == got


def test_by_its_number():
    old = job("open spotify")
    runner = NS(get=lambda n: old if n == 1 else None)
    assert history.asked_again("run task 1 again", runner) == ("open spotify", "")
    assert history.asked_again("run task 2 again", runner) is None and history.asked_again("run task 1 again") is None


def test_it_runs_the_old_request(before, assistant, monkeypatch):
    asked = []
    monkeypatch.setattr(assistant.brain, "ask", lambda text: asked.append(text) or "ok")
    mine = tasks.Task(9, "do the report one again")
    monkeypatch.setattr(tasks._local, "task", mine, raising=False)
    assistant.handle("Do the report one again.")
    assert asked == ["Make the May report from my notes"] == [mine.text]
    assistant.handle("do the report one again but for June")
    assert asked[-1] == "Make the May report from my notes (this time: for June)"


# ---- the Tasks page ------------------------------------------------------------------------------------------

def test_after_a_restart_only_the_old_jobs_are_there(hud_ov):
    history.remember(job("sort my bills"))
    h = hud_ov.hud
    h.set_page("tasks")
    h._frame()
    seen = [h.c.itemcget(i, "text") for i in h.c.find_all() if h.c.type(i) == "text"]
    assert "sort my bills" in seen and seen.count("Nothing here.") == 4  # the other four columns


def test_rerun_change_and_forget_on_the_tasks_page(hud_ov, monkeypatch):
    history.remember(job("sort my bills", status="failed"))
    hud_ov.runner.tasks += [job("open spotify"), tasks.Task(2, chat.HIDDEN, status="done"),
                            tasks.Task(3, "Rule: x", status="done", work=print)]
    history.remember(hud_ov.runner.tasks[0])
    h, clicks, sent = hud_ov.hud, {}, []
    h.set_page("tasks")
    monkeypatch.setattr(h, "_bind_once", lambda tag, act: clicks.__setitem__(tag, act))
    monkeypatch.setattr(hud_ov, "_submit", sent.append)
    h._frame()
    old = next(e["id"] for e in history.past() if e["text"] == "sort my bills")
    assert {t for t in clicks if t.startswith("rerun_")} == {"rerun_t1", f"rerun_{old}"}  # each job once; no private ones
    clicks["rerun_t1"]()
    clicks[f"rerun_{old}"]()
    assert sent == ["open spotify", "sort my bills"]
    clicks[f"change_{old}"]()
    assert h.entry.get() == "sort my bills" and h.page == "overview" and len(sent) == 2
    clicks[f"x_past:{old}"]()
    assert [e["text"] for e in history.past()] == ["open spotify"]
