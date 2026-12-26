"""See my screen: "what's wrong in this window?", answered from a picture of that one window.

Only when you ask. Toby shows which window it means and where the picture goes, and waits for your yes,
once per window in a task. It takes a picture of that window alone, sends it to Groq and forgets it. It refuses private
browser windows, password managers, and windows whose app forbids pictures.
"""

from __future__ import annotations

import io

from . import clips, config, tools, winapi
from .tools import ToolError

LONGEST_SIDE = 1600  # pixels: small text stays readable, and the upload stays small


def _check(win: winapi.Window) -> None:
    if not win.exe or clips._private(win.exe, win.title, config.load()):
        raise ToolError("that window is private, so I won't take a picture of it")
    if winapi.minimized(win.hwnd):
        raise ToolError(f"“{win.title}” is minimized; open it first, then ask me again")
    if winapi.forbids_pictures(win.hwnd):
        raise ToolError("that app doesn't allow pictures of its window")


def _prepare(a: dict) -> dict:
    win = tools.find_window(a["window"]) if a.get("window") else tools.current_window()
    _check(win)
    return {**a, "win": win}


def _jpeg(width: int, height: int, pixels: bytes) -> bytes:
    from PIL import Image

    picture = Image.frombuffer("RGB", (width, height), pixels, "raw", "BGRX", 0, 1)
    if all(low == high for low, high in picture.getextrema()):  # one flat colour: the app drew nothing
        raise ToolError("that window came out blank, so I sent nothing")
    picture = picture.copy()
    picture.thumbnail((LONGEST_SIDE, LONGEST_SIDE))
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=85)
    return out.getvalue()


@tools.tool("Look at a picture of one window the user has open: images, charts, layouts, or when read_window finds no "
            "text. Only if they ask about what's on screen.",
            {"question": tools._str("What they want to know"),
             "window": tools._str("App or title; empty: the window they're in")}, ["question"],
            confirm=True, risk="sensitive", prepare=_prepare,
            describe=lambda a: "taking a picture of " + (f"“{tools.shown_as(a['win'])}”" if a.get("win") else "one window")
            + " only, and sending it to Groq, the AI service, to answer your question")
def look_at_window(question: str, window: str = "", win: winapi.Window | None = None) -> str:
    win = win or _prepare({"window": window})["win"]
    now = winapi.window(win.hwnd)
    if not now or tools._letters(now.title) != tools._letters(win.title):  # another tab or page than you said yes to
        raise ToolError("that window shows something else now, so I took no picture")
    _check(now)
    answer = tools.see(_jpeg(*winapi.picture(win.hwnd)), question)
    if not answer:
        raise ToolError("I got no answer about the picture")
    return f"What the picture of “{win.title}” shows:\n{answer}"
