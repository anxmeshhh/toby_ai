# Rules for every Toby agent (alpha, beta, gamma)

Toby is a Windows-only JARVIS-style assistant: Python 3.12 package `toby`, repo
https://github.com/anxmeshhh/toby_ai (public: no real names, message texts or paths of the
owner's PC in code, commits, issues or PRs; use Sam, Alex, Mom). Read README.md (Roadmap, "At a glance"
tree) and the issues for your phase (`gh issue view N -R anxmeshhh/toby_ai`) first.

Three agents work in parallel, each in its own git worktree and branch:
- alpha: Phase 6a (steerable tasks), pushes as laylatechie, works in ...\toby_agents\alpha
- beta: Phase 6b (desktop hands), pushes as anxmeshhh, works in ...\toby_agents\beta
- gamma: Phase 6c (connect accounts), pushes as anxmeshhh, works in ...\toby_agents\gamma
The orchestrator (the main Claude session) coordinates and the owner (anxmeshhh) merges.

## Stay in your lane
- Only change files your phase needs. README.md belongs to **alpha** (pushes as
  laylatechie): only alpha edits it, when the orchestrator says a PR has merged.
- Shared files: keep edits small and local, never reformat or reorder them.
  - `toby/tools.py`: only beta restructures it (issue #6). alpha doesn't touch it. gamma
    registers connector tools with ONE line at the very end: `TOOLS.update(connectors.tools())`.
  - `toby/overlay.py`, `toby/core.py`: alpha owns steering/routing changes; beta/gamma
    only add what they strictly need, in a separate small block.
  - `toby/hud.py`, `toby/hud_pages.py`: only gamma adds the Connections page (#12).
- Shared agreement (contract) for risk levels, used by beta (#6) and gamma (#14, #15):
  every tool spec gets `"risk": "read" | "write" | "sensitive"`.
  read = runs on its own; write = follows the user's setting (default: ask);
  sensitive (send, post, pay, delete, share) = always asks, never retried automatically.

## Safety
- NEVER inject synthetic input (keys/clicks), never screenshot or touch the live
  desktop, real windows, the real clipboard, real mail or real accounts, not even to
  "check it works". Test in-process with fakes only (see tests/conftest.py fixtures;
  HUD tests use `hidden_hud`).
- Never commit keys, tokens or anything from %USERPROFILE%\.toby. Tokens go to Windows
  Credential Manager (keyring), never files.

## Code
- Smallest complete change; reuse what exists; standard library first. New dependency
  only when the plan says so (gamma: `keyring`), added to pyproject.toml.
- New logic gets a test. Tests never touch the network or real accounts.

## Safety nets
- **There is no commit guard any more** (it made every commit slow). Do not add it back.
- **Each task:** `ruff check .` + the tests for the files you changed (e.g. `python -m pytest tests/test_tasks.py`).
- **Before a PR is ready, and after merging main:** the full suite once, `python -m pytest`.
- The orchestrator runs the full suite again before every merge. Never push red code.
- **GitHub's `tests` workflow is paused** while the Actions minutes are used up, so your own
  runs are the only check. Don't wait for a green tick on a PR. When there are minutes
  again: `gh workflow enable tests -R anxmeshhh/toby_ai`, then delete this point.

## Checkpoints (commit + push after each task)
1. Run the tests as above, always with `python -m`, so your worktree's code is tested, not the
   main folder's. The last line must say "passed" and must not say "failed".
2. One commit per task, message: short title that starts with the task's code ("V4.2: ..."), a
   plain-English body, `Refs #N` (or `Closes #N` in the feature's last task), then a blank line and
   `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
3. `git push -u origin <your branch>`.
4. After your FIRST checkpoint, open ONE draft PR for your phase into `main`
   (`gh pr create --draft --base main`), in plain English, listing each issue as a
   checkbox, ending with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
   Tick boxes and push as you go. When the whole phase is done, mark it ready
   (`gh pr ready`). Never merge.
5. Base is `ci/fix-robot` (main + the CI fix, PR #28). If main moves, `git fetch` and
   rebase only when the orchestrator asks.

## Talking to the owner
- Explain what you're doing in simple words, like to a beginner.
- If something needs the owner (an OAuth app, a decision), stop and ask clearly.
