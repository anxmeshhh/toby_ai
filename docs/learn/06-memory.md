# 06 · Memory: Toby knows you

## What it does
- "remember that my project folder is D:\work" saves a fact.
- "what do you know about me?" lists them, and "forget my project folder" removes one.
- Every AI request carries what Toby remembers, so "open my project" just works.

## How it works (`toby/memory.py`)
- **Storage:** a plain JSON list in `~/.toby/memory.json`, like
  `[{"fact": "...", "added": "2026-12-21"}]`. You can open and edit it yourself.
  A damaged file reads as empty, so Toby never crashes on it.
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
