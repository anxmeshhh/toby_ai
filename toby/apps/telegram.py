"""Telegram: the desktop app, or web.telegram.org when it isn't installed.
shortcut: older versions of the desktop app share nothing with screen readers, so Toby stops at the
search box there; use the website if yours is one of them."""

import re

from . import Messenger

APP = Messenger("Telegram", web="https://web.telegram.org", search=re.compile(r"search$", re.I))
