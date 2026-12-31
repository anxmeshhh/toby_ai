"""Everyday commands in Hindi and Hinglish, without the AI. In Latin letters or in देवनागरी, mixed with English.

    "volume kam kar aur spotify chala"                → both, in that order
    "kal subah 8 baje meeting ke liye remind kar dena" → a reminder, tomorrow at 8 AM
    "kal wala project khol de"                         → the project you worked on yesterday

understand() gives the steps only when it's sure about the whole sentence; anything else goes to the AI as you said it.
A time that could mean two things ("kal 8 baje") is a question, never a guess. Times are the PC's own local time.
"""

from __future__ import annotations

import datetime as dt
import re

# how it's written → the word the patterns below use
_SAME = {
    "kal": "kal कल", "parso": "parso parson परसों", "aaj": "aaj aj आज today", "tomorrow": "tomorrow",
    "subah": "subah subha subeh savere sawere सुबह सवेरे morning", "dopahar": "dopahar dopeher dopehar dupahar दोपहर afternoon",
    "shaam": "shaam sham शाम evening", "raat": "raat rat रात night",
    "baje": "baje bajey bje बजे", "minute": "minute minutes min mins minat मिनट", "ghanta": "ghanta ghante ghanto hour hours घंटा घंटे घण्टे",
    "din": "din days day दिन", "baad": "baad bad बाद", "mein": "mein me main में", "wala": "wala wali vala vali waala वाला वाली",
    "khol": "khol kholo kholna kholiye खोल खोलो खोलना open", "chala": "chala chalao chalana chaalu chalu chala_ laga lagao lagana चला चलाओ चालू लगा लगाओ start play",
    "band": "band bandh बंद बन्द", "rok": "rok roko rokna रोक रोको pause", "kar": "kar karo karna kariye kr कर करो करना",
    "do": "do de dena dijiye dijiyega dedo दो दे देना दीजिए", "na": "na zara jara please plz pls yaar bhai ना ज़रा जरा यार भाई प्लीज़",
    "thoda": "thoda thodi थोड़ा थोड़ी", "kam": "kam kum dheere dheema कम धीरे धीमा down", "badha": "badha badhao badhana tez tej zyada jyada बढ़ा बढ़ाओ तेज़ तेज up",
    "volume": "volume awaaz awaz avaz avaaz aawaz aawaaz sound वॉल्यूम आवाज़ आवाज", "gaana": "gaana gana gaane gane song songs music गाना गाने म्यूजिक",
    "agla": "agla agle agli next अगला अगले", "pichla": "pichla pichhla pichle pichli previous पिछला पिछले",
    "remind": "remind reminder रिमाइंड रिमाइंडर", "yaad": "yaad yad याद", "dila": "dila dilao dilana dilwa dilwana दिला दिलाना दिलाओ",
    "mujhe": "mujhe mujhko muje मुझे", "ke": "ke के", "ki": "ki kii की कि", "ka": "ka का", "ko": "ko को", "liye": "liye lie liy लिए",
    "aur": "aur and और", "phir": "phir fir then फिर", "project": "project प्रोजेक्ट", "timer": "timer टाइमर", "lock": "lock लॉक",
    "sadhe": "sadhe saadhe साढ़े", "sava": "sava sawa सवा", "paune": "paune पौने",
    "spotify": "spotify स्पॉटिफाई", "chrome": "chrome क्रोम", "youtube": "youtube यूट्यूब", "whatsapp": "whatsapp व्हाट्सएप व्हाट्सऐप",
    "somvar": "somvar somwar monday सोमवार", "mangalvar": "mangalvar mangalwar tuesday मंगलवार", "budhvar": "budhvar budhwar wednesday बुधवार",
    "guruvar": "guruvar guruwar thursday गुरुवार", "shukravar": "shukravar shukrawar friday शुक्रवार", "shanivar": "shanivar shaniwar saturday शनिवार",
    "ravivar": "ravivar raviwar itvar itwar sunday रविवार इतवार",
}
_WORD = {spelled: word for word, all_of_them in _SAME.items() for spelled in all_of_them.split()}
_NUMBERS = {"ek": 1, "एक": 1, "do": 2, "teen": 3, "तीन": 3, "char": 4, "chaar": 4, "चार": 4, "paanch": 5, "panch": 5, "पांच": 5, "पाँच": 5, "chhe": 6, "che": 6,
            "chah": 6, "छह": 6, "छः": 6, "saat": 7, "सात": 7, "aath": 8, "आठ": 8, "nau": 9, "नौ": 9, "das": 10, "दस": 10, "gyarah": 11, "ग्यारह": 11,
            "barah": 12, "baarah": 12, "बारह": 12, "pandrah": 15, "पंद्रह": 15, "bees": 20, "बीस": 20, "tees": 30, "तीस": 30, "chalis": 40, "पैंतालीस": 45,
            "aadha": .5, "aadhe": .5, "adhe": .5, "आधे": .5, "dedh": 1.5, "डेढ़": 1.5, "dhai": 2.5, "ढाई": 2.5}
