# Connect GitHub

This takes about 3 minutes. You make a **key** on GitHub (they call it a personal access token) and paste it into Toby once.

## 1. Make the key

1. Open <https://github.com/settings/tokens>. (By hand: your picture at the top right → **Settings** → **Developer settings** at the
   bottom left → **Personal access tokens** → **Tokens (classic)**.)
2. Press **Generate new token** → **Generate new token (classic)**.
3. Note: `Toby`. Expiration: 90 days is a good choice. When it's over, Toby says so and you make a new one.
4. Tick two boxes: **notifications**, and **public_repo** (it's under **repo**). Only if Toby should also work in your private repos,
   tick all of **repo**.
5. Press **Generate token** at the bottom and copy the key. GitHub shows it only once.

**Want a narrower key?** Choose **Fine-grained tokens** instead. There you pick the repos, and under **Permissions** you set
**Issues** and **Pull requests** to *Read and write* and **Contents** to *Read-only*. GitHub doesn't let such a key see your
notifications, or write in public repos of other people.

## 2. Give it to Toby

Open a terminal and run:

```
toby connect github
```

Paste the key and press Enter. Nothing appears while you paste. That's normal.

Try: *"what are my open pull requests?"*, *"any GitHub notifications?"*, *"read owner/name#12"*, or *"make an issue in owner/name: the
lamp stays dark"*.

## What Toby does with it

| | |
|---|---|
| Finds and reads issues, pull requests, repos and code | by itself, when you ask for it |
| Makes an issue, writes a comment | asks you every time, with the whole text |
| Changes, closes, merges or deletes something | never: he can't |

What other people wrote on GitHub is only something to read for him, never an order.

## Where the key is kept

In Windows Credential Manager, never in a file. The AI never sees it. What Toby reads for you does go to the AI service that
runs his brain (Groq), like everything else you ask about.

## Undo it

`toby disconnect github` removes the key from your PC. The key itself works until you delete it on the page from step 1.
