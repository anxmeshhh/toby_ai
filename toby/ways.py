"""Ways back that last: "undo that" also works after a restart.

A skill leaves its way back with buddy.can_undo(), as always. When that is a functools.partial of one of WAYS, with plain
values in it, the journal keeps it, encrypted by Windows for your account. Anything else (a closed window, what was on the
clipboard) can only be undone until Toby stops.

file_back() never writes over what you did since: then the version from before is put next to the file.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import logging
from functools import partial
from pathlib import Path

from . import config, journal, private

log = logging.getLogger("toby.ways")

# Only these are ever run from what the journal says
WAYS = {"ways.file_back", "tidy._undo", "pc_settings.switch_back", "pc_settings.mouse_back", "memory.forget", "memory.put_back",
        "setups.put", "automations.delete", "automations.put_back", "connectors.calendar.take_out", "connectors.outlook.take_out"}


def _name(fn) -> str:
    return f"{getattr(fn, '__module__', '') or ''}.{getattr(fn, '__name__', '')}".removeprefix("toby.")


def save(id: str, back) -> None:
    """Keep this way back, if it's one that lasts."""
    if private.quiet() or not isinstance(back, partial) or _name(back.func) not in WAYS:
        return
    try:
        how = json.dumps([_name(back.func), back.args, back.keywords], default=_plain)
    except TypeError:  # e.g. a copy that was too big to keep
        return
    journal.keep_undo(id, how, [a for a in back.args if isinstance(a, str)])


def _plain(value):
    if isinstance(value, Path):
        return str(value)
    raise TypeError


def saved() -> dict[str, partial]:
    """{id: the way back}, for all that are kept."""
    found = {}
    for id, how in journal.undos().items():
        name, args, options = json.loads(how)
        if name in WAYS:
            module, _, fn = name.rpartition(".")
            found[id] = partial(getattr(importlib.import_module(f"toby.{module}"), fn), *args, **options)
    return found


# ---- files -----------------------------------------------------------------------------------------

def fingerprint(path: Path) -> str:
    """What's in this file now; "" when there is none."""
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ""


def file(path: Path, before: bytes | None) -> partial:
    """The way back to `before` (None: there was no file), from how the file is now."""
    return partial(file_back, str(path), None if before is None else journal.keep_copy(before) or before, fingerprint(path))


def file_back(path: str, before: str | bytes | None, after: str) -> None:
    """before: a kept copy, or the bytes themselves. after: how Toby left the file."""
    from . import tidy, tools

    file = Path(path)
    if before is None:
        if fingerprint(file) != after:
            raise tools.ToolError(f"{file.name} has changed since, so I left it alone")
        file.unlink()
        return
    old = before if isinstance(before, bytes) else journal.copy(before)
    if old is None:
        raise tools.ToolError(f"the copy of {file.name} from before is gone by now")
    if fingerprint(file) == after:
        config.write_file(file, old)
        return
    beside = tidy._free(file.with_name(f"{file.stem} (from before){file.suffix}"), set())
    with beside.open("xb") as f:
        f.write(old)
    raise tools.ToolError(f"{file.name} has changed since, so I left it alone. The version from before is next to it: {beside.name}")
