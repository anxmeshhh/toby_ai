"""Reading a window: the one you're in, or one you name while you're somewhere else.

It reads what the app shares with screen readers, so nothing comes to the front and no key is pressed. A browser's page
is the exception: a covered or minimized one is asleep. Then showing() brings it up in your next pause, and puts
everything back after that. An app that shares nothing gets an honest "I can't see into this one".
"""

from __future__ import annotations

import contextlib
import re

from . import browser, clips, config, driving, filework, rewind, setups, timing, tools, uia, winapi
from .tools import ToolError

NOTHING = "read nothing"
CLOSED = "that window is private, or for passwords, so I don't read it"
# Pages with your passwords: of the browser itself, of an extension, and of password managers
PASSWORDS = re.compile(r"about:logins|(?:chrome|edge|brave|vivaldi|opera)://(?:password|settings/(?:password|autofill)|wallet)|[\w-]*extension://"
                       r"|https://(?:[\w-]+\.)*(?:passwords\.google\.com|(?:1password|bitwarden|lastpass|dashlane|nordpass|keepersecurity"
                       r"|roboform|enpass)\.(?:com|eu|ca|io)|pass\.proton\.me)(?:[:/]|$)", re.I)
FEW, LINKS = 5, 25  # tables or links that are held for a later step; links in one part


def is_browser(win: winapi.Window) -> bool:
    return win.exe.lower() in setups.BROWSERS


def closed(win: winapi.Window) -> bool:
    """Whether this window stays closed to Toby: a private one, or a password manager's, also as a page in a browser."""
    if clips._private(win.exe, win.title, config.load()):
        return True
    if not is_browser(win):
        return False
    if win.exe.lower() == "firefox.exe" and not win.title.endswith("Mozilla Firefox"):  # a private one adds to that, in any language
        return True
    page = rewind._plain(re.split(r" [-–—|] ", win.title)[0])
    vault = page.removesuffix("webvault") in rewind.SECRET or page.endswith("passwordmanager") or PASSWORDS.match(uia.address(win.hwnd))
    return bool(vault) or uia.private(win.hwnd, win.exe)


def named(name: str) -> winapi.Window:
    """The window you named, open to Toby."""
    win = tools.find_window(name)
    if not closed(win):
        return win
    # another window of the same app can be a normal one
    other = next((w for w in winapi.windows() if w.exe.lower() == win.exe.lower() and is_browser(w) and not closed(w)), None)
    if not other or tools.PROCESS_NAMES.get(tools._normal(name), "").lower() != win.exe.lower():
        raise ToolError(CLOSED)
    return other


@contextlib.contextmanager
def showing(win: winapi.Window):
    """Its page is awake inside this block. Only when it's asleep the window comes up, in your pause, and goes back after."""
    if not is_browser(win) or uia.shares_page(win.hwnd):
        yield
        return
    with driving.hands(f"looking at {tools._app_name(win)}"):
        driving.wait_for_pause(NOTHING)
        driving.check(NOTHING)
        before = winapi.placement(win.hwnd) if winapi.minimized(win.hwnd) else None
        if not winapi.focus(win.hwnd):
            raise ToolError(f"Windows wouldn't let me bring {tools._app_name(win)} to the front, so I {NOTHING}")
        driving.arrive(win.hwnd)
        try:
            for _ in timing.looks(2, 0.2):
                if uia.shares_page(win.hwnd):
                    break
            yield
        finally:
            if before:
                winapi.put_back(win.hwnd, before)
            driving.go_back(win)


def browsers() -> list[winapi.Window]:
    """The browser windows that are open to Toby."""
    return [w for w in winapi.app_windows() if is_browser(w) and not closed(w)]


def place(name: str) -> tuple[winapi.Window, tuple]:
    """The window you named, or the browser window with the tab you named and the id of that tab."""
    wanted = re.sub(r"^(?:the|my) | tab$", "", name.strip(), flags=re.I)
    a_tab = name.lower().rstrip().endswith(" tab")
    hit = browser.find_tab(wanted, browsers()) if a_tab else None
    if not hit:
        try:
            return named(wanted if a_tab else name), ()
        except ToolError as exc:
            hit = None if a_tab or not str(exc).startswith(tools.NO_WINDOW_YET) else browser.find_tab(wanted, browsers())
            if not hit:
                raise
    return hit[0], hit[1].id


def _prepare(a: dict) -> dict:
    win, tab = place(a["window"]) if a.get("window") else (tools.current_window(), ())
    return {**a, "win": win, "tab": tab}


@contextlib.contextmanager
def opened(win: winapi.Window, tab: tuple):
    """This window, or this tab of it, ready to be read inside the block."""
    with browser.on_tab(win, tab, NOTHING) if tab else contextlib.nullcontext(win) as now:
        with showing(now):
            if closed(now):  # a tab says what it is when it shows, and a page when it's awake
                raise ToolError(CLOSED)
            yield now


def title(win: winapi.Window) -> str:
    """The name of the page or document, without the app's."""
    return win.title.removesuffix(tools._app_name(win)).rstrip(" -–—|")


def kept(kind: str, value, label: str, win: winapi.Window) -> str:
    """Hold it for a later step of this job (carry.py). Returns the line about it for the AI, or ""."""
    try:
        from . import carry
    except ImportError:  # shortcut: carry.py comes with XA3; without it the AI passes on the words it read
        return ""
    try:
        return "\n" + carry.line(carry.keep(kind, value, label, f"{tools._app_name(win)}: {title(win)}"))
    except ToolError:  # a password or a card number in it, or too long: then it's only read, not handed on
        return ""


