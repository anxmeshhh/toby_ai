# The installer, and new versions

## For somebody who wants Toby

Double-click `Toby-Setup-….exe`. Python isn't needed, and no administrator. After a minute or two the guided setup asks for your
name and your Groq key, and Toby is in the Start menu. He's in Windows' list of apps too, to remove him.

- **Windows warns the first time** ("unknown publisher"), because the file isn't signed. That needs a certificate that costs money.
- What he remembers and your settings are in `.toby` in your user folder. They stay when a new version comes, and when you
  remove him.

## New versions

Off until you switch **Updates** on in `/settings`. Then Toby looks at GitHub once a day (and when he starts) and says when there's a new version.
Say "update Toby": he asks, gets the file, and installs it. He's gone for a few minutes and comes back by himself.

- Never by himself, never from the phone, never in private mode.
- **What leaves the PC:** one question to GitHub for the newest version. GitHub sees your internet address, nothing about you.
- He only starts a file that comes from Toby's own releases and is exactly the one GitHub describes (SHA-256). Whoever gets into the
  GitHub account could still publish a bad one, because nothing is signed yet.
- When Toby runs from his source folder, he only tells you. Then it's `git pull` and `pip install -e .`.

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

A release for "update Toby": raise the version in `toby/__init__.py` and `pyproject.toml`, build, and make a GitHub release with the tag
`v0.5.0` and the file `Toby-Setup-0.5.0.exe`. The name must fit the tag. Drafts and pre-releases aren't offered.
