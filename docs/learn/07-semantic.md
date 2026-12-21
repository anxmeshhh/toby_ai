# 07 · Semantic understanding: search by meaning

## What it does
- "what did I tell you about my exam?" finds the fact and the old chat, even with different words.
- "make it quieter" and "open the thing I write code in" work instantly, with no AI tokens.
- "find my notes about neural networks" searches inside your files (txt, md, pdf, docx).
- "how does Toby's hotkey work?" makes Toby read its own code.
- When you ask something, related memories and files pop up as violet cards on the HUD.

## The one idea: embeddings
An **embedding model** turns text into a list of numbers (here, 384 of them). Texts with
similar *meaning* get similar numbers. To compare two texts, take the **cosine similarity**:
make both vectors length 1, then take their dot product. A score of 1.0 means the same
meaning, and about 0.4 means unrelated.

Toby uses `BAAI/bge-small-en-v1.5` through **fastembed**, which runs on onnxruntime
(no PyTorch). The model is about 70 MB, downloaded once, then fully offline. One query
takes about 5 ms on a laptop CPU. Groq has no embedding API, and a local model is more
private anyway.

## The pieces
| File | Job |
|---|---|
| `semantic.py` | `embed()` and `Index`: a vector store kept in `~/.toby/vectors/<name>.npz` (vectors) + `.json` (text and source) |
| `memory.py` | facts and finished chats go into the `memory` index; `related()` finds them |
| `intents.py` | example phrasings for common commands and short app descriptions; `match()` |
| `knowledge.py` | cuts files into ~800-character chunks, indexes `documents` and `project` incrementally |
| `hud.py` | `recall_card()` turns what was found into a violet card |

**Search** is brute force: one matrix × vector multiplication over every stored vector.
That is plenty for up to about 100K items. A real vector database (sqlite-vec, Chroma)
only pays off beyond that.

## Thresholds are measured, not guessed
Each threshold was checked against the real model with right and wrong examples:
- Commands: real ones scored 0.87+, look-alikes ("how loud is a jet engine") ≤ 0.72 → `ACTION_MIN = 0.82`.
- Apps: real requests 0.84+, "open the pod bay doors" 0.75 → `APP_MIN = 0.80`. Also,
  "folder", "file", "tab", "site" and "x.com" are never treated as apps.
- Memory: related items 0.66+, unrelated ones up to 0.62 → `RELATED_MIN = 0.64`.

A wrong local match is worse than a slow AI answer, so a request below the threshold
goes on to the AI as before.

## Testing without the model
The tests never download anything. `conftest.py` swaps `embed()` for a fake that hashes
each word into one of the 384 slots, so texts that share words come out "similar". That
tests the plumbing (store, search, remove, prompt, cards). The real model's quality was
checked once by hand, and its scores are written next to each threshold.

## A Tk lesson, again
The recall lookup runs on a worker thread. At first it was a bound method
(`self._find_related`), so the thread held the whole window. When it finished after the
window had closed, Python freed Tk objects on the wrong thread, and Windows killed the
process. Now the thread gets only the text and the inbox queue. The rule: **a worker
thread must never hold the last reference to anything Tk.**

## Privacy
Indexing happens on your PC. When the AI searches your documents, only the few best
snippets (one per file, 500 characters at most) go into that single request.

## Try it yourself
- Run `toby index`, then ask "find my notes about <something you wrote>".
- Add a phrasing to `intents.ACTIONS` (for example "brightness" is not there yet) and a test for it.
