"""Toby's brain: the Groq AI plus the tool-calling loop.

How one request flows:
  1. Your message is added to the conversation history.
  2. Toby sends system prompt + history + tool schemas to Groq.
  3. The AI either answers with text (done), or with tool calls.
  4. For each tool call Toby runs the tool (asking you first if it's risky) and adds
     the result to the history, then goes back to step 2 so the AI can continue.
  5. The final text is typed out and spoken.

The history is trimmed to the last few exchanges so each request stays small.
"""

from __future__ import annotations

import datetime as dt
import json

import groq

import time

from . import config, tools

SYSTEM = """You are Toby, a personal assistant running in a terminal on the user's Windows laptop, in the spirit of JARVIS: calm, capable, lightly witty, never wordy.
- Replies are shown in the terminal AND read aloud: 1-3 short sentences, plain text, no markdown, no lists, no emoji.
- Use tools to act on the computer. Never claim you did something unless a tool result says so; if a tool fails, say so briefly.
- For anything you can do with a specific tool, use it; use run_command only when nothing else fits.
- If a request is unclear, ask one short question.
Now: {now}. User: {user}."""

MAX_STEPS = 6  # tool rounds per request
KEEP_TURNS = 6  # user messages kept in history
MAX_TOOL_OUTPUT = 1500


class BrainError(Exception):
    """A problem Toby should just say out loud (no key, offline, rate limit...)."""


class Brain:
    """`events` is whatever shows Toby on screen. The brain only calls
    events.thinking(True/False) and events.waiting(seconds, why), never draws itself."""

    def __init__(self, cfg: dict, run_tool, events):
        self.cfg = cfg
        self.model = cfg["model"]
        self.run_tool = run_tool  # assistant's function: (name, args) -> result text
        self.events = events
        key = config.api_key(cfg)
        self.client = groq.Groq(api_key=key, timeout=40, max_retries=1) if key else None
        self.history: list[dict] = []

    def reset(self) -> None:
        self.history.clear()

    def ask(self, text: str) -> str:
        if not self.client:
            raise BrainError("I don't have a brain connected yet. Run toby setup and add a Groq API key.")
        mark = len(self.history)
        self.history.append({"role": "user", "content": text})
        try:
            for _ in range(MAX_STEPS):
                msg = self._complete()
                if not msg.tool_calls:
                    reply = (msg.content or "").strip() or "Done."
                    self.history.append({"role": "assistant", "content": reply})
                    return reply
                self.history.append({
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [{"id": c.id, "type": "function",
                                    "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                   for c in msg.tool_calls],
                })
                for call in msg.tool_calls:
                    try:
                        args = json.loads(call.function.arguments or "{}")
                    except ValueError:
                        args = {}
                    result = self.run_tool(call.function.name, args if isinstance(args, dict) else {})
                    self.history.append({"role": "tool", "tool_call_id": call.id,
                                         "content": str(result)[:MAX_TOOL_OUTPUT]})
            raise BrainError("That took more steps than I expected, so I stopped there.")
        except BaseException:
            # Never leave half a tool exchange in the history: Groq rejects it next time.
            del self.history[mark:]
            raise

    # -- one request to Groq ---------------------------------------------------------

    def _window(self) -> list[dict]:
        users = [i for i, m in enumerate(self.history) if m["role"] == "user"]
        start = users[-KEEP_TURNS] if len(users) > KEEP_TURNS else 0
        return self.history[start:]

    def _complete(self):
        used = config.usage_today()["tokens"]
        if used >= self.cfg["daily_token_budget"]:
            raise BrainError("I've used today's AI token budget. Simple commands still work; the rest resets tomorrow.")

        now = dt.datetime.now().strftime("%A %d %B %Y, %I:%M %p")
        kwargs = dict(
            model=self.model,
            messages=[{"role": "system", "content": SYSTEM.format(now=now, user=config.user_name(self.cfg) or "unknown")},
                      *self._window()],
            tools=tools.schemas(),
            tool_choice="auto",
            temperature=0.3,
            max_tokens=1024,
        )
        if "gpt-oss" in self.model:
            kwargs["extra_body"] = {"reasoning_effort": "low"}  # faster, fewer tokens

        for attempt in range(2):
            try:
                self.events.thinking(True)
                try:
                    resp = self.client.chat.completions.create(**kwargs)
                finally:
                    self.events.thinking(False)
                break
            except groq.RateLimitError as exc:
                wait = _retry_after(exc)
                if attempt == 0 and wait <= 30:
                    self.events.waiting(wait, "Groq rate limit, retrying")
                    time.sleep(wait)
                    continue
                raise BrainError("Groq's rate limit is maxed out right now. Give it a minute.") from None
            except groq.AuthenticationError:
                raise BrainError("My Groq API key was rejected. Run toby setup to fix it.") from None
            except groq.APITimeoutError:  # (a kind of connection error, so it comes first)
                raise BrainError("Groq took too long to answer. Try again in a moment.") from None
            except groq.APIConnectionError:
                raise BrainError("I can't reach Groq. Check the internet connection.") from None
            except groq.BadRequestError as exc:
                if attempt == 0 and "tool_use_failed" in str(exc):
                    continue  # the model wrote a malformed tool call; one retry usually fixes it
                if "context_length" in str(exc) or "too large" in str(exc).lower():
                    self.history.clear()  # start fresh so the next request fits
                    raise BrainError("That was too much for me to read at once. I cleared our "
                                     "conversation; try again.") from None
                raise BrainError("Groq didn't accept that request. Try rephrasing.") from None
            except groq.NotFoundError:
                raise BrainError(f"The model {self.model} isn't available. Pick another one in /settings.") from None
            except groq.PermissionDeniedError:
                raise BrainError(f"Your Groq key can't use {self.model}. Pick another model in /settings.") from None
            except groq.InternalServerError:
                raise BrainError("Groq is having trouble right now. Try again in a minute.") from None
            except groq.APIStatusError as exc:
                raise BrainError(f"Groq returned an error ({exc.status_code}). Try again shortly.") from None
        else:
            raise BrainError("I couldn't get a usable answer from Groq. Try rephrasing.")

        if resp.usage:
            config.add_usage(resp.usage.total_tokens)
        return resp.choices[0].message


def _retry_after(exc: groq.APIStatusError) -> float:
    try:
        return float(exc.response.headers.get("retry-after", 10))
    except (TypeError, ValueError):
        return 10.0


def check_connection(cfg: dict) -> tuple[str, str]:
    """Boot check: is there a key, and does Groq accept it? Costs no tokens."""
    key = config.api_key(cfg)
    if not key:
        return "warn", "no API key · run `toby setup`"
    try:
        groq.Groq(api_key=key, timeout=6, max_retries=0).models.list()
        return "ok", f"groq · {cfg['model']}"
    except groq.AuthenticationError:
        return "fail", "API key rejected · run `toby setup`"
    except groq.APIConnectionError:
        return "warn", "offline · local commands only"
    except groq.APIStatusError as exc:
        return "warn", f"groq error {exc.status_code}"