_DAYS = "somvar mangalvar budhvar guruvar shukravar shanivar ravivar".split()
# Without one of these it isn't Hindi, and the English ways of core.py know it better
_HINDI = set("kal parso aaj subah dopahar shaam raat baje ghanta baad wala khol chala rok kar thoda kam badha gaana agla pichla yaad dila mujhe liye".split())
_ENGLISH = set("today morning afternoon evening night hour hours days day open start play pause down up song songs music next previous sound tomorrow".split())

_NUM = r"(?:\d{1,3}(?:\.\d+)?|" + "|".join(_NUMBERS) + ")"
_END = r"(?: (?:kar|do|na|abhi|jaldi))*"  # "kar do na"
_NOT_SO = re.compile(r"\b(?:mat|nahi|nahin|kya|kyu|kyun|kyon|kaise|kab|kaun|kaunsa|agar|jab|har|roz|every|मत|नहीं|क्या|क्यों|कैसे|कब|अगर|जब|हर|रोज़|रोज)\b")

_SIMPLE = [(re.compile(rf"(?:na )*{pattern}{_END}"), step) for pattern, step in (
    (r"(?:mera |pc ka |laptop ka )?volume(?: ko)?(?: thoda)*(?: aur)?(?: thoda)* kam", ("key", "volume_down", "Turning it down.")),
    (r"(?:mera |pc ka |laptop ka )?volume(?: ko)?(?: thoda)*(?: aur)?(?: thoda)* badha", ("key", "volume_up", "Turning it up.")),
    (r"volume band", ("key", "mute", "Muted.")),
    (r"(?:gaana|spotify) (?:band|rok)", ("music", "pause", "Pressed play/pause.")),
    (r"gaana chala", ("music", "play", "Pressed play/pause.")),
    (r"agla gaana(?: chala)?", ("music", "next", "Skipping.")),
    (r"pichla gaana(?: chala)?", ("music", "previous", "Going back.")),
    (r"(?:pc|laptop|computer|screen|mera pc|mera laptop)(?: ko)? lock", ("lock",)),
    (r"kal wala project(?: ko)? khol", ("project", -1)), (r"aaj wala project(?: ko)? khol", ("project", 0)), (r"parso wala project(?: ko)? khol", ("project", -2)),
)]
_VOLUME = re.compile(rf"volume(?: ko)? (\d{{1,3}})(?: ?%| percent)?(?: (?:pe|par|tak|पर))?{_END}")
_TIMER = re.compile(rf"(?:(?P<for>.+?) ke liye )?(?P<n>{_NUM}) (?P<unit>minute|ghanta) ka timer(?: chala| set)?{_END}")
_OPEN = re.compile(rf"(?:na )*(?P<app>[\w.+-]+(?: [\w.+-]+){{0,2}}?)(?: ko)? (?:khol|chala){_END}")
_PART_OF_MORE = re.compile(r"\b(?:gaana|wala|ka|ke|ki|mein|pe|par|se|ko|timer|project|file|folder|mera|meri|mere|naya|nayi|wo|woh|ye|yeh|isko|usko|ise|use)\b")

