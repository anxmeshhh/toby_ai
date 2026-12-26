"""Signal: only the desktop app; it has no website to message from."""

import re

from . import Messenger

APP = Messenger("Signal", search=re.compile(r"search$", re.I))
