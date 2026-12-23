"""Jobs from before, and running one again."""

# ruff: noqa: F811  (pytest fixtures are used by name)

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
