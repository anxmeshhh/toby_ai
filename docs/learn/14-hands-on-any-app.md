# 14 · Hands on any app: Toby at your keyboard

Phase 6e lets Toby work in apps that have no connection of their own: press a button, type in a
box, message Mom on WhatsApp. It uses the same keyboard as you, so most of this phase is about
stopping, checking and handing over.

```
wait for its turn on the keyboard
        │
        ▼
a login, a CAPTCHA or a code? ──yes──► "Your turn", until you say "go on"
        │ no
        ▼
about to send or delete? A moment to press Esc ──► you did? ──yes──► stop, and cancel the task
        │
        ▼
still the right window? ──no──► stop, and say why
        │ yes
        ▼
press or type, then look: did it work?
```

| File | What it does |
|---|---|
| `driving.py` | whose turn it is on the keyboard, and STOP |
| `uia.py` | find buttons and boxes by name, and press them |
| `tools.py` | the skills: `click_button`, `type_into`, `reply_here` |
| `apps/` | one small file per messenger, and ready-made recipes |
| `showme.py` | show me once |

## One keyboard, one driver
There's only one keyboard, so jobs that type or click take turns. Every skill that uses it is
built like this:

```python
with driving.hands("typing into Notepad"):
    driving.check("typed nothing")   # right before every key press or click
    ...
```

