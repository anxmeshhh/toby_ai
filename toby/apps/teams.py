"""Microsoft Teams: the search box at the top lists people and chats below it."""

import re

from . import Messenger

APP = Messenger("Teams", web="https://teams.microsoft.com",
                # "Search", "Search (Ctrl+E)", "Search for people, messages, files and more"
                search=re.compile(r"search( \(.*\)| for\b.*|,.*)?$|look for\b", re.I))
