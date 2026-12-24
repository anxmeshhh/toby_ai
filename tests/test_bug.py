"""The beetle: every mood draws a full, valid frame at any moment in time."""

import pytest

from toby import bug


@pytest.mark.parametrize("state", bug.STATES)
def test_frames_are_well_formed(state):
    for i in range(60):
        rows = bug.frame(state, i * 0.05)
        assert len(rows) == bug.HEIGHT
        assert all(len(r) == bug.WIDTH for r in rows)
        assert set("".join(rows)) <= set(bug.PALETTE) | {"."}


def test_body_rows_are_16_wide():
    assert all(len(r) == 16 for r in bug.BODY)
    assert all(len(r) == 16 for pair in (*bug.EYES.values(), *bug.ANTENNAE.values()) for r in pair)
    assert all(len(r) == 16 for r in bug.LEGS_B.values())


def test_moods_look_different():
    pictures = {s: bug.frame(s, 1.0) for s in bug.STATES}
    assert len({tuple(p) for p in pictures.values()}) >= 6


def test_idle_blinks():
    assert bug.frame("idle", 0.05) != bug.frame("idle", 1.0)


def test_sleeping_shows_zs():
    assert "Z" in "".join(bug.frame("sleeping", 1.5))


def test_terminal_rendering_halves_the_height():
    text = bug.to_rich(bug.frame("idle", 1.0))
    lines = text.plain.split("\n")
    assert len(lines) == bug.HEIGHT // 2
    assert all(len(line) == bug.WIDTH for line in lines)


def test_the_buddy_moves_show_what_they_mean():
    def drawn(state, letter):
        return all(letter in "".join(bug.frame(state, t / 10)) for t in range(60))

    assert drawn("asking", "Y") and drawn("done", "G") and drawn("dozing", "M")
    assert drawn("worried", "Y") and drawn("worried", "B")
    assert any("HPWHHPWH" in row for row in bug.frame("watching", 1.0))  # both pupils to the left
    assert not set("YGMB") & set("".join("".join(bug.frame(s, 1.0)) for s in bug.STATES[:8]))  # the old moves are as they were
