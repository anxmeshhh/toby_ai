"""A small Toby in a process of its own, for the tests that stop him halfway: python crash.py <folder> <where to stop>

He writes report.txt on a made-up Desktop, then "sends" a mail (a line in outbox.txt). At the spot named he prints HERE and
waits to be killed. Nothing real is touched: a made-up home, no sign-ins, no AI, no network."""

import os
import sys
import time
from pathlib import Path

folder, spot = Path(sys.argv[1]), sys.argv[2]
os.environ["TOBY_HOME"] = str(folder / "home")

import keyring  # noqa: E402
from keyring.backends import null  # noqa: E402

keyring.set_keyring(null.Keyring())
sys.path.insert(0, str(Path(__file__).parent.parent))

from toby import buddy, config, core, journal, tasks, tools  # noqa: E402
from toby.connectors import gmail  # noqa: E402

REQUEST = "write a report and mail it to Sam"
STEPS = [("desktop_doc", {"action": "replace", "name": "report.txt", "text": "the new report"}),
         ("gmail_send", {"to": "sam@example.com", "subject": "Report", "body": "Here it is"})]


def here(name: str) -> None:
    if name == spot:
        print("HERE", flush=True)
        time.sleep(60)


class Events:
    def __getattr__(self, name):
        return lambda *a: 0

    runner = in_full = result = step_undo = None

    def confirm(self, question):
        here("asking" if "email" in question else "")
        return True


def send(to, subject, body, cc="", bcc=""):
    with (folder / "outbox.txt").open("a") as f:
        f.write(f"{to}\n")
    here("sent")
    return f"sent to {to}"


def fakes() -> None:
    (folder / "desktop").mkdir(exist_ok=True)
    tools.known_folder = lambda name: folder / "desktop"
    tools.TOOLS["gmail_send"] = {**gmail.CONNECTOR.tools["gmail_send"], "fn": send}


def main() -> None:
    fakes()
    (folder / "desktop" / "report.txt").write_text("the old report")
    write, doing, over = config.write_file, journal.doing, journal.over
    at = {"n": 0}

    def write_file(path, data):
        here("writing" if path.name == "report.txt" else "")
        write(path, data)
        here("written" if path.name == "report.txt" else "")

    def doing_(step, seen, out):
        doing(step, seen, out)
        at["n"] += 1
        here(f"saved {at['n']}")

    def over_(step, state):
        here(f"over {at['n']}")
        over(step, state)
        here(f"noted {at['n']}")

    config.write_file, journal.doing, journal.over = write_file, doing_, over_
    buddy.start(None, {})
    assistant = core.Assistant(config.load(), Events())

    def ask(text):
        here("thinking")
        for name, args in STEPS:
            assistant._ai_step(name, args)
        return "All done."

    assistant.brain.ask = ask
    done = []
    tasks.Runner(assistant.go_on, done.append).submit(REQUEST)
    while not done:
        time.sleep(0.01)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
