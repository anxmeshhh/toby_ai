"""Morning briefing: calendar, mail, weather and clock are all pretend."""

import datetime as dt

import pytest
from test_overlay import hud_ov, ov, stub_window_manager, wait_until  # noqa: F401  (ov, hud_ov: fixtures)

from toby import buddy, config, morning, private, reminders, tools
from toby.connectors import calendar, gmail, google, oauth

WEATHER = {"daily": {"temperature_2m_min": [17.6], "temperature_2m_max": [29.2], "precipitation_probability_max": [70], "weather_code": [61]}}


@pytest.fixture
def at(monkeypatch):
    """at(7, 30) sets the time of day; the date stays 5 March 2030."""
    class Clock(dt.datetime):
        hm = (7, 30)

        @classmethod
        def now(cls, tz=None):
            return cls(2030, 3, 5, *cls.hm)

    class Day(dt.date):
        @classmethod
        def today(cls):
            return cls(2030, 3, 5)

    monkeypatch.setattr(morning.dt, "datetime", Clock)
    monkeypatch.setattr(morning.dt, "date", Day)
    return lambda *hm: setattr(Clock, "hm", hm)


@pytest.fixture
def mine(at, monkeypatch):
    """Google is connected, with these meetings and mails."""
    def event(title, start, **more):
        return {"summary": title, "start": {"dateTime": f"2030-03-05T{start}:00"}, "end": {"dateTime": f"2030-03-05T{start}:30"}, **more}

    events = [event("Standup", "09:00"), {"summary": "Holiday", "start": {"date": "2030-03-05"}, "end": {"date": "2030-03-06"}},
              event("Budget review", "14:00")]
    for name in ("calendar_agenda", "gmail_search"):
        monkeypatch.setitem(tools.TOOLS, name, {**tools.TOOLS["system_status"], "risk": "read"})
    monkeypatch.setattr(calendar, "_events", lambda start, end: events)
    monkeypatch.setattr(gmail, "look", lambda query, limit=1: [{"id": "1"}, {"id": "2"}])
    monkeypatch.setattr(google, "api", lambda service, method, url, params=None: {"payload": {"headers": [
        {"name": "From", "value": "Sam <sam@example.invalid>" if "/1" in url else "alex@example.invalid"},
        {"name": "Subject", "value": "Contract" if "/1" in url else "Q3 numbers"}]}})
    return events


@pytest.fixture
def web(monkeypatch):
    """The addresses that were asked, and what they answer."""
    asked, answers = [], {"geocoding": {"results": [{"name": "Pune", "admin1": "Maharashtra", "country": "India",
                                                     "latitude": 18.519572, "longitude": 73.855348}]}, "forecast": WEATHER}

    def fetch(method, url, *more, **also):
        asked.append(url)
        answer = answers["geocoding" if "geocoding" in url else "forecast"]
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(oauth, "fetch", fetch)
    return asked, answers


@pytest.mark.parametrize("text, wanted", [
    ("brief me", ("now", "")), ("give me my morning briefing", ("now", "")), ("what's my day like", ("now", "")),
    ("how does my day look today", ("now", "")), ("give me the morning briefing at 7:30", ("on", "07:30")),
    ("turn on the morning briefing", ("on", "08:00")), ("set my morning briefing to 9 am every day", ("on", "09:00")),
    ("give me the morning briefing at dawn", ("ask", "")), ("turn off the morning briefing", ("off", "")),
    ("weather for pune in the morning", ("place", "pune")), ("no weather in the briefing", ("place", "")),
    ("brief me on the contract", None), ("what's the weather in pune", None), ("wrap up my day", None)])
def test_what_you_say(text, wanted):
    assert morning.understand(text) == wanted


def test_your_day_in_a_few_sentences(mine, web, cfg, monkeypatch):
    noon = dt.datetime(2030, 3, 5, 18).timestamp()
    monkeypatch.setattr(reminders, "saved", lambda: [{"id": "a", "at": noon, "text": "pay the rent"},
                                                     {"id": "b", "at": noon + 86400, "text": "tomorrow's"}])
    cfg["weather_place"] = ["Pune", 18.52, 73.86]
    assert morning.lines(cfg).splitlines() == [
        "Today: 9:00 AM Standup, Holiday, 2:00 PM Budget review.", "Reminder: pay the rent, 6:00 PM.",
        'Important mail: Sam, "Contract"; alex@example.invalid, "Q3 numbers".', "Pune: 18 to 29 °C, rain, 70% chance of rain."]


