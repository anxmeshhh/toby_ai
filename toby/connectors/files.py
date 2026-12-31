"""The words of a file that is in the cloud, for drive.py and onedrive.py."""

from __future__ import annotations

import tempfile
from pathlib import Path

from .. import filework, knowledge, tools


def fits(name: str, size: int) -> None:
    """Before it is fetched: whether he could read it at all."""
    if Path(name).suffix.lower() not in filework.READABLE:
        raise tools.ToolError(f"I can't read {name}: only {', '.join(sorted(filework.READABLE))} files")
    if size > knowledge.MAX_FILE_BYTES:
        raise tools.ToolError(f"{name} is over {knowledge.MAX_FILE_BYTES // 1_000_000} MB, too big for me to read")


def text(name: str, content: bytes) -> str:
    """What a PDF, a Word file or a text file says. It's on this PC only while it is read. A ToolError if it can't be read."""
    with tempfile.TemporaryDirectory(prefix="toby-") as folder:
        path = Path(folder) / f"file{Path(name).suffix.lower()}"  # the name is from outside, so only its ending is used
        path.write_bytes(content)
        return filework._text(path)
