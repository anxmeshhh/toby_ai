"""Windows settings, with a dictionary for the registry and a fake mouse: the real ones are never touched."""

import pytest

from toby import buddy, pc_settings, tools, winapi


@pytest.fixture
def win(monkeypatch):
    class Win:
        reg, speed, told = {}, 10, 0

    w = Win()
    w.reg = {}

    def write(key, name, value):
        if value is None:
            del w.reg[name]
        else:
            w.reg[name] = value

    monkeypatch.setattr(pc_settings, "_read", lambda key, name: w.reg.get(name))
    monkeypatch.setattr(pc_settings, "_write", write)
    monkeypatch.setattr(pc_settings, "winreg", None)
    monkeypatch.setattr(winapi, "settings_changed", lambda: setattr(w, "told", w.told + 1))
    monkeypatch.setattr(winapi, "mouse_speed", lambda: w.speed)
    monkeypatch.setattr(winapi, "set_mouse_speed", lambda n: setattr(w, "speed", n))
    return w


def test_dark_mode_and_undo(win, assistant):
    win.reg["AppsUseLightTheme"] = 1  # the other one was never set
    assert "turned on dark mode" in assistant.run_tool("pc_setting", {"setting": "dark_mode", "change": "on"})
    assert win.reg == {"AppsUseLightTheme": 0, "SystemUsesLightTheme": 0} and win.told == 1
    assert "already on" in pc_settings.pc_setting("dark_mode", "on") and win.told == 1
    assert buddy.undo()[1] and win.reg == {"AppsUseLightTheme": 1} and win.told == 2


def test_undo_leaves_what_you_changed_since(win, assistant):
    assistant.run_tool("pc_setting", {"setting": "hidden_files", "change": "on"})
    win.reg["Hidden"] = 2
    said, ok = buddy.undo()
    assert not ok and "changed again" in said and win.reg == {"Hidden": 2}


def test_a_change_that_fails_halfway_is_put_back(win, assistant, monkeypatch):
    win.reg = {"AppsUseLightTheme": 1, "SystemUsesLightTheme": 1}
    write = pc_settings._write

    def half(key, name, value):
        if name == "SystemUsesLightTheme" and value == 0:
            raise PermissionError
        write(key, name, value)

    monkeypatch.setattr(pc_settings, "_write", half)
    assert assistant.run_tool("pc_setting", {"setting": "dark_mode", "change": "on"}).startswith("error")
    assert win.reg == {"AppsUseLightTheme": 1, "SystemUsesLightTheme": 1}


@pytest.mark.parametrize("setting", pc_settings.SWITCHES)
def test_every_switch_goes_both_ways(win, setting):
    for change in ("on", "off", "on"):
        pc_settings.pc_setting(setting, change)
        assert f"already {change}" in pc_settings.pc_setting(setting, change)
    with pytest.raises(tools.ToolError):
        pc_settings.pc_setting(setting, "more")


def test_mouse_speed_stays_in_range(win, assistant):
    assistant.run_tool("pc_setting", {"setting": "mouse_speed", "change": "more"})
    assert win.speed == 13 and buddy.undo()[1] and win.speed == 10
    win.speed = 19
    assert "20 of 20" in pc_settings.pc_setting("mouse_speed", "more")
    assert "already as fast" in pc_settings.pc_setting("mouse_speed", "more")


def test_what_it_cant_change_opens_the_right_page(win, assistant, pc):
    result = assistant.run_tool("pc_setting", {"setting": "night_light", "change": "on"})
    assert "can't change night light" in result and pc.launched == [("uri", "ms-settings:nightlight")]
    assert win.reg == {}


def test_it_asks_like_other_changes(win, cfg):
    args = {"setting": "dark_mode", "change": "on"}
    assert tools.TOOLS["pc_setting"]["describe"](args) == "turning on dark mode"
    tools.set_permission("pc_setting", "ask", cfg)
    assert tools.needs_ok("pc_setting", args, cfg)
