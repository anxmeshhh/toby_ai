"""WhatsApp: the desktop app, or web.whatsapp.com when it isn't installed."""

import re

from . import Messenger

APP = Messenger("WhatsApp", web="https://web.whatsapp.com",
                # "Search or start a new chat", "Search name or number", "Ask Meta AI or Search"
                search=re.compile(r"search( or start\b.*| name\b.*|( input)? textbox)?$|ask meta ai or search", re.I))
