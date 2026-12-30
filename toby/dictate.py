"""Dictate anywhere: hold Ctrl+Alt+D, talk, let go, and the words appear at your cursor.

Off until you turn it on in /settings. The mic is open only while you hold the key. The sound goes to
Groq Whisper, or stays on this PC if you chose that in /settings, and nobody rewrites the words. Toby types them only into the window you were in when
you pressed the key, and never presses Enter.
"""

from __future__ import annotations

import ctypes
import logging
import threading
from ctypes import wintypes

from . import buddy, ears, tools, winapi

log = logging.getLogger("toby.dictate")

LABEL = "Ctrl+Alt+D"
CTRL_ALT_NOREPEAT, D = 0x1 | 0x2 | 0x4000, 0x44
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
_recorder: ears.Recorder | None = None  # while you dictate
_thread_id = 0  # of the thread that owns the key; 0 = off


def once(cfg: dict, tell, is_down, recorder: ears.Recorder | None = None) -> None:
    """One dictation, from key down to typed text. tell(state, text) shows how it's going:
    "pressed", "listening", "writing", "done" or "problem"."""
    global _recorder
    tell("pressed", "")  # Toby stops talking right away, like with the talk key
    heard = ""
    recorder = _recorder = recorder or ears.Recorder()
    try:
        win = winapi.window(winapi.front())
        if not win:
            raise tools.ToolError("Click where you want the words first, then hold the key")
        if tools.permission("type_into", cfg) == "off":
            raise tools.ToolError("Typing into apps is turned off in Permissions")

        def listen():
            recorder.start()
            tell("listening", "")

        ears.wait_for_release(is_down, hold_after=0, on_hold=listen)
        wav = recorder.stop()
        tell("writing", "")
        heard = " ".join(tools._typable(ears.transcribe(cfg, wav)).split())
        if not heard:
            raise tools.ToolError("I didn't catch that")
        now = winapi.window(winapi.front())
        if now and now.hwnd != win.hwnd:  # you moved on; don't pull you back
            raise tools.ToolError("You're in another window now")
        tools.type_text(win, heard)
        buddy.record(f"typing what you said into {tools._app_name(win)}", buddy.take_undo(), allowed="you")
        tell("done", "")
    except Exception as exc:
        from .core import friendly

        if not isinstance(exc, (tools.ToolError, ears.EarsError)):
            log.warning("dictation failed", exc_info=True)
        recorder.stop()
        problem = str(exc) if isinstance(exc, ears.EarsError) else friendly(exc).rstrip(".") + "."
        tell("problem", problem + (f" You said: {heard}" if heard else ""))


def start(cfg: dict, tell) -> None:
    if not _thread_id:
        threading.Thread(target=_listen_for_key, args=(cfg, tell), daemon=True, name="toby-dictate").start()


def stop() -> None:
    if _recorder:
        _recorder.stop()
    if _thread_id:
        ctypes.windll.user32.PostThreadMessageW(_thread_id, WM_QUIT, 0, 0)


def _listen_for_key(cfg: dict, tell) -> None:
    """Windows reports a hotkey only to the thread that registered it, so this one registers and waits."""
    global _thread_id
    user32 = ctypes.windll.user32
    if not user32.RegisterHotKey(None, 1, CTRL_ALT_NOREPEAT, D):
        tell("problem", f"Another app already uses {LABEL}, so I can't use it for dictation.")
        return
    _thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
    try:
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                once(cfg, tell, lambda: bool(user32.GetAsyncKeyState(D) & 0x8000))
    finally:
        user32.UnregisterHotKey(None, 1)
        _thread_id = 0
