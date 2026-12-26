"""A canvas that only touches what changed.

The main screen is drawn again for every frame, from the top. Throwing everything away each time made Windows
paint the whole screen, over and over. Here the drawing code stays that simple, but between `begin()` and `end()`
each new item is compared with the one drawn at the same point in the last frame. The same: it stays, and costs
nothing. Different: that one item is changed. So Windows paints only the part of the screen that moved.

Only items tagged "live" take part. Everything else works like on any canvas.
"""

from __future__ import annotations

import tkinter as tk
from math import floor
from tkinter import _flatten

DEFAULTS = {"width": 0, "state": ""}  # what itemconfigure() may have set on a text that now says something else


class _Item:
    __slots__ = ("id", "kind", "at", "look", "extra", "over", "box")

    def __init__(self, id_, kind, at, look):
        self.id, self.kind, self.at, self.look = id_, kind, at, look
        self.extra: dict = {}  # set after it was made, by itemconfigure()
        self.over = None  # the item this one was put under
        self.box = None  # its bbox, until it changes


class LiveCanvas(tk.Canvas):
    def __init__(self, *args, **kw):
        self.items: list[_Item] = []  # in the order they're drawn
        self.by_id: dict[int, _Item] = {}
        self.at: int | None = None  # the next one in this frame; None between frames
        self.top: int | None = None  # the highest item this frame has drawn so far
        self.part = (0, 0)  # where the part that again() draws starts and ends
        self.said: dict[str, dict] = {}  # itemconfigure() on a tag: the last thing it was told
        super().__init__(*args, **kw)

    def begin(self) -> None:
        self.at, self.top = 0, None

    def end(self) -> None:
        """What wasn't drawn again this time goes."""
        gone, self.items = self.items[self.at:], self.items[:self.at]
        self.at = None
        for item in gone:
            del self.by_id[item.id]
            super().delete(item.id)

    def alone(self, draw) -> None:
        """Draw this part of the frame, and remember where it is, so again() can draw it without the rest."""
        self.flush()  # it's painted by itself too
        start = self.at
        draw()
        self.part = (start, self.at) if start is not None else (0, 0)
        self.flush()

    def again(self, draw) -> bool:
        """Only that part, between two whole frames. False: it has other items now, so a whole frame must follow."""
        start, end = self.part
        if start == end or end > len(self.items):
            return False
        before = self.items[start - 1] if start else None
        self.at, self.top = start, before and (before.over or before.id)
        draw()
        same, self.at = self.at == end, None
        return same

    def flush(self) -> None:
        """Paint what changed so far. Tk paints one box around all changes: two dots far apart cost a whole screen."""
        if self.at is not None:
            self.update_idletasks()

    def _create(self, kind, args, kw):
        if not kw.get("smooth"):  # Tk rounds half a pixel up or down depending on which part it paints, so a ring could shift
            args = [floor(v + 0.5) if isinstance(v, float) else v for v in _flatten(args)]
        if self.at is None or "live" not in (tags if isinstance(tags := kw.get("tags", ()), tuple) else (tags,)):
            return super()._create(kind, args, kw)
        at, n = _flatten(args), self.at
        self.at += 1
        old = self.items[n] if n < len(self.items) else None
        same = old and old.kind == kind and old.at == at and old.look == kw
        if same or old and old.kind == kind and old.look.keys() == kw.keys() and old.over is None:  # over: maybe not this time
            changed = {k: v for k, v in kw.items() if old.look[k] != v}
            if changed and old.extra:
                changed.update({k: DEFAULTS[k] for k in old.extra if k not in kw})
                old.extra = {}
            if at != old.at:
                super().coords(old.id, *at)
            if changed:
                super().itemconfigure(old.id, **changed)
            if changed or at != old.at:
                old.at, old.look, old.box = at, kw, None
            self.top = old.id
            return old.id
        new = _Item(super()._create(kind, args, kw), kind, at, kw)
        self.by_id[new.id] = new
        if old:  # another kind of item: the new one takes its place in the pile
            super().tag_raise(new.id, self.top) if self.top else super().tag_lower(new.id, old.id)
            del self.by_id[old.id]
            super().delete(old.id)
            self.items[n] = new
        else:
            self.items.append(new)
        self.top = new.id
        return new.id

    def delete(self, *what) -> None:
        super().delete(*what)
        if "all" in what or "live" in what:
            self.items, self.by_id, self.part = [], {}, (0, 0)
        if "all" in what:
            self.said = {}

    def itemconfigure(self, what, cnf=None, **kw):
        if cnf or not kw:
            return super().itemconfigure(what, cnf, **kw)
        item = self.by_id.get(what)
        told = item.extra if item else self.said.setdefault(what, {})
        if all(k in told and told[k] == v for k, v in kw.items()):
            return None
        told.update(kw)
        if item:
            item.box = None
        return super().itemconfigure(what, **kw)

    def bbox(self, *what):
        item = self.by_id.get(what[0]) if len(what) == 1 else None
        if not item:
            return super().bbox(*what)
        if item.box is None:
            item.box = super().bbox(item.id)
        return item.box

    def move(self, what, *by) -> None:
        super().move(what, *by)
        for i in self.find_withtag(what):
            if item := self.by_id.get(i):
                item.at = item.box = None  # not where it was drawn: the next frame puts it back first

    def tag_lower(self, what, *under) -> None:
        item = self.by_id.get(what)
        if item and under and self.top == what:
            self.top = under[0]
        if item and under and item.over == under[0]:
            return
        super().tag_lower(what, *under)
        if item and under:
            item.over = under[0]
