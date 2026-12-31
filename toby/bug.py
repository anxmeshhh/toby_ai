"""Toby's mascot: a little pixel beetle, drawn from a grid of characters.

The same frames are drawn in two places:
  - the terminal (start/stop), using half-block characters: one "▀" cell shows two
    pixels, the top one in its foreground color and the bottom one in its background;
  - the on-screen bar, as small squares on a tkinter Canvas.

A frame is a list of strings; each character is one pixel and PALETTE maps it to a
color ('.' is transparent). `frame(state, t)` builds the picture for a mood at time
t (seconds), so animations are just "draw frame(state, now) ~12 times a second".
"""

from __future__ import annotations

from rich.text import Text

PALETTE = {
    "A": "#9fe8ff",  # antennae
    "H": "#1d4457",  # head
    "W": "#ffffff",  # eye white
    "P": "#0b1116",  # pupil
    "K": "#8fd3ea",  # closed-eye line
    "R": "#ff5f5f",  # error eyes
    "C": "#5fd7ff",  # shell
    "h": "#d2f6ff",  # shine
    "D": "#2a7fa8",  # shell seam
    "S": "#1f5f80",  # spots
    "L": "#4a8ea8",  # legs
    "Z": "#8fa5ba",  # sleep z's
    "*": "#ffd75f",  # sparkles
    "o": "#5fd7ff",  # thought dots
    "Y": "#f5a742",  # question mark, worried brows
    "B": "#4f8dff",  # sweat drop
    "G": "#5fe0a0",  # tick
    "M": "#ffe9a8",  # moon
}

# 16 x 13, front view. Rows 0-1 antennae, 2-4 head and eyes, 5-11 shell, 12 feet.
BODY = [
    "....A......A....",
    ".....A....A.....",
    ".....HHHHHH.....",
    "....HWWHHWWH....",
    "....HWPHHWPH....",
    "...CCCCDDCCCC...",
    "L.ChCCCDDCCCCC.L",
    ".LCCSSCDDCSSCCL.",
    "L.CCSSCDDCSSCC.L",
    ".LCCCCCDDCCCCCL.",
    "...CCCCDDCCCC...",
    "....CCCCCCCC....",
    "...L........L...",
]

EYES = {
    "open": ("....HWWHHWWH....", "....HWPHHWPH...."),
    "up": ("....HWPHHWPH....", "....HWWHHWWH...."),
    "left": ("....HWWHHWWH....", "....HPWHHPWH...."),
    "closed": ("....HHHHHHHH....", "....HKKHHKKH...."),
    "happy": ("....HKKHHKKH....", "....HHHHHHHH...."),
    "error": ("....HRRHHRRH....", "....HRRHHRRH...."),
}
ANTENNAE = {
    "up": ("....A......A....", ".....A....A....."),
    "left": ("...A......A.....", ".....A....A....."),
    "right": (".....A......A...", ".....A....A....."),
    "droop": ("................", "....A......A...."),
}
LEGS_B = {  # second walking pose: outer and inner legs swap
    6: ".LChCCCDDCCCCCL.",
    7: "L.CCSSCDDCSSCC.L",
    8: ".LCCSSCDDCSSCCL.",
    9: "L.CCCCCDDCCCCC.L",
    12: "....L......L....",
}

Z_SMALL = ["ZZ", ".Z", "ZZ"]
Z_BIG = ["ZZZ", "..Z", ".Z.", "Z..", "ZZZ"]
BROWS = ".....YHHHHY....."  # row 2, when worried
QUESTION = ["YY.", "..Y", ".Y.", "...", ".Y."]
TICK = ["....G", "...G.", "G.G..", ".G..."]
DROP = [".B", "BB"]
MOON = [".MM", "MM.", "MM.", ".MM"]
SPARKLE = [".*.", "***", ".*."]
WAVE_SMALL = ["o.", ".o", ".o", "o."]  # ")" shapes: sound coming in
WAVE_BIG = ["o.", ".o", ".o", ".o", ".o", "o."]

WIDTH, HEIGHT = 22, 16  # canvas, with room for z's, dots and sparkles
BODY_X, BODY_Y = 1, 2

STATES = ("idle", "thinking", "working", "talking", "happy", "error", "sleeping", "listening",
          "watching", "asking", "done", "worried", "dozing")  # these five: only the mini buddy


def _body(eyes="open", antennae="up", walk=False, brows=False) -> list[str]:
    rows = list(BODY)
    if brows:
        rows[2] = BROWS
    rows[0], rows[1] = ANTENNAE[antennae]
    rows[3], rows[4] = EYES[eyes]
    if walk:
        for i, row in LEGS_B.items():
            rows[i] = row
    return rows


def _stamp(grid: list[list[str]], sprite: list[str], x: int, y: int) -> None:
    for dy, row in enumerate(sprite):
        for dx, ch in enumerate(row):
            gx, gy = x + dx, y + dy
            if ch != "." and 0 <= gx < WIDTH and 0 <= gy < HEIGHT:
                grid[gy][gx] = ch


