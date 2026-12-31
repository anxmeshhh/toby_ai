"""How Toby talks: short or long, relaxed or formal, with or without a joke. Set by words or in /settings.

    "keep it short", "be more formal", "no jokes", "talk more relaxed"

It only changes the sentences he makes up himself. What he may do, what he asks before, and how honest he is about a
result are decided elsewhere and never look at this.
"""

from __future__ import annotations

import re

# setting → choice → (what the AI is told, how Toby confirms it); the first one is how he comes
CHOICES = {
    "answers": {"short": ("1-3 short sentences", "Okay, I'll keep it short."),
                "long": ("up to 6 sentences when there is something to explain, else 1-3", "Okay, I'll explain a bit more.")},
    "tone": {"relaxed": ("calm and capable, like a friend who knows computers", "Okay, relaxed it is."),
             "formal": ("calm, capable and formal: full sentences, no slang", "Very well. I will be more formal.")},
    "humor": {"on": ("lightly witty", "Okay, a joke now and then."), "off": ("without jokes", "Okay, no jokes.")},
}
_VERY = r"(?:(?:a )?(?:bit|little|lot|much) )?(?:more )?"
_END = r"(?: (?:from now on|with me|always|in general|again))*"
WORDS = [(key, choice, re.compile(pattern + _END)) for key, choice, pattern in (
    ("answers", "short", r"(?:keep (?:it|your answers|your replies) (?:short|shorter|brief)|(?:give me |use )?(?:short|shorter) (?:answers|replies)|(?:talk|say) less|be (?:brief|briefer|less wordy))"),
    ("answers", "long", rf"(?:(?:give me |use )?(?:long|longer|more detailed) (?:answers|replies)|explain more|be {_VERY}detailed)"),
    ("tone", "formal", rf"(?:be|talk|speak|sound) {_VERY}(?:formal|formally|professional|professionally|polite)"),
    ("tone", "relaxed", rf"(?:be|talk|speak|sound) (?:{_VERY}(?:relaxed|casual|casually|informal|chill|friendly)|less formal|less formally)"),
    ("humor", "off", r"(?:no (?:more )?jokes|stop (?:joking|making jokes|being funny)|be serious|don't (?:joke|make jokes))"),
    ("humor", "on", rf"(?:be {_VERY}(?:funny|funnier|witty)|you (?:can|may) joke(?: again)?|joke (?:more|again)|make (?:more )?jokes)"),
)]


def chosen(cfg: dict, key: str) -> str:
    """The setting, or how he comes when config.json holds something else."""
    return cfg.get(key) if cfg.get(key) in CHOICES[key] else next(iter(CHOICES[key]))


def told(cfg: dict) -> dict:
    """For the AI's instructions: {"answers", "tone", "humor"} in words."""
    return {key: CHOICES[key][chosen(cfg, key)][0] for key in CHOICES}


def understand(t: str) -> tuple[str, str] | None:
    """(setting, choice) when the whole request (normalized) is about how he talks."""
    return next(((key, choice) for key, choice, pattern in WORDS if pattern.fullmatch(t.replace("’", "'"))), None)


def following(cfg: dict, key: str) -> str:
    """The next choice, for the button."""
    all_of_them = list(CHOICES[key])
    return all_of_them[(all_of_them.index(chosen(cfg, key)) + 1) % len(all_of_them)]
