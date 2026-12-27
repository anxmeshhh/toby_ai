# 06 · Memory: Toby knows you

## What it does
- "remember that my project folder is D:\work" saves a fact.
- "what do you know about me?" lists them, and "forget my project folder" removes one.
- An AI request carries the facts that go with it, so "open my project" just works.
- He learns by himself, from what you say to him and what you often do, and shows
  "Learned: …" with UNDO.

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
- **Into the prompt** (`brain.memory_block`): the facts that go with the request, by their words,
  their meaning or their box, plus the basics and how Toby should be. At most 1,500 characters,
  best fit first, so a request stays small however much Toby knows.

## Learning by himself (`toby/learn.py`)
- **From your words:** after three requests or more, at a quiet moment, one call to the small model
  finds what is worth knowing weeks from now. At most four a day, and none when less than a
  third of today's limit is left. The same call notes how you write messages, so Toby writes
  yours that way.
- **The AI is not trusted blindly:** a fact only counts when one of your own lines has its names,
  numbers and at least one telling word.
- **Private things** (health, money, beliefs, love life) are asked first. Passwords and card or ID
  numbers are never kept, and lines with those never go to this call.
- **Never from others:** mail, web pages, pasted text and Toby's own answers don't count, nor does
  anything off the record, or a request you refused or cancelled.
- **New replaces old:** "I moved to Pune" changes the line about where you live.
- **From what you do:** once a day, without AI, from Toby's own log: apps, music, projects and hours.
- **Off:** "Learning" in the settings.

## Privacy
The facts live only on your PC. They leave it only inside an AI request, as part
of the prompt, exactly like your message does. Local commands never send them anywhere.

## Try it yourself
Show the number of remembered facts in `toby status`, using `memory.facts()`.
