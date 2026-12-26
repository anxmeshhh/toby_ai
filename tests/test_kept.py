"""The short lines kept as sound. Nothing is played."""

import pytest

from toby import config, kept

np = pytest.importorskip("numpy")
SOUND = np.array([0, 0.5, -0.5, 2.0], "f4")


def files():
    return sorted((config.HOME / "voice" / "kept").glob("*"))


def test_a_line_is_there_the_next_time():
    assert kept.get("heart", "Done.") is None
    kept.keep("heart", "Done.", SOUND, 24000)
    samples, rate = kept.get("heart", "Done.\n")
    assert rate == 24000 and samples.dtype == "f4" and samples == pytest.approx([0, 0.5, -0.5, 1], abs=1e-3)
    assert kept.get("emma", "Done.") is None and kept.get("heart", "[cheerful] Done.") is None  # they sound different
    kept.keep("heart", "[cheerful] Done!", SOUND, 24000)
    assert kept.get("heart", "[cheerful] Done!") and len(files()) == 2


@pytest.mark.parametrize("text", ["Sent to Mom in WhatsApp.", "Good evening, Sam.", "Done, Sam.", "[sad] I told Sam.", "", "Done. Sam"])
def test_nothing_private_is_ever_kept(text):
    kept.keep("heart", text, SOUND, 24000)
    assert not files() and kept.get("heart", text) is None


def test_every_line_on_the_list_can_be_kept():
    for line in kept.LINES:
        kept.keep("heart", line.capitalize(), SOUND, 24000)
    assert len(files()) == len(kept.LINES)


def test_a_damaged_file_or_a_full_disk_is_no_problem(monkeypatch):
    kept.keep("heart", "Done.", SOUND, 24000)
    files()[0].write_bytes(b"RIFF")
    assert kept.get("heart", "Done.") is None

    def full(*a):
        raise OSError("no space left")

    monkeypatch.setattr(kept.wave, "open", full)
    kept.keep("heart", "Okay.", SOUND, 24000)
