"""Ready-made recipes: clear requests that need no AI. No real app is touched."""

import pytest
from test_overlay import hud_ov, ov, stub_window_manager  # noqa: F401  (ov, hud_ov: fixtures)

from toby import core, hud_pages, recipes, tools
from toby.apps import ready


def steps(text, cfg):
    found = ready.find(text, cfg)
    return found and found["steps"]


@pytest.mark.parametrize("text, to, said", [
    ("Hey Toby, open WhatsApp, go to Mom and type I'll be late", "Mom", "I'll be late"),
    ("message Mom on WhatsApp that I'll be late.", "Mom", "I'll be late."),
    ("please text Priya Sharma on whatsapp: Lunch at 1: ok?", "Priya Sharma", "Lunch at 1: ok?"),
    ("open whatsapp and find Family group, then say see you all there", "Family group", "see you all there")])
def test_messages_keep_your_exact_words(cfg, text, to, said):
    assert steps(text, cfg) == [["message_contact", {"to": to, "text": said, "app": "WhatsApp"}]]


@pytest.mark.parametrize("text, to, said", [
    ("message Robin 1 hi", "Robin 1", "hi"), ('Message Robin 1 "Hi"', "Robin 1", "Hi"),
    ("open whatsapp message Robin 1 hi", "Robin 1", "hi"), ("open WhatsApp and message Nina Hi", "Nina", "Hi"),
    ("go to whatsapp and message nina Hi", "nina", "Hi"), ("Go to WhatsApp, find Mom and say hi", "Mom", "hi"),
    ("text Mom: I'll be late", "Mom", "I'll be late"), ("message Mom I'll be there at 6?", "Mom", None),
    ("message Mom that I'll be there at 6", "Mom", "I'll be there at 6"), ("message mom I’m late", "mom", "I’m late"),
    ("message Mom on whatsapp hi", "Mom", "hi"), ("message Mom saying hi on whatsapp", "Mom", "hi"),
    ("send a message to Mom saying see you at 5", "Mom", "see you at 5"), ("send hi to Mom", "Mom", "hi"),
    ("say good night to Mom on whatsapp", "Mom", "good night"), ("whatsapp Mom that I'm late", "Mom", "I'm late")])
def test_a_message_in_everyday_words(cfg, text, to, said):
    wanted = said and [["message_contact", {"to": to, "text": said, "app": "WhatsApp"}]]
    assert steps(text, cfg) == wanted


def test_a_message_goes_through_the_app_you_name(cfg, monkeypatch):
    assert steps("send hi to Sam on telegram", cfg)[0][1]["app"] == "Telegram"
    monkeypatch.setattr(tools, "app_index", lambda refresh=False: [("Word", "word")])
    assert steps("message Mom hi", cfg) is None  # no WhatsApp here: the AI asks where
    assert steps("open whatsapp and message Mom hi", cfg)


@pytest.mark.parametrize("text", [
    "message Mom", "message Mom something nice", "message Mom a happy birthday wish", "message Mom wishing happy birthday",
    "message Mom hi at 6 pm", "message Mom good morning in Hindi", "message Mom hi on instagram", "message her hi",
    "text me that I'm late", "message from Bob: hi", "message Mom and Dad hi", "message Mom hi and then open spotify",
    "send the file to Mom", "say hi to everyone", "send thanks to Mom to Dad", "message Mom about lunch: what time",
    "message Mom on slack that I'm late", "message Mom that I'm late on slack", "message Mom hi tomorrow"])
def test_a_message_that_needs_thought_goes_to_the_ai(cfg, text):
    assert ready.find(text, cfg) is None


@pytest.mark.parametrize("text", [
    "message her on whatsapp that I'll be late", "message Mom on whatsapp something nice",
    "open whatsapp, go to Mom and write a birthday wish", "open whatsapp", "play it on spotify", "open that in vs code",
    "message Mom on whatsapp that I'm late and then open spotify", "email sam in outlook about lunch",
    "open my project folder in vs code", "what can I play on spotify?", "how do I open a project in vs code"])
def test_anything_less_clear_goes_to_the_ai(cfg, text):
    assert ready.find(text, cfg) is None


@pytest.mark.parametrize("text, wanted", [
    ("email sam@x.com in Outlook about lunch saying see you at 1",
     ["compose", {"target": "outlook", "to": "sam@x.com", "subject": "lunch", "body": "see you at 1"}]),
    ("email sam@x.com in outlook about lunch", ["compose", {"target": "outlook", "to": "sam@x.com", "subject": "lunch"}]),
    ("find lofi beats on Spotify!", ["compose", {"target": "spotify", "subject": "lofi beats"}]),
    ("open my toby ai project in VS Code", ["vscode_open", {"target": "toby ai"}])])
def test_other_apps(cfg, text, wanted):
    assert steps(text.rstrip("!"), cfg) == [wanted]


@pytest.mark.parametrize("text, what", [
    ("play straight up by karan aujla", "straight up by karan aujla"), ("Play straight up.", "straight up"),
    ("hey toby, can you play Shake It Off by Taylor Swift?", "Shake It Off by Taylor Swift"),
    ("change the song to “straight up by karan aujla”", "straight up by karan aujla"),
    ("play let it be on spotify", "let it be"), ("open spotify and play starboy", "starboy"),
    ("Open Spotify, then play Shake It Off by Taylor Swift.", "Shake It Off by Taylor Swift"),
    ('Play me a song in spotify named "straiht up"', "straiht up"), ("play a song called halo by beyonce", "halo by beyonce"),
    ("play me the track titled Me Too on spotify", "Me Too"), ("open spotify and play the song named starboy", "starboy"),
    ("play halo by beyonce from spotify", "halo by beyonce from spotify"), ("play called out by nobody", "out by nobody"),
    ("go to spotify and play starboy on spotify", "starboy"), ("open spotify, play starboy", "starboy"), ("play my way by frank sinatra", "my way by frank sinatra")])