_ASKS = re.compile(rf"(?:remind(?:er)?(?: (?:kar|chala|set|daal|do))?|(?:ki )?yaad (?:dila|karwa|kara)){_END}")
_CLOCK = re.compile(rf"\b(?:(?P<bit>sadhe|sava|paune) )?(?P<h>{_NUM})(?::(?P<m>\d\d))? ?(?:(?P<ap>am|pm)|baje)(?: (?P<ap2>am|pm))?(?: ko| ke| tak| par| pe)?(?=\s|$)")
_AFTER = re.compile(rf"\b(?P<n>{_NUM}) (?P<unit>minute|ghanta|din)(?: ke)? (?:baad|mein)\b")
_DAY = re.compile(rf"\b(?P<day>aaj|kal|tomorrow|parso|{'|'.join(_DAYS)})\b(?: ko| ke| ki)?")
_PART = re.compile(r"\b(?P<part>subah|dopahar|shaam|raat)\b(?: ko| ke| ki| mein)?")


def _tokens(text: str) -> tuple[list[str], list[str]]:
    """(the words as the patterns know them, the same words as you wrote them)"""
    text = text.translate(str.maketrans("०१२३४५६७८९", "0123456789")).replace("।", " ")
    text = re.sub(r"(\d)(am|pm|baje|min)\b", r"\1 \2", text, flags=re.I)
    text = re.sub(r"\b(kar|dila|khol|chala|badha|laga)(do|de|dena)\b", r"\1 \2", text, flags=re.I)  # "kardo"
    yours = [w for w in (w.strip("\"'“”,.!?;") for w in text.split()) if w]
    return [_WORD.get(w.lower(), w.lower()) for w in yours], yours


def understand(text: str, now: dt.datetime | None = None) -> list[tuple] | None:
    """The steps, in order, or None when this isn't Hindi or not all of it is clear. A step is
    ("key", action, what to say), ("music", action, what to say), ("volume", level), ("open", app), ("lock",), ("project", days from today),
    ("timer", minutes, for what), ("remind", when, for what), or on its own ("ask", question)."""
    words, yours = _tokens(text)
    if not any(w in _HINDI and y.lower() not in _ENGLISH for w, y in zip(words, yours)) or _NOT_SO.search(" ".join(words)):
        return None
    one = _one(words, yours, now)
    if one:
        return [one]
    steps, start = [], 0
    for end in [*(i for i, w in enumerate(words) if w in ("aur", "phir")), len(words)]:
        if end > start:  # "aur phir"
            steps.append(_one(words[start:end], yours[start:end], now))
        start = end + 1
    return steps if len(steps) > 1 and all(steps) and not any(s[0] == "ask" for s in steps) else None


def answered(before: str, answer: str, now: dt.datetime | None = None) -> list[tuple] | None:
    """The steps for `before`, now that you answered its question: "subah", "8 PM", "kal shaam 6 baje". None if that's no answer to it."""
    said = " ".join(_tokens(answer)[0])
    if re.fullmatch(r"\d{1,2}(?::\d\d)?", said):
        said += " baje"
    rest, old = said, " ".join(_tokens(before)[1])
    known = " ".join(_tokens(before)[0])
    for pattern in (_AFTER, _CLOCK, _DAY, _PART):
        m = pattern.search(rest)
        if m:
            rest = rest[:m.start()] + rest[m.end():]
            if m := pattern.search(known):  # the answer takes its place
                first, n = known.count(" ", 0, m.start()), len(m[0].split())
                yours, words = old.split(" "), known.split(" ")
                old, known = (" ".join([*w[:first], *w[first + n:]]) for w in (yours, words))
    return understand(f"{said} {old}", now) if said and not rest.strip() else None


def _one(words: list[str], yours: list[str], now: dt.datetime | None) -> tuple | None:
    said = " ".join(words)
    for pattern, step in _SIMPLE:
        if pattern.fullmatch(said):
            return step
    if m := _VOLUME.fullmatch(said):
        return ("volume", min(100, int(m[1])))
    if m := _TIMER.fullmatch(said):
        return ("timer", _number(m["n"]) * (60 if m["unit"] == "ghanta" else 1), _yours(said, yours, m.span("for")) if m["for"] else "timer")
    if _ASKS.search(said):
        return _remind(said, yours, now or dt.datetime.now())
    m = _OPEN.fullmatch(said)
    if m and not _PART_OF_MORE.search(m["app"]) and not {"aur", "phir"} & set(words):
        return ("open", _yours(said, yours, m.span("app")).lower() if m["app"] not in _SAME else m["app"])
    return None


def _number(word: str) -> float:
    return _NUMBERS.get(word) or float(word)


