# 06 · Memory: Toby knows you

## What it does
- "remember that my project folder is D:\work" saves a fact.
- "what do you know about me?" lists them, and "forget my project folder" removes one.
- Every AI request carries what Toby remembers, so "open my project" just works.

## How it works (`toby/memory.py`)
- **Storage:** `~/.toby/about-you.md`, a file made to be read: headings (Basics, Work and
  projects, People, Likes and dislikes, Habits, How Toby should be) with one line per fact.
  Change it in any editor: it counts as soon as you save. Toby only touches the one line he
  adds, changes or removes, so your own headings and text stay.
- **The details** (when, your own words, the work or personal box) are in `about-you.json`,
  by the text of the line, so they don't clutter the file.
- **What you delete stays deleted:** Toby keeps a fingerprint of it, not the words, so he
  doesn't learn it by himself again. "Remember that …" always works.
- **From before:** the old `memory.json` is moved over once, and only removed when every fact is
  in the new file.
- **Two ways in:**
  1. **Local intents** (`Assistant.memory_intent`): "remember that…", "forget…",
     "what do you know about me" are handled by regex. They're instant and cost no tokens.
     "remember **to** buy milk" is a reminder, not a fact, so it's left to the AI.
  2. **The `memory` tool:** the AI can save a fact when you mention something worth
     keeping ("I always use Firefox"), or list or forget facts.
- **Into the prompt** (`brain.memory_block`): the newest facts, capped at 1,500
  characters, are added to the system prompt. The cap keeps every request small,
  however much Toby remembers.

## Privacy
The facts live only on your PC. They leave it only inside an AI request, as part
of the prompt, exactly like your message does. Local commands never send them anywhere.

## Try it yourself
Show the number of remembered facts in `toby status`, using `memory.facts()`.
