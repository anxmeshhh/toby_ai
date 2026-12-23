"""Finding someone's chat in a messenger, on a pretend screen. No real window is read or touched."""

from types import SimpleNamespace as NS

import pytest
from test_uia import NAMES, Element, show  # noqa: F401  (show: a fixture)

from toby import apps, uia

SEARCH = apps.APPS["WhatsApp"].search


@pytest.fixture(autouse=True)
def more_names(monkeypatch):
    monkeypatch.setattr(NAMES, "UIA_ListItemControlTypeId", "item", raising=False)
    monkeypatch.setattr(NAMES, "UIA_DataItemControlTypeId", "cell", raising=False)


def part(kind, name, left, top, right, bottom):
    e = Element(name=name)
    e.props["type"] = kind
    e.CurrentBoundingRectangle = NS(left=left, top=top, right=right, bottom=bottom)
    return e


BOX = part("edit", "Search or start a new chat", 80, 50, 380, 80)


def chat_row(name, top, said="see you"):
    """As WhatsApp Web shows one: a row, a cell inside it, and the name, time and last message as text."""
    return [part("cell", "", 60, top, 400, top + 70), part("cell", "", 62, top + 2, 398, top + 68),
            part("label", said, 130, top + 40, 300, top + 60), part("label", "10:32", 340, top + 10, 390, top + 25),
            part("label", name, 130, top + 10, 300, top + 30)]


def names_on():
    return [r.name for r in apps.rows(1, uia.Box("Search", "", BOX))]


@pytest.mark.parametrize("name, found", [
    ("Search or start a new chat", True), ("Search or start new chat", True), ("Search", True),
    ("Search input textbox", True), ("Search name or number", True), ("Ask Meta AI or Search", True),
    ("Type a message to Mom", False), ("Search Wikipedia", False)])
def test_finds_the_search_box(show, name, found):  # noqa: F811
    show(part("edit", "Type a message", 500, 900, 900, 940), part("edit", name, 80, 50, 380, 80))
    box = apps.search_box(1, SEARCH)
    assert (box and box.name) == (name if found else None)


def test_each_chat_is_listed_once_by_its_name(show):  # noqa: F811
    show(BOX, *chat_row("Mom", 100), *chat_row("Mom Work", 170, said="Mom: ok"))
    assert names_on() == ["Mom", "Mom Work"]


def test_the_open_chat_and_the_side_menu_are_not_in_the_list(show):  # noqa: F811
    show(BOX, part("item", "Settings", 0, 100, 50, 150), part("cell", "Mom is here", 420, 90, 900, 240),
         *chat_row("Mom", 100), *chat_row("Boss", 170))
    assert names_on() == ["Mom", "Boss"]


def test_found_messages_are_not_chats(show):  # noqa: F811
    show(BOX, part("label", "Chats", 80, 85, 200, 98), *chat_row("Mom", 100),
         part("label", "Messages", 80, 180, 200, 195), *chat_row("Mom", 200, said="hi mom"))
    assert names_on() == ["Mom"]


def test_rows_without_inner_text_use_their_own_name(show):  # noqa: F811
    show(BOX, part("item", "Mom", 60, 100, 400, 170))
    assert names_on() == ["Mom"]


def test_a_window_that_cannot_be_read_lists_nothing(monkeypatch):
    def broken():
        raise RuntimeError("COM said no")

    monkeypatch.setattr(uia, "_automation", broken)
    assert apps.search_box(1, SEARCH) is None and names_on() == []
