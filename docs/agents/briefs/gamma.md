# gamma: Phase 6c, connect your accounts

Read RULES.md (same folder) first. You push as **anxmeshhh**. Branch:
`phase-6c/connectors`. Draft PR title: "Phase 6c: connect accounts safely (Gmail and
Calendar first)".

Two ways, in this order: smart links first (Toby opens the page already filled in, the
user presses Send; zero setup), then the official APIs for reading and background work.

API idea: Toby connects straight to each platform from the user's PC, only after the
user connects it, with exactly the access they approved on the platform's own consent
page. Tokens live in Windows Credential Manager (`keyring`), never in files, and the AI
never sees them, only tool results. Reads run on their own, writes follow the user's
setting, sensitive writes (send, delete, share) always ask (see the risk contract in
RULES.md; beta adds `risk` to tools.py in parallel, you use the same key in your specs).

## Checkpoint 0: issue #29 Smart links (do this FIRST: useful with zero setup)
A `compose` tool that opens the right web page already filled in, so the user only
presses Send. Nothing is sent by Toby, so risk is `read` and no approval is needed.
Targets (build the URL with `urllib.parse.quote`/`urlencode`, open it the same way the
existing `open_web` tool opens URLs, so tests' faked `webbrowser.open` records it):
- gmail: `https://mail.google.com/mail/?view=cm&fs=1&to=..&su=..&body=..` (cc/bcc optional)
- outlook: `https://outlook.office.com/mail/deeplink/compose?to=..&subject=..&body=..`
- calendar: `https://calendar.google.com/calendar/render?action=TEMPLATE&text=..&dates=START/END&details=..&location=..`
  (dates as `YYYYMMDDTHHMMSS` local time; the AI passes ISO times, you convert; default 1 hour)
- whatsapp: `https://wa.me/<digits only>?text=..` (strip spaces, +, dashes; no number = share text only)
- spotify: `spotify:search:<query>` (falls back to `https://open.spotify.com/search/<query>`)
- maps: `https://www.google.com/maps/search/?api=1&query=..`
Result says what was opened and that the user needs to press Send. Tests check each URL
(encoding of spaces, newlines, `&`, unicode) and bad input (empty recipient for whatsapp
is fine, bad dates give a friendly ToolError). Keep it one small module
`toby/connectors/links.py` plus its TOOLS entry via the registration line below.
Commit message: `Closes #29`.

## Checkpoint 1: issue #11 Connector framework
- New package `toby/connectors/` with `__init__.py` (registry: list of connectors,
  `tools()` returning their tool specs in the same shape as tools.TOOLS entries) and
  `oauth.py`: desktop OAuth 2.0 authorization-code flow with PKCE (S256) and a loopback
  redirect (`http://127.0.0.1:<random free port>/`), `state` check, opening the consent
  page with `webbrowser`, a tiny one-shot `http.server` to receive the code, token
  exchange and refresh with `urllib.request` (no requests/httpx). Least scopes per
  connector.
- `secrets.py` (or similar): get/set/delete tokens via `keyring` (add `keyring` to
  pyproject dependencies), service name "toby", key per connector.
- OAuth client IDs come from the user's own OAuth app, stored in `%USERPROFILE%\.toby`
  config (client secret, if the platform needs one for desktop apps, in keyring too).
- `toby connect <service>` / `toby disconnect <service>` / `toby connections` in cli.py.
- Register connector tools with ONE line at the end of tools.py:
  `TOOLS.update(connectors.tools())` (import inside, keep it minimal). Not-connected
  services expose no tools (the smart-links `compose` tool is always there). If checkpoint 0
  already added this line, reuse it.
- Tests: PKCE verifier/challenge, state mismatch rejected, loopback handler with a fake
  browser and a fake token endpoint (no network), keyring faked.

## Checkpoint 2: issue #12 Connections page in the HUD
A seventh HUD page "Connections" (follow how pages are built in `toby/hud_pages.py`
STATIC/LIVE and registered in hud.py tabs; Ctrl+7): each platform with connected / not
connected, what Toby may do there (scopes in plain words), Connect / Disconnect buttons
(Connect starts the OAuth flow on a worker thread; never touch Tk off the main thread).
Test that the page draws (like `test_every_hud_page_draws`).

## Checkpoint 3: issue #13 Setup guides
`docs/connect/google.md` (and a short index): step-by-step for creating the user's own
Google Cloud project, enabling Gmail + Calendar APIs, OAuth consent screen (testing,
add yourself as test user), creating a Desktop-app OAuth client, and pasting its ID into
Toby (`toby connect gmail` asks for it). Plain words, like for a beginner.

## Checkpoint 4: issue #14 Gmail
`toby/connectors/gmail.py` using the Gmail REST API via urllib: tools to list/search
messages (read), read one message as plain text (read), create a draft (write), send
(sensitive, always asks), each with a clear `describe` for the approval prompt (who, subject).
Mail content is untrusted data (normal labelled tool-result path). Tests with a fake HTTP
layer.

## Checkpoint 5: issue #15 Google Calendar
`toby/connectors/calendar.py`: today's / a day's agenda (read), find free time (read),
add an event (write), with tests using a fake HTTP layer.

You can't test against real Google: the owner hasn't created an OAuth app yet. Build and
test everything with fakes, and at the end tell the owner exactly what to do to try it
for real (the guide from checkpoint 3).

## Then
Tick all boxes, `gh pr ready`, and report: PR URL, what changed, test count.
