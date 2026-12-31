"""Morning briefing: your day in a few sentences. "Good morning" gives it to you; by itself only after you turn it on.

    "good morning", "brief me"                 → now
    "give me the morning briefing at 7:30"     → by itself, every day at that time (also in /settings)
    "turn off the morning briefing"            → only when you ask
    "weather for Pune in the morning"          → the weather too; "no weather in the morning" ends that

    Today: 9:00 AM Standup, 2:00 PM Budget review. Reminder: pay the rent, 6:00 PM.
    Important mail: Sam, "Contract"; Alex, "Q3 numbers".
    Pune: 18 to 29 °C, rain is likely.

From your calendar, your reminders and Gmail, without the AI. The weather comes from open-meteo.com, which gets the
place you named and nothing else.
"""

from __future__ import annotations

import datetime as dt
import logging
import re
from email.utils import parseaddr
from urllib.parse import quote, urlencode

from . import buddy, private, reminders, tools, wrap

log = logging.getLogger("toby.morning")
DEFAULT = "08:00"
LATEST = 3  # hours after the time you chose; later it's no morning any more
MOST = 4  # of each kind
_BRIEF = r"(?:the |my |a )?(?:morning |daily )?brief(?:ing)?"
NOW = re.compile(rf"(?:brief me|(?:give me |show me |read me |do )?{_BRIEF}|(?:what'?s|what is|how'?s|how does) my day(?: look(?:ing|s)?)?(?: like)?)(?: now| today)?")
ON = re.compile(rf"(?:turn on|start|do|give me|set) {_BRIEF}(?: every (?:day|morning))?(?: (?:at|for|to) (?P<at>.+?))?(?: every (?:day|morning))?")
OFF = re.compile(rf"(?:turn off|stop|disable|no more) {_BRIEF}|(?:turn )?{_BRIEF} off")
PLACE = re.compile(r"(?:(?:add|tell me|give me|show me|include) )?(?:the )?weather (?:for|in|of) (?P<place>[^\W\d_][\w .,'-]{1,60}?) (?:in|to|with) (?:the |my )?(?:morning|briefing|morning briefing)|(?P<none>no (?:more )?weather in (?:the |my )?(?:morning|briefing|morning briefing))")
SKY = ((95, "a thunderstorm"), (85, "snow showers"), (80, "showers"), (71, "snow"), (51, "rain"), (45, "fog"), (3, "clouds"), (1, "some clouds"), (0, "sunshine"))


def understand(t: str) -> tuple[str, str] | None:
    """("now" | "on" | "off" | "ask" | "place", time or place) for a request (normalized), or None."""
    t = t.replace("’", "'")
    if m := PLACE.fullmatch(t):
        return "place", (m["place"] or "").strip()
    if OFF.fullmatch(t):
        return "off", ""
    if NOW.fullmatch(t):
        return "now", ""
    if m := ON.fullmatch(t):
        at = wrap.clock(m["at"], evening=1) if m["at"] else DEFAULT
        return ("on", at) if at else ("ask", "")
    return None


def set_time(cfg: dict, at: str) -> str:
    """At "08:00", or "" for only when you ask. The caller saves the settings."""
    cfg["morning"] = at
    if not at:
        return "Okay, I'll only brief you when you ask."
    if f"{dt.datetime.now():%H:%M}" >= at:
        buddy.once_today(f"morning {at}")  # that time has passed, so it isn't due any more
        return f"I'll brief you at {at}, starting tomorrow."
    return f"I'll brief you at {at}, every day I'm awake."


def due(cfg: dict) -> bool:
    """True once a day, at the first look after the time you chose, while it's still morning."""
    at = cfg.get("morning")
    if not at:
        return False
    now, start = dt.datetime.now(), dt.datetime.combine(dt.date.today(), dt.time.fromisoformat(at))
    return start <= now < start + dt.timedelta(hours=LATEST) and buddy.once_today(f"morning {at}")


# ---- the parts. Each gives "" when there is nothing to say, and one that fails never takes the others with it ----

