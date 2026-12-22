"""Google Calendar through its official API. Scope: events on calendars you own."""

from __future__ import annotations

from . import Connector

EVENTS = "https://www.googleapis.com/auth/calendar.events.owned"

CONNECTOR = Connector("calendar", "Google Calendar", {EVENTS: "see your events, and add new ones after asking you"})
