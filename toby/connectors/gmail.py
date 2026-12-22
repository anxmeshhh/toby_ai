"""Gmail through its official API. Scopes: read mail, and write drafts / send."""

from __future__ import annotations

from . import Connector

READ = "https://www.googleapis.com/auth/gmail.readonly"
WRITE = "https://www.googleapis.com/auth/gmail.compose"

CONNECTOR = Connector("gmail", "Gmail", {READ: "read and search your mail",
                                         WRITE: "write drafts, and send mail after asking you"})
