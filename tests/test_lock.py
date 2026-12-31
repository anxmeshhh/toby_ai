"""The lock between phone and PC. phone_example.json is the same file the page is tested with, so both sides fit."""

import json
from pathlib import Path

import pytest

from toby import lock

EXAMPLE = json.loads(Path(__file__).with_name("phone_example.json").read_text("utf-8"))
KEY, PHONE_N, PC_N = (lock.from_text(EXAMPLE[k]) for k in ("key", "phone_n", "pc_n"))
FRAMES = [("phone_to_pc", False), ("pc_to_phone", True)]


def pair(key=KEY):
    return lock.Lock(key, PHONE_N, PC_N, at_pc=False), lock.Lock(KEY, PHONE_N, PC_N)


@pytest.mark.parametrize("way, at_pc", FRAMES)
def test_both_sides_make_and_open_the_frames_of_the_example(way, at_pc):
    sender, reader = (lock.Lock(KEY, PHONE_N, PC_N, at_pc=x) for x in (at_pc, not at_pc))
    for frame in EXAMPLE[way]:
        assert sender.seal(frame["text"].encode()).hex() == frame["frame"]
        assert reader.open(bytes.fromhex(frame["frame"])).decode() == frame["text"] and json.loads(frame["text"])["t"]


def test_the_keys_of_the_example():
    assert lock.derive(KEY, PHONE_N, PC_N, lock.FROM_PHONE).hex() == EXAMPLE["phone_to_pc_key"]
    assert lock.derive(KEY, PHONE_N, PC_N, lock.FROM_PC).hex() == EXAMPLE["pc_to_phone_key"]


def test_the_check_number_of_the_example_has_always_four_digits():
    assert lock.check(KEY, PHONE_N, PC_N) == EXAMPLE["check"]
    many = [lock.check(KEY, PHONE_N, n.to_bytes(32, "big")) for n in range(200)]
    assert all(len(c) == 4 and c.isdecimal() for c in many) and any(c[0] == "0" for c in many) and len(set(many)) > 150


def test_a_frame_opens_once_in_its_place_and_on_the_other_side_only():
    phone, pc = pair()
    first, second = phone.seal(b"1"), phone.seal(b"2")
    for wrong in (second, first[:-1] + bytes([first[-1] ^ 1]), b"", "text", None):
        with pytest.raises(lock.Broken):
            pc.open(wrong)
    with pytest.raises(lock.Broken):
        phone.open(first)  # sent back to where it came from
    assert pc.open(first) == b"1"
    with pytest.raises(lock.Broken):
        pc.open(first)  # played again
    assert pc.open(second) == b"2"


def test_another_key_or_other_random_bytes_open_nothing():
    phone, _ = pair(key=bytes(32))
    with pytest.raises(lock.Broken):
        pair()[1].open(phone.seal(b"x"))
    with pytest.raises(lock.Broken):
        lock.Lock(KEY, PHONE_N, bytes(32)).open(pair()[0].seal(b"x"))


@pytest.mark.parametrize("text", ["", "abc", "a" * 42, "!" * 43, "é" * 43, "_" * 43, 5, None, EXAMPLE["key"] + "="])
def test_only_exactly_32_bytes_count(text):
    with pytest.raises(lock.Broken):
        lock.from_text(text)
