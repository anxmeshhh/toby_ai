"""Toby's own cursor: where it is, and what it looks like. No window is ever shown."""

from test_hands import CHAT, NOTES, desk  # noqa: F401  (the pretend desktop)

from toby import driving, tools, uia, winapi

BOX = (10, 20, 110, 40)


def test_first_the_window_then_the_box(desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(winapi, "place", lambda hwnd: {NOTES: (0, 0, 800, 600), CHAT: (800, 0, 1000, 600)}[hwnd])
    monkeypatch.setattr(uia, "cursor", lambda: uia.Field("Text editor", None, False, False, rect=BOX))
    spots, win = [], tools.find_window("notepad")
    desk.on_type = lambda: spots.append(driving.now().at)
    with driving.hands("typing") as drive:
        tools.bring_to_front(win)
        assert drive.at == (400, 300)
        tools.type_text(win, "hi")
        assert spots == [(60, 30)]  # also with "show me first" off
        tools.bring_to_front(win)
        assert drive.at == (60, 30)  # the same window: it stays where it was
        tools.bring_to_front(tools.find_window("whatsapp"))
        assert drive.at == (900, 300)
        driving.point((5, 5, 5, 5), "nothing to point at")
        assert drive.at == (900, 300)