def test_a_song_by_name_is_played_in_spotify(cfg, pc, text, what):
    found = ready.find(text, cfg)
    assert found == {"steps": [["play_song", {"song": what}]], "done": ""}  # the skill says what really plays


@pytest.mark.parametrize("text", [
    "play", "play some music", "play the next song", "play that song I like", "play something by adele", "play it again",
    "play my playlist", "play lofi on youtube", "play chess with me", "play the trailer of dune", "play whatsapp",
    "play halo by beyonce and lock my pc", "play lofi at 6 pm", "play lofi, then open chrome", "play intro.mp4",
    "open spotify and play some music", "open spotify and play starboy and lock my pc", "open spotify and play it",
    "open spotify and play starboy at 6 pm", "open spotify and play starboy, then open chrome", "open spotify and chrome",
    "play me starboy", "play me too by meghan trainor", "play me a song", "play a song in spotify", "play a song named",
    "play that song on spotify", "play lofi and then open chrome on spotify"])
def test_not_a_song_by_name_goes_to_the_ai(cfg, text):
    assert ready.find(text, cfg) is None


def test_without_spotify_the_ai_decides(cfg, monkeypatch):
    monkeypatch.setattr(tools, "app_index", lambda refresh=False: [("Word", "word")])
    assert ready.find("play halo by beyonce", cfg) is None
    found = ready.find("play halo by beyonce on spotify", cfg)  # Spotify's web page then: only a search
    assert found["steps"] == [["compose", {"target": "spotify", "subject": "halo by beyonce"}]]
    assert found["done"] == "Here's halo by beyonce in Spotify. Press play on the one you want."
    assert ready.find("open spotify and play halo by beyonce", cfg) == found


def test_every_example_works(cfg, monkeypatch):
    monkeypatch.setattr(tools, "find_files", lambda name: f"C:\\{name}.xlsx")
    for r in ready.READY:
        if r.example:
            assert ready.find(r.example, cfg), r.example


def test_excel_opens_the_only_workbook_found(cfg, monkeypatch):
    found = ["C:\\budget.xlsx", "C:\\budget.pdf"]
    monkeypatch.setattr(tools, "find_files", lambda name: "\n".join(found))
    assert steps("open my budget sheet in excel", cfg) == [["open_path", {"path": "C:\\budget.xlsx"}]]
    found.append("C:\\budget old.csv")
    assert steps("open my budget sheet in excel", cfg) is None  # the AI asks which
    found.pop()
    tools.set_permission("find_files", "off", cfg)
    assert steps("open my budget sheet in excel", cfg) is None


@pytest.fixture
def toby(cfg, events, monkeypatch):
    a = core.Assistant(cfg, events)
    a.asked, a.did = [], []
    a.brain.ask = lambda text: a.asked.append(text) or "from the AI"
    a.answer = "ok"
    monkeypatch.setattr(a, "run_tool", lambda name, args: a.did.append(name) or a.answer)
    return a


ASK = "message Mom on WhatsApp that I'll be late"


def test_done_without_the_ai(toby):
    toby.answer = "Sent to Mom ❤️ in WhatsApp."  # the chat it really went to
    assert toby.handle(ASK) == (toby.answer, True)
    assert toby.did == ["message_contact"] and not toby.asked


def test_the_ai_hears_why_it_did_not_work(toby):
    toby.answer = "error: several chats match “Mom”: Mom Work, Mom Home. Ask the user which one"
    assert toby.handle(ASK) == ("from the AI", True)
    assert "Mom Work, Mom Home" in toby.asked[0] and toby.asked[0].startswith(ASK)


def test_a_song_by_name_never_just_presses_play(toby):
    toby.answer = "Playing Straight Up by Karan Aujla.\nnote: for the AI"
    assert toby.handle("play straight up by karan aujla")[0] == "Playing Straight Up by Karan Aujla."
    assert toby.did == ["play_song"] and not toby.asked


def test_your_no_ends_it(toby):
    toby.answer = "error: the user declined. Do not try again unless they ask."
    assert toby.handle(ASK) == ("Okay, I won't.", True) and not toby.asked


def test_listed_on_the_skills_page(hud_ov):  # noqa: F811
    hud_ov.cfg["hud_after_open"] = "full"
    h = hud_ov.hud
    for key in ("open a and b", "open c and d", "open e and f", "open g and h", "open i and j", "open k and l"):
        recipes.learn(key, [("media_keys", {"action": "mute"}, "ok"), ("media_keys", {"action": "mute"}, "ok")])
    h.set_page("skills")
    h._frame()
    x1, y1, x2, y2 = h.pbox["recipes"]
    chips = [h.c.bbox(f"ready_{r.app.replace(' ', '_')}") for r in ready.READY if r.example]
    assert all(x1 < a and y1 + 40 < b and c < x2 and d < y2 for a, b, c, d in chips)
    learned = [h.c.bbox(i) for i in h.c.find_withtag("live") if h.c.type(i) == "text"
               and h.c.itemcget(i, "text").startswith("worked ")]
    assert learned and max(b[3] for b in learned) <= min(c[1] for c in chips)  # they don't cover each other
    assert not any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
                   for i, a in enumerate(chips) for b in chips[:i])
    assert h.c.tag_bind("ready_WhatsApp", "<Button-1>")
    hud_pages.type_for_you(h, ready.READY[0].example)
    assert h.entry.get() == "message Mom on WhatsApp that I'll be late"
