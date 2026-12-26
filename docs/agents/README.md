# How Toby is built: one orchestrator, three agents

Toby is built by a small team of AI agents working **at the same time**, each on its own
phase, with the owner (anxmeshhh) in charge of what gets merged.

This page describes the first rounds, up to 2026-12-23. Since then a fourth agent, theta, has joined, and
what comes next is in the tree in the [README](../../README.md#roadmap).

```
                      OWNER (anxmeshhh)
               decides · reviews · presses Merge
                             │
                    ORCHESTRATOR (main Claude session)
           plans · writes briefs · checks work · fixes clashes
                             │
          ┌──────────────────┼──────────────────┐
          ▼                  ▼                  ▼
       ALPHA               BETA               GAMMA
     Phase 6a            Phase 6b           Phase 6c
  steerable tasks      desktop hands     connect accounts
  B1, B4               B2, B5 part 1     B3, B5 part 2
  pushes as            pushes as          pushes as
  laylatechie          anxmeshhh          anxmeshhh
  updates README
```

## Who does what

| Role | Job |
|---|---|
| Owner | gives the tasks, approves the agents' actions, merges PRs |
| Orchestrator | turns tasks into briefs, keeps agents out of each other's files, checks every PR (tests, secrets, lane), decides merge order, tells agents when to update |
| Alpha / beta / gamma | each builds one phase, checkpoint by checkpoint, in its own copy of the repo |
| Alpha, as well | keeps the main README current: after the orchestrator says a PR has merged, alpha opens a small docs PR as laylatechie |

## How the agents are set up

- Each agent has its **own copy of the repo** (a git *worktree*) in its own folder
  (`alpha`, `beta`, `gamma`), on its own branch (`phase-6a/...` etc.), so they
  never overwrite each other's files.
- Each runs in its **own PowerShell window** (a live Claude Code session), started by
  one script. The owner can watch and approve every action.
- **Accounts:** alpha's window commits and pushes as laylatechie (its own git identity and
  login for that copy only); beta and gamma as anxmeshhh. The main login never changes.
- The agents read their brief from [`briefs/`](briefs/) (copies kept here): `RULES.md` for
  everyone, then their own file. The orchestrator can message them directly.

## The rules (short version, full text in [`RULES.md`](RULES.md))

1. Stay in your lane: only the files your phase needs. Only alpha edits the main README.
2. Shared agreements first (for example every skill has `"risk"`), so pieces fit.
3. Never touch the real desktop, clipboard, mail or accounts in tests: fakes only.
4. Never commit keys or tokens.
5. After each issue (a **checkpoint**): style check + all tests pass → commit → push.
6. One draft PR per phase, a checkbox per issue; marked ready when the phase is done. Never merge.

## GitHub, explained simply

| Word | Like… | In Toby |
|---|---|---|
| `main` | the real castle everyone trusts | always works; only reviewed work enters |
| branch | a copy on a separate table | `phase-6b/desktop` |
| commit | a photo with a note | one per checkpoint, e.g. "Closes #9" |
| pull request (PR) | "can I add this to the castle?" | one per phase (#30, #31, #32) |
| issue | a sticky note with one job | #2 … #100 |
| milestone | a chapter in a storybook | "Phase 6b: desktop agent + tool registry v2" |
| label | a coloured sticker | `area:desktop`, `area:connectors` |
| GitHub Actions | a robot that runs the tests on every PR | ✅ or ❌; stops after 15 minutes |
| merge conflict | two people edited the same lines | the later PR updates (rebases) and fixes it |

## Merge order and clashes

The orchestrator test-merges branches before the owner merges (`git merge-tree`). When two
phases edit the same lines, the one that's finished first merges first, and the other agent
rebases onto the new `main` and fixes the clash before its PR is merged.

So far, and what's next:

| PR | Agent | Phase | Order |
|---|---|---|---|
| #31 | alpha (laylatechie) | 6a steerable tasks | 1 |
| #30 | beta | 6b desktop hands + Permissions panel | 2 |
| #32 | gamma | 6c smart links, sign-in, Connections, Gmail, Calendar | 3, after rebasing on #30 |
| #64 | alpha (laylatechie) | B1 Buddy foundation | 4 |
| #65 | beta | B2 works where you are | 5 |
| #63 | gamma | B3 has your back | 6 |
| #72 | gamma | only the skills a request needs (#71) | 7 |
| #68 | alpha (laylatechie) | B4 remembers for you | 8 |
| #73 | gamma | B5 part 2: phone handoff, promises, meeting prep | 9 |
| #69 | beta | B5 part 1: Claude Code, coding agents, automations, focus | 10 |

Small README updates by alpha come in between.

What came next then:

| Agent | Phase | When |
|---|---|---|
| beta | V Toby's voice (#75 to #83) | now |
| gamma | H handy helpers (#94 to #100) | now, next to V |
| alpha (laylatechie) | C Toby starts the chat (#84 to #93), README updates | after the new voice engine (#76) |

After that: 6e WhatsApp by contact (#35), 6d watch and steer (#16 to #18), Phase 7 platforms.

## GitHub badges

The team works so real work also earns GitHub achievements: one issue per job, PRs that
get merged (Pull Shark), commits from laylatechie merged by anxmeshhh. No fake PRs.