def _part(whole: str, part: int, find: str) -> str:
    """The piece of a long text they mean, with a line that says what it is."""
    most = tools.WINDOW_CHARS
    parts = -(-len(whole) // most)
    if find:
        return f"(the parts that fit “{find}” best, out of {len(whole)} letters)\n{filework._fitting(find, whole)[:most]}"
    if part > parts:
        raise ToolError(f"it has only {parts} part{'s' * (parts > 1)}")
    return f"(part {part} of {parts})\n{whole[(part - 1) * most:part * most]}"


def _tables(win: winapi.Window, find: str) -> str:
    found = [t for t in uia.tables(win.hwnd) if _has(find, t.name, *(cell for row in t.rows for cell in row))]
    if not found:
        raise ToolError(f"I see no table{f' about “{find}”' * bool(find)} in {tools._app_name(win)}. Read its text instead")
    out, room = [], tools.WINDOW_CHARS
    for n, t in enumerate(found[:FEW], 1):
        more = f", only the first {len(t.rows)} read" if t.all_rows > len(t.rows) else ""
        rows = "\n".join(" | ".join(row) for row in t.rows)
        out.append(f"Table {n}{f' “{t.name[:60]}”' * bool(t.name)}, {t.all_rows} rows x {len(t.rows[0])}{more}:\n"
                   f"{rows[:room]}{'…' * (len(rows) > room)}{kept('table', t.rows, t.name, win)}")
        room = max(0, room - len(rows))
    return "\n".join([*out, f"(and {len(found) - FEW} more tables: use find)"] if len(found) > FEW else out)


def _links(win: winapi.Window, find: str, part: int) -> str:
    found = [link for link in uia.links(win.hwnd) if _has(find, *link)]
    if not found:
        raise ToolError(f"I see no link{f' about “{find}”' * bool(find)} in {tools._app_name(win)}")
    if len(found) <= FEW:
        return "\n".join(f"{name}: {url}{kept('link', url, name, win)}" for name, url in found)
    parts, page = -(-len(found) // LINKS), max(part, 1)
    if page > parts:
        raise ToolError(f"it has only {parts} part{'s' * (parts > 1)}")
    shown = "\n".join(f"{name[:80]}: {url if len(url) <= 150 else '(long: use find)'}" for name, url in found[(page - 1) * LINKS:page * LINKS])
    return f"{shown}\n(part {page} of {parts}, {len(found)} links: use find or part for the rest)" if parts > 1 else shown


def _has(find: str, *texts: str) -> bool:
    return set(re.findall(r"\w+", find.lower())) <= set(re.findall(r"\w+", " ".join(texts).lower()))


@tools.tool("Read the text in an open window: the one the user is in ('what's this error?', 'fix this'), or one they name "
            "('get the address from Chrome'). Explain it simply and name the fix; change something only if they asked for that.",
            {"window": tools._str("App, title or 'gmail tab'; empty: the window they're in"),
             "what": tools._str("Default text", enum=["text", "tables", "links"]),
             "find": tools._str("In a long text: what to look for"),
             "part": {"type": "integer", "description": "Of a long text: 1, 2, 3..."}},
            describe=lambda a: "reading the text in " + (f"“{tools.shown_as(a['win'])}”" if a.get("win") and not a.get("tab") else
                                                         a.get("window") or "“the window you are in”"),
            risk="read", prepare=_prepare)
def read_window(window: str = "", what: str = "text", find: str = "", part: int = 0, win: winapi.Window | None = None,
                tab: tuple = ()) -> str:
    if not win:
        ready = _prepare({"window": window})
        win, tab = ready["win"], ready["tab"]
    if closed(win):
        raise ToolError(CLOSED)
    yours = not window  # only there, a selection is what you mean, and Ctrl+C is fine
    app, terminal = tools._app_name(win), tools.is_terminal(win)
    with opened(win, tab) as win:  # with the title it has while that tab is showing
        hidden = is_browser(win) and not uia.shares_page(win.hwnd)
        if what != "text" and not hidden:
            return f"Window: {win.title}\n{_tables(win, find) if what == 'tables' else _links(win, find, part)}"
        text = "" if hidden else uia.read(win.hwnd)  # hidden: it would be the browser's own buttons
        whole = "" if hidden or terminal else uia.whole(win.hwnd)  # a terminal's news is what you see
    if not text and not whole and yours and not terminal:  # the app doesn't share its text
        text = tools.copy_selection(win)
    if not text.strip() and not whole:
        if hidden:
            raise ToolError(f"I can't see the page in {app}. A page that's covered or minimized is asleep: "
                            "bring it to the front, or select the part you mean, and ask me again")
        raise ToolError("I can't read the text in that terminal" if terminal else
                        f"I can't read the text in {app}. Select the part you mean and ask me again" if yours else
                        f"I can't see into {app}: it doesn't share its text. Go to that window, select the part you mean, and ask me again")
    if hidden:
        text = f"(only what they selected: the browser doesn't share the page itself)\n{text}"
    if len(whole) < len(text):  # some apps share only what's in view
        whole = ""
    most, held = tools.WINDOW_CHARS, kept("text", whole, "", win) if whole else ""
    if len(whole) > most and (find or part > 0):
        text = _part(whole, part, find)
    elif len(whole) > most:
        text = (f"{text[:most] or whole[:most]}…\n(only what's in view. All of it is {len(whole)} letters, "
                f"{-(-len(whole) // most)} parts: use find or part for the rest)")
    elif whole:
        text = whole
    elif len(text) > most:  # the news is at the end of a terminal, and at the start of anything else
        text = "…" + text[-most:] if terminal else text[:most] + "…"
    return f"Window: {win.title}\n{text}{held}"
