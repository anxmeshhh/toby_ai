# 11 · Handy helpers: eight small jobs you do every day

Phase H gives Toby eight everyday skills. None of them needs a new key.

| Part | What you say or do | Where |
|---|---|---|
| H1 Web answers | "what's the latest version of Python?" | `web.py` |
| H2 Dictate anywhere | hold **Ctrl+Alt+D**, talk, let go | `dictate.py` |
| H3 Tidy a folder | "tidy my downloads" | `tidy.py` |
| H4 PC settings | "turn on dark mode" | `pc_settings.py` |
| H5 Copied text and snippets | "find the address I copied" | `clips.py` |
| H6 Jobs on one file | "what's the total in invoice.pdf?" | `filework.py` |
| H7 See one window | "what does this chart show?" | `looking.py` |
| H8 Drafts | "draft me a message to the team", then "locate it" | `notes` in `tools.py` |

**Off until you turn them on in `/settings`:** dictation (**Dictate**) and clipboard history
(**Copied text**). One listens for a key everywhere, the other keeps what you copy, so you
decide first.

## What goes to Groq
Toby's brain runs at Groq, so your request always goes there. This goes with it:

| Part | What is sent |
|---|---|
| Web answers | the question, which Groq searches the web for |
| Dictation | the sound, unless speech is set to **on this PC** in `/settings` (English only) |
| Copied text | the start of up to 5 copies that fit what you asked for, never the whole list |
| Jobs on one file | the parts that fit your question, about 4,500 characters at most |
| See one window | a picture of that window, after your yes |
| Drafts | what you want to say, so the AI can write it; finding one by "locate it" sends nothing |

## H1 · Answers from the web
Groq searches and reads the pages. Toby shows the answer with up to 4 links, so you can check
it. If no links came back, Toby is told to say so. Web pages are other people's words, so the
AI gets them as information, not as orders.

## H2 · Dictate anywhere
The dictation mic is open only while you hold the key. The words are typed as you said them,
without the AI rewriting them. Two rules keep it safe:

- **Only the window you started in.** If you switch windows meanwhile, Toby types nothing
  and shows you the words instead.
- **Never Enter.** Toby won't send a message for you by accident.

If another app already uses Ctrl+Alt+D, Toby tells you.

## H3 · Tidy a folder
Toby works out every move first, then asks you once with the numbers: "12 to Pictures, 5 to
Documents". It sorts by type, by month, or by the date photos were taken.

- **Nothing is deleted.** Exact copies go to a folder called "Review before deleting".
- **Nothing is overwritten.** If a name is taken, the file gets "(2)" behind it.
- **Some files stay put:** those changed in the last hour, shortcuts, hidden files, half
  downloads, and everything already in a subfolder.
- **Only your own folders:** Downloads, Desktop, Documents, Pictures, Videos and Music. Code
  projects are refused, because moving their files would break them.

## H4 · PC settings
Toby can change these itself, and undo them: dark mode, see-through effects, file endings and
hidden files in File Explorer, the Start button on the left, and mouse speed.

**It can't change these:** text size, pointer size, night light, when the screen turns off, and
the wallpaper. For those it opens the right Settings page and says that nothing changed yet.

Before it undoes a change, Toby looks whether the setting is still what Toby made it. If you
changed it since, it stays as you left it.

## H5 · Copied text and snippets
The **history** keeps your last 200 copies for 7 days, on this PC, encrypted by Windows.
Turning it off wipes it. Toby doesn't keep:

- anything copied in a password manager or a private browser window
- what an app marks as private
- text that looks like a password, a key, a card number or a sign-in code
- texts over 10,000 characters

**Be honest about the password check:** it's a guess from how the text looks. An ordinary word
used as a password can still be kept.

**Snippets** are texts you save under a name, like "my address". They work with the history
off, and stay until you delete them.

## H6 · Jobs on one file
**Ask:** Toby reads the file on this PC and picks the parts that fit your question. It reads
text, Word, CSV and PDF files up to 5 MB, and the first 60 pages of a PDF. A scan has no text
in it, so Toby can't read that.

**Convert:** a picture to jpg, png, webp or pdf, and a pdf or docx to plain text. You always
get a new file, and the original stays as it was.

**Sort photos** by the date they were taken. That's H3 with another way of sorting.

## H7 · See one window
Some things aren't text, like a chart. Toby names the window, says the picture goes to Groq,
and waits for your yes, **once per window in a task**. It doesn't keep the picture. It refuses private browser
windows, password managers, and apps that forbid pictures. If the window shows something else
by the time you say yes, it takes no picture.

Only one Groq model Toby uses can look at pictures, and Groq calls it a preview. If Groq
withdraws it, this part stops working until Toby gets another one.

## H8 · Drafts you can find again
"Draft me a message to the team that the demo moves to Friday": the AI writes it, and Toby saves it in
`notes.md`, next to your other notes. **Nothing is ever sent by this.** It looks like this, so you can read and
change it by hand:

```
- 2026-12-26 16:20 Draft for the team:
  Hi all,

  the demo moves to Friday.
```

The two spaces matter: a line that starts with them belongs to the draft above it.

"Locate it", "find my draft to the team" or "show my last draft" brings it back at once, without the AI. If
several fit, you get the newest, and Toby says how many more there are. Add a word that's in it to get another
one: "find my draft to Sam about the trip". "Find my resume" is still a file search.

If Toby had read a mail or a page before it wrote the draft, the first line also says "(with text from
others)". When the AI reads that draft later, `trust.py` treats it like the mail itself: a change you didn't ask
for yourself needs your OK. Take those words out by hand, and you say that the text is yours.
Any other note the AI writes after reading such text gets the same mark. A note in your own words doesn't.

"Draft a reply" in an open chat is something else: that puts the text in the chat's own box.

## One idea behind the rest
**Work it out first, then ask, then do exactly that.** For tidying, converting and pictures,
the question you see is made from the real plan: these files, this window. What you say yes to
is what happens. Afterwards "undo that" takes back tidying, converting, settings and snippets,
until Toby is restarted.

## Try it yourself
The tests use fakes only, so your own try is the first real one.

1. Ask "what's the latest version of Python?" and click a link.
2. Turn on **Dictate** in `/settings`, click in Notepad, hold Ctrl+Alt+D and talk.
3. Say "tidy my downloads", read the question, say yes, then say "undo that".
4. Say "turn on dark mode", then "undo that". Then try "make the text bigger": Toby should
   open the Settings page.
5. Turn on **Copied text**, copy an address, then say "find the address I copied".
6. Say "convert <a picture> to jpg", and look for the new file next to the old one.
7. Open a chart and ask "what does this window show?"
8. Say "draft me a message to Sam that I'm late", then "locate it". Open `notes.md` and look for the two spaces.
