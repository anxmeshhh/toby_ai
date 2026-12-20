# 04 · Ears: talking to Toby

Phase 4 lets you hold the hotkey, speak, and let go. Four problems had to be solved.

## 1. Tap or hold? (`ears.wait_for_release`, `Overlay._hotkey_pressed`)

Windows' `RegisterHotKey` only says "the key went **down**". It never reports the
release. So when the hotkey fires, Toby watches the key itself with
`GetAsyncKeyState`, whose high bit is set while a key is held:

```
key down ─┬─ released within 0.3 s ──► tap  → show / hide the bar
          └─ still down at 0.3 s ────► hold → start recording … released → send
```

That runs on the hotkey thread (which only waits anyway), so the window stays
smooth. A side effect: tapping now takes 0.3 s to hide the bar. That's the price of
one key doing two jobs. If voice input is off, a tap acts instantly.

## 2. Recording (`ears.Recorder`)

`sounddevice` opens the mic and calls our `_on_audio()` function on its **own
thread** about every 10 ms with a chunk of raw audio:
- **16 kHz, mono, 16-bit:** what Whisper uses internally, so nothing is wasted,
  and an upload is only ~32 KB per second.
- Each chunk is also measured for loudness (RMS, converted to decibels). That drives
  the beetle's sound waves and the level meter. A log scale is used because ears
  hear loudness logarithmically; on a linear scale quiet speech would barely move.
- On release, the chunks are wrapped into a WAV file **in memory** (`io.BytesIO`
  + `wave`). Nothing touches the disk.
- Hard cap: 30 seconds, so a stuck key can't record forever.

## 3. Speech → text (`ears.transcribe`)

One call to Groq: `client.audio.transcriptions.create(file=("speech.wav", wav),
model="whisper-large-v3-turbo", prompt=...)`.

- The **prompt** gives Whisper a hint of the words to expect ("Toby, Spotify, VS
  Code…"), which improves spelling of names.
- **Hallucinations:** given silence, Whisper sometimes "hears" *"Thank you."* or
  *"you"* (it was trained on lots of video subtitles). `clean_transcript()` drops
  those, so silence becomes "I didn't catch that" instead of a weird command.
- **Budget:** speech is billed by seconds of audio, not tokens, so there's a
  second ledger, `audio_seconds` in `usage.json`, with a daily limit (30 min by
  default). Failed requests aren't counted.

## 4. Fitting it into the bar

It's the same worker-thread pattern as typed requests:
`_on_talk_stop` → worker thread `_transcribe` → posts `("heard", text)` → main
thread `_on_heard` → `_submit(text, spoken=True)`. From there it's exactly like
typing, so every feature (tools, Allow/Deny, voice replies) works for speech
for free.

## Privacy, in one line

The mic is open only between "hold" and "release". The audio lives in memory, is
sent once to Groq, and is then discarded.

## Try it yourself

1. Make Toby play a short sound when it starts listening:
   `winsound.PlaySound("SystemAsterisk", winsound.SND_ALIAS | winsound.SND_ASYNC)`
   in `_on_talk_start`.
2. Add `"Hindi"` support: pass `language="hi"` to `transcriptions.create` and see
   what changes.