def test_one_part_that_fails_doesnt_take_the_others_with_it(mine, web, cfg):
    cfg["weather_place"] = ["Pune", 18.52, 73.86]
    web[1]["forecast"] = ConnectionError("offline")
    said = morning.lines(cfg)
    assert "Standup" in said and "Contract" in said and said.endswith("I couldn't get your weather.")


def test_only_what_you_let_him_read_by_himself(mine, web, cfg):
    cfg["permissions"] = {"calendar_agenda": "ask", "gmail_search": "off"}
    assert morning.lines(cfg) == "" and not web[0]  # and no weather without a place


def test_the_weather_only_gets_the_place(web, cfg):
    assert "Pune, Maharashtra, India" in morning.set_place(cfg, "Pune")
    assert cfg["weather_place"] == ["Pune", 18.52, 73.86]
    morning._weather(cfg)
    assert all(url.startswith("https://") and ".open-meteo.com/v1/" in url for url in web[0])
    assert not any("Tester" in url for url in web[0])
    web[1]["geocoding"] = {}
    assert "can't find" in morning.set_place(cfg, "Nowhereville") and cfg["weather_place"][0] == "Pune"
    web[1]["geocoding"] = ConnectionError("offline")
    assert "couldn't look" in morning.set_place(cfg, "Delhi") and cfg["weather_place"][0] == "Pune"
    morning.set_place(cfg, "")
    assert morning._weather(cfg) == ""


def test_nothing_while_private(mine, web, cfg, assistant):
    private.go()
    assert morning.lines(cfg) == "" and not web[0]
    assert assistant.handle("brief me")[0] == private.NO


def test_off_at_first_then_once_and_only_in_the_morning(at, cfg):
    assert cfg["morning"] == "" and not morning.due(cfg)
    at(7, 0)
    assert "every day" in morning.set_time(cfg, "07:30") and not morning.due(cfg)
    at(7, 50)
    assert morning.due(cfg) and not morning.due(cfg)
    morning.set_time(cfg, "06:00")  # that one has passed
    assert not morning.due(cfg)
    at(5, 0)
    morning.set_time(cfg, "05:30")
    at(9, 0)  # the PC was off till now
    assert not morning.due(cfg)


def test_asking_for_it(mine, assistant):
    said = assistant.handle("Good morning")[0]
    assert said.startswith("Good morning, Tester. Today: 9:00 AM Standup")
    assert all(m.get("others") for m in assistant.brain.history if "Contract" in m["content"])  # Sam wrote that
    assert "Contract" in assistant.handle("brief me")[0]
    assert "at 07:15" in assistant.handle("give me the morning briefing at 7:15")[0]
    assert config.load()["morning"] == "07:15"
    assistant.handle("turn off the morning briefing")
    assert config.load()["morning"] == ""


def test_good_morning_in_the_evening_is_just_a_greeting(mine, at, assistant):
    at(19, 0)
    assert "Standup" not in assistant.handle("good morning")[0]


def test_nothing_connected(assistant, at):
    assert assistant.handle("brief me")[0].startswith("Nothing special today.")


def test_it_comes_by_itself_once(hud_ov, monkeypatch):  # noqa: F811
    shown = []
    buddy.start(shown.append, hud_ov.cfg)
    monkeypatch.setattr(morning, "due", lambda cfg, left=[1]: bool(left and left.pop()))
    monkeypatch.setattr(morning, "lines", lambda cfg: "Today: 9:00 AM Standup.")
    hud_ov._pump_buddy()
    assert wait_until(hud_ov, lambda: shown)
    hud_ov._pump_buddy()
    assert [m.text for m in shown] == ["Good morning.\nToday: 9:00 AM Standup."]


def test_settings(hud_ov):  # noqa: F811
    hud_ov._show_settings("Morning")
    hud_ov._set_morning(morning.DEFAULT)
    hud_ov._show_settings("Morning")
    assert config.load()["morning"] == "08:00"
