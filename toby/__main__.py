"""Lets you run Toby as `python -m toby ...` (used by autostart)."""

from .cli import main

raise SystemExit(main())
