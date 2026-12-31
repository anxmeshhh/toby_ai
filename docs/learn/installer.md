# The installer

## For somebody who wants Toby

Double-click `Toby-Setup-….exe`. Python isn't needed, and no administrator. After a minute or two the guided setup asks for your
name and your Groq key, and Toby is in the Start menu. He's in Windows' list of apps too, to remove him.

- **Windows warns the first time** ("unknown publisher"), because the file isn't signed. That needs a certificate that costs money.
- What he remembers and your settings are in `.toby` in your user folder. They stay when a new version comes, and when you
  remove him.

## How it works

Each version gets a folder of its own, with its own Python, in `%LOCALAPPDATA%\Programs\Toby`. When all of it is there, Toby goes to sleep,
the shortcuts lead to the new folder, he wakes up there, and the old folder goes. If something fails before that, the old one is still whole.

## Making one

```powershell
pip install .                      # in a clean Python 3.12: what is installed there goes in
python installer/build.py          # dist/Toby-Setup-0.4.0.exe, and its SHA-256
```

`--folder` makes only `dist/Toby`, to try it. The script starts what it made once, without this PC's Python, before it packs it. It
downloads, signs and publishes nothing.