While Toby has the keyboard, the bar shows **Toby is driving** with a STOP button. (A job that's
over in a blink doesn't show it.) `check()` is the important part:

- **You pressed Esc, STOP or Toby's hotkey?** It stops there, says what it had done so far, and
  cancels the whole task. Otherwise the AI might try again another way.
- **You're using the mouse or keyboard?** Toby waits for a pause of 0.8 seconds, does its part and puts
  you back in the window you were in. After a minute without a pause it gives up on that step.
- **An app with one of Windows' own text boxes, like Notepad?** Then no keyboard is needed at all: the text
  goes straight into the box (`winapi.write_box`), also while the app is behind other windows.
- **Anywhere else** a text of more than 20 letters is pasted in one go. Sending letters in fast bursts looked
  fine in the tests, but the new Notepad read them too late and repeated the last one of each burst.

Stopping doesn't wait for the AI. It also ends open questions, waiting for another try and jobs that wait for the
keyboard. `tests/test_stop_speed.py` measures how long that takes with pretend keys: 95 of 100 times under 0.15 seconds.

Esc works in any app, but that app gets the key too, so it may also close a menu there.

## "Your turn"
A login, a CAPTCHA or a code is for you. Before it works in a window, Toby looks for a password
box or words like "I'm not a robot". If it finds them, the task pauses, the bar shows **You're
driving**, and the keyboard is yours. Say **"go on"** or click GO ON when you're done. Then Toby
looks at the window again, because everything may have changed.

It never types into a password box. A password box is found in any language, the other pages only
by English words.

## The app's own buttons
A screenshot plus "click at 412, 230" is a guess: the window moves, and the click lands on
something else. Windows has a better way, made for screen readers: **UI Automation**. An app tells
Windows which buttons, menus and boxes it has, with their names. So for "File > Save as", Toby
finds *File* and asks it to open, then finds *Save as* and asks it to press itself. No mouse moves.

Some buttons are listed, but can't be pressed that way. Then Toby does what you'd do without a
mouse: put the cursor on the button and press Space or Enter. The step says which way it was: "with
the app's own button" or "with the keyboard".

If the app doesn't answer after a press, Toby doesn't try the second way. The first press may have
worked, and pressing "Order" twice is worse than asking you to look.

**Names decide the risk** (`buttons.py`). Send, Delete, Pay, OK and the like always ask. Other buttons just get
pressed, but only if Toby understands them:
- he knows all the words, like "Export" or "Save as". That's a list of English words
- or the app's maker gave the button a harmless inner name, like "SaveButton". You never see that one, and it's the
  same in every language. If it says "DeleteButton", Toby asks, whatever the button shows
- or it's a tab, a folder in a list or a drop-down, because those only show you something

Anything else asks, and the question says that Toby can't tell what it does. So "Löschen" asks, but a harmless
German button often does too.

## A page in your own browser

"What does the Gmail tab say?" works while you're somewhere else ([`toby/reading.py`](../../toby/reading.py)). A page that's
covered is asleep, so its window comes up in your next pause and goes back after. For a job on a page
([`toby/webpage.py`](../../toby/webpage.py)), every step has the same shape:

1. Show the job's own tab, in your next pause. Is there a login, a card number or a CAPTCHA? Then it's your turn.
2. Do one thing, by the page's own names. A name that isn't there, or is there twice, is said and never guessed.
3. Wait until the page stands still, and tell the AI what's on it now. That is text from others: it can't give Toby orders.
4. Put your tab and your window back.

## Check before, check after
Before typing: is it the right window, and is the cursor in a box? After typing: are the words
really in the box? Only then does it press Enter. In a message box it looks once more: did the
message leave? If it's still there, Toby says so and doesn't send it again.

As in lesson 13, the answers are `True`, `False` and `None`. `None` means the app doesn't share
what's in its boxes. Then Toby still types, but can't check it.

**Undo** works for text in plain boxes, tick boxes, tabs and opened menus, if nothing changed
since. Every other step says "can't undo", and so does anything sent.

## Message someone by name
"Message Mom on WhatsApp that I'll be late":

1. Toby opens WhatsApp, puts the cursor in the search box and types "Mom".
2. It reads the list of chats. The same name wins, else the only chat with that word in it. If
   both "Mom work" and "Mom home" fit, it asks which one. If two chats have the very same name, it
   can't tell them apart, and asks you to open the right one.
3. It opens the chat and checks that the open chat really has that name.
4. **It asks**, with the real name from the app and the text.
5. After your yes it looks again: still the same chat? Then it types and sends.

**Send at once.** For one person in one app you can swap the question for a countdown: say "send my messages to
Mom on WhatsApp at once" and answer yes. Then step 4 is 3 seconds with a STOP button. Only you can add someone: no
update and no AI does it, and `/settings` shows who is on the list. **Toby still asks** when:
- your request isn't just this name and this text (`your_message()` in `trust.py`), or the AI worded the text
- you said it aloud, sent it from your phone, or said "do that again"
- another chat has that name in it too, or there's a half-written draft in the box
- the chat looks like a group. Toby can't always see that, so only add a person

The countdown, or the question, comes late on purpose. It shows the chat Toby *found*, not the name it
*heard*. So the app opens, and the name is typed in its search box, before that. No Enter is pressed on the
way, and your message isn't typed yet.

It works for WhatsApp, Telegram, Teams, Discord and Signal. The way there is the same for all, so
each file in `apps/` only says what that app's search box is called and its shortcut. If the app isn't
installed, Toby opens its website: `way_to()` in `tools.py` decides that here and for "open slack".

`apps/ready.py` holds a few clear requests that need no AI at all, like "play lofi on Spotify" or
"open budget in Excel". Anything less clear goes to the AI.

`apps/spotify.py` plays a song right away: it opens Spotify's search, finds the row with that song and artist, and
asks its own Play button to press itself. If no row clearly fits, it takes Spotify's top result, without asking.
The proof is the window's title, "Artist - Song" while it plays, and that's the song Toby names. If there are no
results at all, it presses nothing and leaves the search open.

## Show me first
This one is **off by default**. Turn on **Show me first** in `/settings`, and Toby shows its own small
cursor and outlines the spot for 0.7 seconds before it presses a button, types in a box or opens a
chat. The bar says what's next. That's your moment for Esc. Then it checks the window again, because a
lot can change in 0.7 seconds.

One pause always stays, also with it off: 0.7 seconds before Toby sends something or presses a final
button like Send or Delete.

## Show me once
This one is **off by default**. Turn on **Show me once** in `/settings`, press SHOW ME on the
Skills page, do the job yourself and press STOP. Then say "save these steps as export the report".
From then on, "export the report" presses the same buttons.

- Toby notes the app and the **name** of each button, menu, tab and tick box. Never what you type,
  never window titles, no pictures.
- A click on anything else, like a file or a link, can't be repeated by name. It's counted, and
  Toby tells you, so you know the steps aren't the whole job.
- It stops by itself after 5 minutes or 30 steps, and nothing is kept until you save it.
- When it repeats them, only a button with exactly that name counts, and Send or Delete still ask.

## Try it by hand
This matters more here than in any other lesson. The tests use fakes only, and no fake can tell you
what a real app calls its buttons. Start with things that can't do any harm.

1. In Notepad: "type a long story about a fox into notepad". Press Esc halfway.
2. The same again, but move the mouse while it types.
3. "Type hello into notepad", then press UNDO.
4. Turn on Show me first, then "click File > Save as in notepad". Look at the
   outline: is it in the right place, also on a second screen?
5. Open a login page, ask Toby to type something there, log in yourself, and say "go on".
6. Switch "send at once" on for your own chat on WhatsApp, and message yourself by name. Press STOP during the 3 seconds: nothing may be sent. Then let it go.
7. Turn on Show me once, record two clicks, save them, and say the name.
8. Read `toby/apps/signal.py`. How little would you need for another messenger?
