"""Speech to text on this PC, with a pretend model."""

import sys
from types import SimpleNamespace as NS

import numpy as np
import pytest
from test_overlay import ov, texts, wait_until  # noqa: F401  (fixtures)

from toby import config, ears, moonshine

SECOND = ears.to_wav(b"\x00\x10" * ears.RATE)


@pytest.fixture
def model(monkeypatch):
    """Says the words in box.says, one piece at a time, and checks its memory is passed on correctly."""
    box = NS(says=["Open", "Spotify."], calls=0)

    class Encoder:
        def run(self, _, feed):
            assert feed["input_values"].shape == (1, ears.RATE)
            return [np.ones((1, 40, 8), "f4")]

    class Decoder:
        def get_inputs(self):
            shape = ["batch", 8, "length", 36]
            return [NS(name="input_ids", shape=[]), *(NS(name=f"past_key_values.0.{p}.key", shape=shape)
                                                      for p in ("decoder", "encoder"))]

        def get_outputs(self):
            return [NS(name="logits"), NS(name="present.0.decoder.key"), NS(name="present.0.encoder.key")]

        def run(self, _, feed):
            assert feed["input_ids"].dtype == "i8"  # the real model refuses anything else
            step = feed["past_key_values.0.decoder.key"].shape[2]
            assert step == box.calls and bool(feed["use_cache_branch"][0]) == (step > 0)
            assert feed["past_key_values.0.encoder.key"].shape[2] == (40 if step else 0)  # from the first step only
            box.calls += 1
            scores = np.zeros((1, 1, 100), "f4")
            scores[0, 0, 10 + step if step < len(box.says) else moonshine.END] = 1
            return [scores, np.zeros((1, 8, step + 1, 36), "f4"), np.zeros((1, 8, 0 if step else 40, 36), "f4")]

    monkeypatch.setattr(moonshine, "_model", lambda: (
        Encoder(), Decoder(), {10 + i: "▁" + word for i, word in enumerate(box.says)}))
    monkeypatch.setattr(moonshine, "ready", lambda: True)
    return box


@pytest.fixture
def no_groq(monkeypatch):
    monkeypatch.setitem(sys.modules, "groq", None)  # importing it would fail


def test_speech_becomes_text_without_groq(cfg, model, no_groq):
    cfg.update(stt_offline=True, groq_api_key="")
    assert ears.transcribe(cfg, SECOND) == "Open Spotify."
    assert not config.usage_today().get("audio_seconds")  # no daily limit


def test_word_pieces_become_words():
    assert moonshine._join(["▁Caf", "<0xC3>", "<0xA9>", "▁is", "▁open", "."]) == "Café is open."


def test_it_cannot_repeat_itself_forever(cfg, model):
    model.says = ["again"] * 1000
    assert len(moonshine.transcribe(SECOND).split()) == 10


def test_never_groq_when_you_chose_offline(cfg, model, no_groq, monkeypatch):
    cfg["stt_offline"] = True
    monkeypatch.setattr(moonshine, "transcribe", lambda wav: 1 / 0)
    with pytest.raises(ears.EarsError, match="switch to Groq"):
        ears.transcribe(cfg, SECOND)
    monkeypatch.setattr(moonshine, "ready", lambda: False)  # and conftest has no internet
    monkeypatch.setattr(moonshine, "fetch", lambda: False)
    with pytest.raises(ears.EarsError, match="download"):
        ears.transcribe(cfg, SECOND)


def test_the_setting(ov, monkeypatch):  # noqa: F811
    fetched = []
    monkeypatch.setattr(moonshine, "fetch", lambda: fetched.append(1))
    ov._show_settings()
    assert "with Groq" in texts(ov) and ov.cfg["stt_offline"] is False
    ov._toggle_offline_ears()
    assert "nothing is sent" in texts(ov) and wait_until(ov, lambda: fetched)
