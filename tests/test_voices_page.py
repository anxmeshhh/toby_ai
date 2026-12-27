"""The CONFIG page: every voice by group; a click picks it and plays it."""
import pytest
from test_overlay import crowded, drawn, hud_ov, ov  # noqa: F401

from toby import hud, kokoro, overlay, phonon

WINDOWS = ["Microsoft David Desktop", "Microsoft Zira Desktop"]


class Ready:
    """A voice that's there. Nothing is played."""
    label, now, broken, why = "Kokoro", "Kokoro", "", ""

    def talking(self):
        return False

    def close(self):
        pass


@pytest.fixture
def page(hud_ov, monkeypatch):  # noqa: F811
    for module in (kokoro, phonon):
        monkeypatch.setattr(module, "available" if module is kokoro else "ready", lambda: True)
    monkeypatch.setattr(overlay.Overlay, "_start_voice", lambda self: None)
    monkeypatch.setattr(hud_ov, "_get_voice", lambda: None)
    hud_ov._voices, hud_ov.voice, hud_ov.hud.page = WINDOWS, Ready(), "config"
    hud_ov.cfg.update(voice=True, voice_engine="natural", natural_voice="af_heart", voice_name="")
    yield hud_ov
    hud_ov.voice = None


def click(o, tag):
    o.hud.c.tk.call(*o.hud.c.tag_bind(tag, "<Button-1>").split("[")[1].split()[:1], *"0" * 19)


def test_every_voice_is_listed_in_its_group(page):
    shown, boxes = drawn(page.hud), page.hud.pbox
    for engine, names in (("natural", kokoro.VOICES.values()), ("phonon", phonon.VOICES.values()), ("windows", ("David", "Zira"))):
        for name in names:
            assert boxes[engine][0] < shown[name][0] and shown[name][2] < boxes[engine][2], name
    assert {"YOUR VOICE", "IN USE", "ON", "+1"} <= {t.replace("\u2009", "") for t in shown}
    assert not [t for t in shown if "orpheus" in t.lower()]


def test_a_click_picks_the_voice_and_plays_it(page, monkeypatch):
    heard = []
    monkeypatch.setattr(page, "_hear_it", lambda: heard.append((page.cfg["voice_engine"], kokoro.label(page.cfg))))
    drawn(page.hud)
    click(page, "voice_natural_3")
    click(page, "voice_phonon_1")
    click(page, "voice_windows_1")
    assert heard == [("natural", "Michael"), ("phonon", "Easton"), ("windows", "Zira")]
    assert not page.settings_open  # the bar's settings stay closed


def test_your_own_mix_stays_when_you_only_listen(page, monkeypatch):
    monkeypatch.setattr(page, "_hear_it", lambda: None)
    page.cfg["natural_voice"] = "af_heart+bf_emma@30"
    assert "Heart + 30% Emma (British)" in drawn(page.hud)
    page.pick_voice("natural", "af_heart")
    assert page.cfg["natural_voice"] == "af_heart+bf_emma@30"
    page.pick_voice("natural", "af_bella")
    assert page.cfg["natural_voice"] == "af_bella"


@pytest.mark.parametrize("size", [(1280, 720), (1920, 1080)])
def test_phonon_is_fetched_first(page, monkeypatch, size):
    monkeypatch.setattr(phonon, "ready", lambda: False)
    monkeypatch.setattr(page, "_hear_it", lambda: pytest.fail("it isn't here yet"))
    shown = drawn(page.hud, *size)
    assert "NOT HERE YET" in shown and f"{phonon.SIZE}, once. Free." in shown
    click(page, "get_phonon")
    assert page.cfg["voice_engine"] == "phonon" and page.voice_installing and page.sample_due
    shown = drawn(page.hud, *size)
    assert "GETTING IT…" in shown and "GET IT" not in shown
    assert not [t for box in page.hud.pbox.values() for t in crowded(page.hud, box)]


def test_voice_off_speed_and_the_key(page):
    drawn(page.hud)
    click(page, "voice_faster")
    assert page.cfg["voice_rate"] == 2
    click(page, "voice_on")
    assert not page.cfg["voice"] and "OFF" in drawn(page.hud) and "YOUR VOICE" not in drawn(page.hud)
    click(page, "starts_talking")
    assert page.cfg["starts_talking"] == "off" and "Toby never starts a chat" in " ".join(drawn(page.hud))
    page.pick_voice("natural", "bf_emma")
    assert page.cfg["voice"]  # picking one switches it on
    assert hud.PAGE_KEYS[9] == "config" and page.hud.win.bind("<Control-Key-0>")
