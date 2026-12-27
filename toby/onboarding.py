"""First-run onboarding, in the terminal.

Runs automatically the first time you type `toby start`, and any time with
`toby setup`. Six short steps, each its own screen with the beetle on top:

  1. Welcome      what Toby is, what it will and won't do
  2. Name         what Toby calls you
  3. AI brain     Groq key (checked live), or skip: simple commands still work
  4. Voice        on/off, pick a voice, hear it
  5. Startup      wake Toby when you log in to Windows?
  6. Ready        summary, where settings live, wake Toby now

Every answer has a sensible default, so pressing Enter all the way through works.
"""

from __future__ import annotations

from rich.padding import Padding
from rich.prompt import Confirm, Prompt
from rich.text import Text

from . import config, kokoro, theme, ui

STEPS = ("Welcome", "Your name", "AI brain", "Voice", "Startup", "Ready")
GROQ_KEYS_URL = "https://console.groq.com/keys"


def _screen(step: int, state: str, heading: str) -> None:
    """Clear the terminal and draw the beetle, a progress line and the step heading."""
    ui.console.clear()
    scene = ui.Scene(state, "setting things up")
    progress = Text()
    for i, name in enumerate(STEPS, 1):
        style = f"bold {theme.ACCENT}" if i == step else (ui.OK if i < step else "grey35")
        progress.append(("✓ " if i < step else "● " if i == step else "○ ") + name, style=style)
        if i < len(STEPS):
            progress.append("   ", style="grey35")
    scene.line(progress)
    ui.console.print(scene)
    ui.console.print(Padding(Text(heading, style="bold white"), (0, 0, 1, 2)))


def _say(*lines: str | Text, style: str = "grey70") -> None:
    for line in lines:
        ui.console.print(Padding(line if isinstance(line, Text) else Text(line, style=style), (0, 0, 0, 2)))


def _ask(question: str, **kw) -> str:
    return Prompt.ask(Text.assemble(("  › ", f"bold {theme.ACCENT}"), (question, "white")), console=ui.console, **kw)


def _yes(question: str, default: bool) -> bool:
    return Confirm.ask(Text.assemble(("  › ", f"bold {theme.ACCENT}"), (question, "white")), console=ui.console,
                       default=default)


def _continue() -> None:
    ui.console.print()
    Prompt.ask(Text("  Press Enter to continue", style="grey50"), console=ui.console, default="",
               show_default=False)


# ---- the steps -------------------------------------------------------------------------

def step_welcome() -> None:
    _screen(1, "happy", "Hi, I'm Toby.")
    _say("I'm a small assistant that lives on your screen. Type what you want, and I'll do it",
         "on your PC: open apps and sites, find files, check your battery, control music,",
         "set timers, take notes.", "")
    _say(Text.assemble(("How I work\n", "bold white"),
                       ("• ", theme.ACCENT), ("The terminal is only for ", "grey70"), ("toby start", "white"),
                       (" and ", "grey70"), ("toby stop", "white"), (". After that I float on screen.\n", "grey70"),
                       ("• ", theme.ACCENT), ("Ctrl+Space shows or hides me, from anywhere. (Clashes with VS Code? Change it in /settings.)\n",
                                            "grey70"),
                       ("• ", theme.ACCENT), ("Simple commands work offline. Anything else goes to an AI.", "grey70")))
    ui.console.print()
    _say(Text.assemble(("What I won't do\n", "bold white"),
                       ("• ", ui.OK), ("Shut down, run commands or open programs without asking you first.\n",
                                            "grey70"),
                       ("• ", ui.OK), ("Send your settings or key anywhere. They stay on this PC, in ",
                                            "grey70"), (".toby", "white"), (" in your user folder.\n", "grey70"),
                       ("• ", ui.OK), ("Spend more AI tokens than the daily limit you set.", "grey70")))
    _continue()


def step_name(cfg: dict) -> None:
    _screen(2, "idle", "What should I call you?")
    cfg["user_name"] = _ask("Your name", default=config.user_name(cfg) or None) or ""


def step_brain(cfg: dict) -> None:
    from .brain import check_connection

    _screen(3, "thinking", "Connect my brain")
    _say("For anything beyond simple commands, I think with Groq's AI. It's free to start.",
         "You need an API key:", "")
    _say(Text.assemble(("1. ", theme.ACCENT), ("Open ", "grey70"), (GROQ_KEYS_URL, f"underline {theme.ACCENT}"),
                       (" and sign in\n", "grey70"),
                       ("2. ", theme.ACCENT), ("Create API Key → copy it\n", "grey70"),
                       ("3. ", theme.ACCENT), ("Paste it below (it stays hidden as you type)", "grey70")))
    ui.console.print()
    has_key = bool(cfg.get("groq_api_key"))
    if has_key:
        _say("You already have a key saved. Press Enter to keep it.", style="grey50")
    else:
        _say("No key yet? Press Enter to skip. You can add one later with  toby setup.", style="grey50")

    for _ in range(3):
        key = _ask("Groq API key", password=True, default="", show_default=False).strip()
        if not key and not has_key:
            _say("Skipped. I'll handle simple commands until you add a key.", style=ui.WARN)
            break
        candidate = dict(cfg, groq_api_key=key or cfg["groq_api_key"], brain="smart")  # Groq itself has to say yes
        status, detail = ui.check("checking the key", lambda: check_connection(candidate))  # noqa: B023
        if status == "fail":
            _say("That key was rejected. Check you copied all of it, then try again.", style=ui.ERR)
            continue
        cfg["groq_api_key"] = candidate["groq_api_key"]
        if status == "warn":
            _say("Saved. I couldn't reach Groq right now, so I'll check again when I start.", style=ui.WARN)
        break
    _continue()