def _yours(said: str, yours: list[str], span: tuple[int, int]) -> str:
    """Your own words for this part of the sentence, with your capitals."""
    first = said.count(" ", 0, span[0])
    return " ".join(yours[first:first + said.count(" ", *span) + 1])


def _remind(said: str, yours: list[str], now: dt.datetime) -> tuple | None:
    found = {}
    left = said
    for name, pattern in (("asks", _ASKS), ("after", _AFTER), ("clock", _CLOCK), ("day", _DAY), ("part", _PART)):
        m = pattern.search(left)
        if m:
            found[name] = m
            left = left[:m.start()] + re.sub(r"\S+", "\0", m[0]) + left[m.end():]  # the words keep their places
            if pattern.search(left):  # two times or two reminders in one sentence
                return None
    kept = [(w, y) for w, y in zip(left.split(" "), yours) if w != "\0"]
    while kept and kept[0][0] in ("mujhe", "na", "ki", "ke", "ko", "ek"):
        kept.pop(0)
    while kept and kept[-1][0] in ("mujhe", "na", "ki", "ka", "ke", "ko", "liye", "hai", "baare", "mein", "kar", "do"):
        kept.pop()
    if any(w in ("aur", "phir") for w, _ in kept):
        return None  # maybe two jobs
    what = " ".join(y for _, y in kept) or "reminder"
    when = _when(found, now)
    return ("ask", when) if isinstance(when, str) else ("remind", when, what)


def _when(found: dict, now: dt.datetime) -> dt.datetime | str:
    """The moment, or the one question that is left."""
    if after := found.get("after"):
        if set(found) & {"clock", "part", "day"}:
            return "When exactly should I remind you?"
        return now + dt.timedelta(minutes=_number(after["n"]) * {"minute": 1, "ghanta": 60, "din": 24 * 60}[after["unit"]])
    day, part, clock = (found[k] if k in found else None for k in ("day", "part", "clock"))
    part = part["part"] if part else ""
    if not clock:
        return f"What time in the {dict(subah='morning', dopahar='afternoon', shaam='evening', raat='night')[part]}?" if part else "What time should I remind you?"
    ap = clock["ap"] or clock["ap2"]
    hours = _number(clock["h"]) + int(clock["m"] or 0) / 60 + {"sadhe": .5, "sava": .25, "paune": -.25}.get(clock["bit"], 0)
    if not 0 <= hours < 24.01 or hours % 1 and _number(clock["h"]) % 1:
        return "What time exactly?"
    day = day["day"] if day else ""
    if day in ("kal", "tomorrow", "parso") and now.hour < 4:  # it's after midnight, but you haven't slept yet
        return f"It's {now:%A} already. Which day do you mean?"
    date = now.date() + dt.timedelta(days={"kal": 1, "tomorrow": 1, "parso": 2}.get(day, 0))
    if day in _DAYS:
        date += dt.timedelta(days=(_DAYS.index(day) - now.weekday()) % 7 or 7)

    def at(h: float) -> dt.datetime:
        return dt.datetime.combine(date, dt.time()) + dt.timedelta(minutes=round(h * 60))

    twelve = hours - 12 if 12 <= hours < 13 else hours  # "12 baje" is 0 on a clock with twelve hours
    if hours >= 13:
        choices = [at(hours)]
    elif ap:
        choices = [at(twelve + (12 if ap == "pm" else 0))]
    elif part == "raat":
        if twelve < 5 and twelve >= 1:
            return f"{clock[0].split(' ')[0]} at night: which date is that?"
        choices = [at(24 + twelve if twelve < 1 else twelve + 12)]
    elif part:
        choices = [at(twelve + (0 if part == "subah" or part == "dopahar" and hours == 11 else 12))]
        if not {"subah": 3 <= hours < 12, "dopahar": 11 <= hours < 13 or hours < 5, "shaam": 3 <= hours < 10}[part]:
            return "What time exactly, AM or PM?"
    else:
        choices = [at(twelve), at(twelve + 12)]
    coming = [c for c in choices if c > now]
    if not coming and not day:
        return choices[0] + dt.timedelta(days=1)
    if not coming:
        return "That time is over already. When should I remind you?"
    if len(coming) > 1 and day:
        return f"{_clock(choices[0])} or {_clock(choices[1])}?"
    return coming[0]


def _clock(at: dt.datetime) -> str:
    return f"{at:%I:%M %p}".lstrip("0").replace(":00", "")