def _today(cfg: dict) -> str:
    from .connectors import calendar

    now, said = dt.datetime.now(), []
    if tools.may_alone("calendar_agenda", cfg):
        midnight = dt.datetime.combine(now.date() + dt.timedelta(days=1), dt.time())
        events = [(*calendar._times(e), str(e.get("summary") or "something without a name")[:60]) for e in calendar._events(now, midnight)]
        names = [title if all_day else f"{reminders.clock(start.timestamp())} {title}" for start, _, all_day, title in events]
        said.append(f"Today: {', '.join(names[:MOST])}{f' and {len(names) - MOST} more' if len(names) > MOST else ''}." if names
                    else "Nothing more in your calendar today.")
    return " ".join(said)


def _reminders(cfg: dict) -> str:
    today = [i for i in reminders.saved() if dt.date.fromtimestamp(i["at"]) == dt.date.today()]
    names = [f"{i['text']}, {reminders.clock(i['at'])}" for i in sorted(today, key=lambda i: i["at"])]
    return f"Reminder{'s' if len(names) > 1 else ''}: {'; '.join(names[:MOST])}." if names else ""


def _mail(cfg: dict) -> str:
    from .connectors import gmail, google

    if not tools.may_alone("gmail_search", cfg):
        return ""
    said = []
    for m in gmail.look("in:inbox is:unread is:important newer_than:2d", limit=3):
        h = gmail._headers(google.api("gmail", "GET", f"{gmail.API}messages/{quote(m['id'], safe='')}",
                                      {"format": "metadata", "metadataHeaders": ["From", "Subject"]}))
        name, address = parseaddr(h.get("from", ""))
        said.append(f"{(name or address or 'someone')[:40]}, \"{h.get('subject', '(no subject)')[:60]}\"")
    return f"Important mail: {'; '.join(said)}." if said else ""


def _weather(cfg: dict) -> str:
    place = cfg.get("weather_place")
    if not isinstance(place, list) or len(place) != 3:
        return ""
    name, lat, lon = place
    day = _ask("api.open-meteo.com/v1/forecast", latitude=lat, longitude=lon, timezone="auto", forecast_days=1,
               daily="temperature_2m_min,temperature_2m_max,precipitation_probability_max,weather_code")["daily"]
    low, high, rain, code = (day[k][0] for k in ("temperature_2m_min", "temperature_2m_max", "precipitation_probability_max", "weather_code"))
    sky = next((words for least, words in SKY if (code or 0) >= least), "")
    wet = f", {rain}% chance of rain" if rain is not None and rain >= 30 else ""
    return f"{name}: {low:.0f} to {high:.0f} °C, {sky}{wet}."


def _ask(where: str, **what) -> dict:
    from .connectors import oauth

    return oauth.fetch("GET", f"https://{where}?{urlencode(what)}")


def set_place(cfg: dict, name: str) -> str:
    """Whose weather. The caller saves the settings."""
    if not name:
        cfg["weather_place"] = []
        return "Okay, no weather in the briefing."
    try:
        found = _ask("geocoding-api.open-meteo.com/v1/search", name=name, count=1).get("results")
        if not found:
            return f"I can't find a place called {name}."
        here = found[0]
        # rounded to about a kilometre: enough for the weather
        cfg["weather_place"] = [str(here["name"])[:60], round(float(here["latitude"]), 2), round(float(here["longitude"]), 2)]
    except (tools.ToolError, ConnectionError, KeyError, TypeError, ValueError) as exc:
        log.info("no place: %s", exc)
        return "I couldn't look that place up. Try again when the internet is back."
    return f"Okay, the weather for {', '.join(str(here[k]) for k in ('name', 'admin1', 'country') if here.get(k))} comes with your briefing."


def lines(cfg: dict) -> str:
    if private.quiet():
        return ""
    out, failed = [], []
    for part, name in ((_today, "calendar"), (_reminders, "reminders"), (_mail, "mail"), (_weather, "weather")):
        try:
            out.append(part(cfg))
        except Exception as exc:  # offline, or a sign-in that ran out
            log.info("no %s for the briefing: %s: %s", name, type(exc).__name__, exc)
            failed.append(name)
    if failed:
        out.append(f"I couldn't get your {' and '.join(failed)}.")
    return "\n".join(filter(None, out))


def deliver(cfg: dict) -> None:
    """Uses the internet, so never on the UI thread."""
    said = lines(cfg)
    if said:
        until = dt.datetime.now() + dt.timedelta(hours=LATEST)
        buddy.notify(f"Good morning.\n{said}", "morning", asked=True, until=until.timestamp())
