# 10 · Toby's voice: a friend who talks, and listens

Toby used to speak with the built-in Windows voice, start only after the whole answer was
ready, and wait for a second click before it sent what you said. Phase V changed all three.

| Part | What you hear or see | Where |
|---|---|---|
| V1 Samples | the same lines in several voices, to compare by ear | not in the app |
| V2 Natural voice | Kokoro, made on your PC | `kokoro.py`, `voice.py` |
| V3 Voice picker | every voice by group: a click plays it and picks it; speed | the **Config** page, `/settings` |
| V4 Talk sooner | the first sentence starts while the next is being made | `voice.sentences` |
| V5 Stop Toby | the talk key or Esc silences it at once | `overlay.hush` |
| V6 Calm voice | "Sorry." before a problem; quieter and slower late at night | `voice.gentle`, `voice.late` |
| V7 Don't cut me off | one click on the mic, and it sends by itself | `turn.py` |
| V8 "Hey Jarvis" | hands-free | `wake.py` |
| V9 Extras | speech to text on your PC, and an expressive voice (switched off now) | `moonshine.py`, `orpheus.py` |

## One voice, four engines
`voice.py` decides what to say and when to stop. An **engine** makes the sound, and every
engine has the same few parts (`say`, `playing`, `cut`), so they can be swapped:

- **natural**: Kokoro, a small AI model that runs on your PC. The default.
- **phonon**: Phonon, smaller and quicker, on your PC too. Downloaded when you pick it.
- **windows**: SAPI, the speech that comes with Windows. The backup.
- **groq**: Orpheus, on Groq's computers. Switched off: it needs an account's OK, and Kokoro sounds good without the internet.

```
natural chosen ──► packages installed? ──no──► Windows voice
                          │ yes
                          ▼
                  model on this PC? ──no──► Windows voice for now, download, then switch
                          │ yes
                          ▼
                    does it load? ──no──► Windows voice
                          │ yes
                          ▼
                        Kokoro
```

So a missing file or a broken download doesn't leave Toby silent. Every downloaded file is
checked against a fixed fingerprint (SHA-256) before it's used.

## Sentence by sentence
Making sound takes time. If Toby made the whole answer first, a long one would start late. So
it cuts the answer into sentences, says the first, and makes the second while you listen. A
long sentence is also cut at its first good comma.

Finding the end of a sentence is harder than looking for a full stop: "Dr. Rao" and "e.g. this"
go on. `SENTENCE_END` in `voice.py` knows the common cases.

**What it doesn't do yet:** Toby still waits for the AI's full answer before the first sentence.

## Stopping is part of talking
When you press stop, the sentences still waiting must not come out later. Each answer belongs
to a numbered **turn**. Stopping moves the number on, and everything from an older turn is
thrown away. A tap on the talk key while Toby talks only silences it; it doesn't open or close
the bar.

## Have you finished, or are you thinking?
After one click on the mic, Toby has to notice the end by itself. Silence alone doesn't tell,
because people pause mid-sentence. So after 0.7 seconds of quiet it asks a small model, Smart
Turn, which listens to **how** you sounded. After 3 seconds of quiet it sends anyway. Without
the model, 1.5 seconds of quiet end it.

**Be honest about this one.** The model is a little eager, and sometimes takes a cut-off
sentence for a finished one. If that bothers you, set **Mic button** to "click to send". While
you hold the talk key, letting go is always the end.

## "Hey Jarvis"
With Hands-free on, the mic stays open and a small model listens for one phrase. Until it hears
that phrase, the sound stays on your PC and only the last moment is kept in memory. What you
say after it is handled like any other request: it goes to Groq to become text, unless you
chose "on this PC".

There is no ready-made "Hey Toby" model. If someone trains one, put `hey_toby.onnx` into
`~/.toby/voice` and it replaces "Hey Jarvis".

## What's on, and what's off
| | At the start | Download, once |
|---|---|---|
| Natural voice | on | 209 MB, at the first start |
| Quiet hours, 22:00 to 7:00 | on | none |
| Mic button sends by itself | on | 9 MB, at first use |
| Hands-free | **off** | 7 MB, when you turn it on (plus the 9 MB above, if missing) |
| Speech to text on this PC | **off** | 35 MB, when you turn it on |
| Groq's expressive voice | **off** | none; what Toby says is sent to Groq, about 100 sentences a day |

Kokoro, Moonshine (speech to text on this PC) and Groq's voice know English only.

## Licences: may we use this?
"Free to download" isn't the same as "free to build on". The licence says what you may do.

| Licence | Used by |
|---|---|
| Apache-2.0 | Kokoro, Phonon 31M and its two voices (its program is MIT or Apache-2.0), the unknown-word model, misaki (words to sounds), the "Hey Jarvis" model |
| MIT | Moonshine, spaCy and its small English model |
| BSD-2 | Smart Turn |
| LGPL | num2words (numbers to words), used as a separate, unchanged package |

The usual package for running Kokoro, `kokoro-onnx`, needs `phonemizer`, which is GPL. The GPL
can ask you to share your own program under the same terms, so Toby runs the model itself.

## A lesson about small models
A smaller file isn't always good enough. One compressed version of Moonshine's listening half
got 12% of the words wrong in our test; another got 2%. We only knew because we measured. The
rule: **after you shrink a model, test it again.**

The tests use pretend engines and a pretend mic, so they make no sound. The real models were
tried with computer-made speech only. A real mic and real speakers need **your** ears.

## Try it yourself
- Run `pip install -e .` once in the project folder, then start Toby. The first start downloads
  the voice.
- Open `/settings`, change **Voice** and **Speed**, and press **Hear it**.
- Ask for something long, then press Esc while Toby talks.
- Click the mic once, ask a question, and don't click again. Then try pausing mid-sentence.
- Turn on **Hands-free** and say "Hey Jarvis, what time is it?"
