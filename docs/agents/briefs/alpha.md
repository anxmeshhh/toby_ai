# alpha: Phase 6a, steerable tasks

Read RULES.md (same folder) first. You push as **laylatechie** (already set up in this
worktree: commits are authored as laylatechie and pushes use its login). Branch:
`phase-6a/orchestrator`. Draft PR title: "Phase 6a: steer tasks by voice or text".

Already done (merged): task engine v2 in `toby/tasks.py` (#2, #3): states incl. paused,
`Runner.submit/cancel/pause/resume/redirect/prioritise/get`, `Task.inbox`, `checkpoint()`,
`holds_slot`, redirect notes reach the AI in `core.run_tool`. Read tasks.py fully.

## Checkpoint 1: issue #4 Orchestrator
New `toby/orchestrator.py`: a function like `route(text, runner) -> (kind, reply | None)`
that recognises, WITHOUT any AI call:
- status: "what are you working on / doing", "status", "what's running" → a short answer
  from the task table (running, needs your OK, paused, queued; numbers + short text;
  "Nothing running right now." when idle).
- cancel/stop: "cancel task 2", "stop 2", "cancel the mail one", "stop everything".
- pause/resume: "pause task 3", "hold the mail one", "resume 3", "continue the mail one".
- redirect: "task 2: don't answer them", "for the mail one, don't reply, just summarise".
- priority: "do task 3 first", "task 3 is urgent".
- anything else → ("new", None): submitted as a new task exactly as today.
Task references: number ("task 2", "#2", "2") or words matching an active task's text.
Ambiguous / no match → ask which task, listing active ones by number. Never guess.
Finished/unknown task → say it's not running.
Wire it where requests are submitted (`toby/overlay.py` near `self.runner.submit`, and
the HUD entry path `hud.py _on_enter` if it doesn't go through overlay). Steering replies
show/speak like normal replies; no task is created for them. Keep greetings and
`intents.py` fast paths working. If `toby/voice.py` can stop speech, cancel stops it.
Tests: `tests/test_orchestrator.py` (each kind, references, ambiguity, status text, one
wiring test through the overlay).

## Checkpoint 2: issue #5 The mail example, end to end with fake tools
A test that plays the plan's scenario with fake tools and a fake brain (no network):
task A "read my mail and reply to them" is running → user says "task 1: don't answer
them, just keep what you fetched" → A's next tool (the reply) is skipped and the AI gets
the note; meanwhile B "summarise today's mail into a doc on my Desktop" and C "open VS
Code at xyz" run in parallel; "what are you working on?" is answered from the task table
with no AI call. Use stand-in tools registered only inside the test. Fix any real bug
the test exposes in the smallest way.

## Then
Tick both boxes, `gh pr ready`, and report: PR URL, what changed, test count.

## Standing job: README.md
When the orchestrator says a PR has merged: branch `docs/readme-<short-name>` from `origin/main`,
update the status, tree and checklists in README.md, and open a PR as laylatechie. Never merge.