def frame(state: str, t: float, level: float = 0.0) -> list[str]:
    """The picture for `state` at time `t` seconds. `level` (0..1) is how loud the
    microphone is, used by the listening mood."""
    eyes, ant, walk, dx, dy = "open", "up", False, 0, 0
    extras: list[tuple[list[str], int, int]] = []

    if state == "idle":
        if t % 3.6 < 0.14:
            eyes = "closed"  # blink
        phase = t % 6
        ant = "left" if 2.0 < phase < 2.4 else "right" if 2.4 < phase < 2.8 else "up"
    elif state == "thinking":
        eyes = "up"
        ant = "left" if int(t / 0.18) % 2 else "right"
        dy = -1 if int(t / 0.4) % 2 else 0
        lit = int(t / 0.3) % 4
        for i, (x, y) in enumerate(((17, 3), (19, 2), (21, 1))):
            if i < lit:
                extras.append((["o"], x, y))
    elif state == "working":
        walk = int(t / 0.13) % 2 == 1
        dy = -1 if walk else 0
        ant = "left" if int(t / 0.26) % 2 else "right"
    elif state == "talking":
        dy = -1 if int(t / 0.22) % 2 else 0
        ant = "up" if int(t / 0.44) % 2 else "left"
    elif state in ("happy", "done"):
        eyes = "happy"
        dy = (0, -1, -2, -2, -1, 0, 0, 0)[int(t / 0.08) % 8]
        if state == "done":
            extras.append((TICK, 17, 1))
            if int(t / 0.4) % 2:
                extras.append((SPARKLE, 18, 9))
        elif int(t / 0.25) % 2:
            extras += [(SPARKLE, 18, 1), (SPARKLE, 19, 10)]
        else:
            extras += [(SPARKLE, 19, 5)]
    elif state == "error":
        eyes, ant = "error", "droop"
        dx = (-1, 1)[int(t / 0.07) % 2] if t % 2 < 0.5 else 0
    elif state == "listening":
        ant = "up"
        dy = -1 if level > 0.55 else 0
        loud = level if level > 0 else (0.35 if int(t / 0.5) % 2 else 0.15)  # gentle pulse in silence
        if loud > 0.12:
            extras.append((WAVE_SMALL, 18, 8))
        if loud > 0.45:
            extras.append((WAVE_BIG, 20, 7))
    elif state == "sleeping":
        eyes, ant = "closed", "droop"
        step = int(t / 0.7) % 3
        if step >= 1:
            extras.append((Z_SMALL, 17, 6))
        if step >= 2:
            extras.append((Z_BIG, 19, 0))
    elif state == "watching":  # the mini buddy sits at the right edge, so what Toby types into is on its left
        eyes, dx = "closed" if t % 3 < 0.16 else "left", -1
        ant = "up" if t % 2 < 0.3 else "left"
    elif state == "asking":
        eyes, ant = "up", "left" if int(t / 0.3) % 2 else "right"
        extras.append((QUESTION, 18, 1 + int(t / 0.6) % 2))
    elif state == "worried":
        eyes, ant = "closed" if t % 3 < 0.16 else "open", "droop"
        dx = (-1, 1)[int(t / 0.08) % 2] if t % 2.5 < 0.4 else 0
        extras.append((DROP, 17, 3 + int(t % 1.6 / 0.4)))
    elif state == "dozing":
        eyes, ant, dy = "closed", "droop", 0 if t % 4 < 2 else 1  # breathes
        extras.append((MOON, 19, 0))
        if int(t / 0.9) % 3 == 2:
            extras.append((Z_SMALL, 17, 6))

    grid = [["."] * WIDTH for _ in range(HEIGHT)]
    _stamp(grid, _body(eyes, ant, walk, state == "worried"), BODY_X + dx, BODY_Y + dy)
    for sprite, x, y in extras:
        _stamp(grid, sprite, x, y)
    return ["".join(row) for row in grid]


def still(state: str, level: float = 0.0) -> list[str]:
    """The one picture that says it best, for who doesn't want things to move. `level` still shows that he hears you."""
    return frame(state, {"idle": 1.0, "thinking": 1.1, "error": 1.0, "sleeping": 1.5, "watching": 1.0, "worried": 1.0, "dozing": 1.9}.get(state, 0.0),
                 min(level, 0.5))


def to_rich(rows: list[str]) -> Text:
    """Draw a frame in the terminal: two pixel rows per text line, using ▀ and ▄."""
    if len(rows) % 2:
        rows = rows + ["." * len(rows[0])]
    out = Text()
    for y in range(0, len(rows), 2):
        for top, bottom in zip(rows[y], rows[y + 1]):
            ct, cb = PALETTE.get(top), PALETTE.get(bottom)
            if ct and cb:
                out.append("▀", style=f"{ct} on {cb}")
            elif ct:
                out.append("▀", style=ct)
            elif cb:
                out.append("▄", style=cb)
            else:
                out.append(" ")
        if y + 2 < len(rows):
            out.append("\n")
    return out