def step_voice(cfg: dict) -> None:
    from .voice import Voice

    _screen(4, "talking", "Let's talk")
    _say(Text.assemble(("You can talk to me: ", "grey70"), ("hold Ctrl+Space, speak, let go", "white"),
                       (". The mic is only on while you hold the key,\nand the recording goes to Groq to "
                        "become text (it needs the AI key).", "grey70")), "")
    _say("I always reply in text. I can also say my replies out loud.", "")
    cfg["voice"] = _yes("Speak replies out loud?", cfg["voice"])
    if not cfg["voice"]:
        return
    if kokoro.chosen(cfg):
        now = kokoro.kind(cfg["natural_voice"])
        pick = _ask("Voice, female or male", choices=["female", "male"], default=now)
        if pick != now:
            cfg["natural_voice"] = next(v for v in kokoro.VOICES if kokoro.kind(v) == pick)
        _say("" if kokoro.downloaded() else "I'll download my voice once, about 209 MB, when I wake up. "
             "Until then I use a Windows voice.", "Play a sample, or pick another one, in /settings.", "")
        return
    if cfg["voice_engine"] == "natural":
        _say("My natural voice isn't installed on this PC. Get it later with \"Install it\" in /settings.",
             "Until then I use a Windows voice.", "", style=ui.WARN)
    with ui.console.status("  loading voices…", spinner="dots"):
        probe = Voice(True)
        voices = probe.voices()
        probe.close()
    if not voices:
        _say("I couldn't find a Windows voice on this PC, so I'll stay text-only for now.", style=ui.WARN)
        cfg["voice"] = False
        _continue()
        return
    ui.console.print()
    for i, v in enumerate(voices, 1):
        _say(Text.assemble((f"{i}. ", theme.ACCENT), (v.split(" - ")[0].replace("Microsoft ", ""), "white"),
                           (f"   {v.split(' - ')[1]}" if " - " in v else "", "grey50")))
    current = next((i for i, v in enumerate(voices, 1) if cfg["voice_name"] and cfg["voice_name"] in v), 1)
    while True:
        pick = _ask("Voice", choices=[str(i) for i in range(1, len(voices) + 1)], default=str(current))
        cfg["voice_name"] = voices[int(pick) - 1].split(" - ")[0]
        demo = Voice(True, cfg["voice_name"], cfg["voice_rate"])
        demo.say(f"Hello{', ' + cfg['user_name'] if cfg.get('user_name') else ''}. I'm Toby.")
        demo.wait(6)
        demo.close()
        if _yes("Keep this voice?", True):
            break
        current = int(pick)


def step_startup(currently_on: bool = False) -> bool:
    _screen(5, "idle", "Wake up with Windows?")
    _say("I can appear automatically when you log in, so I'm always one Ctrl+Space away.",
         "No terminal window opens; I just show up. You can turn this off with  toby autostart off.", "")
    return _yes("Start Toby when you log in?", currently_on)


def step_ready(cfg: dict, autostart: bool, offer_start: bool = True) -> bool:
    _screen(6, "happy", "All set.")
    rows = [
        ("Name", cfg.get("user_name") or "not set"),
        ("AI brain", f"Groq · {cfg['model']}" if config.api_key(cfg) else "not connected · simple commands only"),
        ("Voice", (kokoro.label(cfg) or "Windows default") if cfg["voice"] else "off (text only)"),
        ("Startup", "with Windows" if autostart else "only when you run toby start"),
        ("Daily AI limit", f"{cfg['daily_token_budget']:,} tokens"),
    ]
    for label, value in rows:
        _say(Text.assemble(("✓ ", f"bold {ui.OK}"), (f"{label:<16}", "grey70"), (value, "white")))
    ui.console.print()
    _say(f"Saved to {config.CONFIG_FILE}.",
         "Change anything later with /settings in the bar, or by running  toby setup  again.", style="grey50")
    ui.console.print()
    return _yes("Wake Toby now?", True) if offer_start else False


def run(cfg: dict | None = None, offer_start: bool = True) -> bool:
    """Walk through onboarding and save. Returns True if the user wants Toby started now."""
    from .cli import _startup_file, set_autostart

    cfg = cfg or config.load()
    step_welcome()
    step_name(cfg)
    step_brain(cfg)
    step_voice(cfg)
    autostart = step_startup(_startup_file().exists())
    set_autostart(autostart, quiet=True)
    cfg["onboarded"] = True
    config.save(cfg)
    start_now = step_ready(cfg, autostart, offer_start)
    if start_now:
        ui.console.clear()
    return start_now
