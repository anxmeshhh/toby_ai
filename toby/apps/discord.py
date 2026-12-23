"""Discord: Ctrl+K opens its Quick Switcher, which lists people, groups and channels."""

import re

from . import Messenger

APP = Messenger("Discord", web="https://discord.com/channels/@me", keys=("ctrl", "k"),
                search=re.compile(r"quick switcher|where would you like to go", re.I))
