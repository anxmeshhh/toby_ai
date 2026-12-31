"""New versions of Toby. GitHub is a pretend one."""

import hashlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

from toby import ahead, buddy, cli, config, install, private, tasks, updates

DATA = b"MZ a pretend installer"


@pytest.fixture
def github(monkeypatch):
    """.release: what GitHub says is the newest (None: nothing yet); .file: what you get; .asked: every address."""
    g = SimpleNamespace(asked=[], file=DATA, started=[], release={"tag_name": "v9.1.0", "assets": [
        {"name": "Toby-Setup-9.1.0.exe", "size": len(DATA), "digest": f"sha256:{hashlib.sha256(DATA).hexdigest()}",
         "browser_download_url": updates.FILES + "v9.1.0/Toby-Setup-9.1.0.exe"}]})

    def open_(what, timeout):
        url = what if isinstance(what, str) else what.full_url
        g.asked.append(url)
        if url != updates.NEWEST:
            return io.BytesIO(g.file)
        if g.release is None:
            raise HTTPError(url, 404, "no", {}, None)
        return io.BytesIO(json.dumps(g.release).encode())
    monkeypatch.setattr(updates, "urlopen", open_)
    monkeypatch.setattr(cli, "detached", lambda cmd: g.started.append(Path(cmd[0])))
    monkeypatch.setattr(install, "folder", lambda: Path("x"))
    monkeypatch.setattr(updates.shutil, "disk_usage", lambda p: SimpleNamespace(free=10**10))
    return g


def test_off_until_you_switch_it_on(github, cfg, assistant):
    assert not config.DEFAULTS["updates"]
    ahead.tick(cfg, {})
    assert "switch them on in /settings" in assistant.handle("update toby")[0] and not github.asked


def test_he_says_it_once(github, cfg, monkeypatch):
    said = []
    monkeypatch.setattr(buddy, "notify", lambda text, *a, **k: said.append(text))
    monkeypatch.setattr(updates, "_looked", "")
    cfg["updates"] = 1
    right, github.release = github.release, {}
    with pytest.raises(ValueError):  # it didn't work, so the next hour he looks again
        updates.look(cfg)
    github.release = right
    updates.look(cfg)
    updates.look(cfg)
    assert len(github.asked) == 2
    monkeypatch.setattr(updates, "_looked", "")
    updates.look(cfg)
    assert said == ["There's a new Toby, 9.1.0. Say \"update Toby\" when it suits you."] and set(github.asked) == {updates.NEWEST}


@pytest.mark.parametrize("tag, new", [("v9.1.0", True), ("0.4.0", False), ("v0.3.9", False), ("0.10.0", True)])
def test_what_is_newer(github, monkeypatch, tag, new):
    monkeypatch.setattr(updates, "__version__", "0.4.0")
    github.release["tag_name"] = tag
    github.release["assets"][0]["name"] = f"Toby-Setup-{tag.lstrip('v')}.exe"
    assert bool(updates.newest()) == new
    github.release = None
    assert updates.newest() is None


@pytest.mark.parametrize("wrong", [{"digest": None}, {"digest": "sha256:12"}, {"browser_download_url": "https://example.com/Toby-Setup-9.1.0.exe"}, {"size": 0},
                                   {"size": 10**10}, {"size": "1"}, {"name": "other.exe"}])
def test_a_release_i_do_not_trust(github, wrong):
    github.release["assets"][0].update(wrong)
    with pytest.raises(ValueError):
        updates.newest()


def test_your_yes_gets_and_starts_it(github, cfg):
    cfg["updates"], asked = 1, []
    assert updates.run(cfg, lambda question: asked.append(question)) == "Okay, I won't." and github.asked == [updates.NEWEST]
    assert "is being installed" in updates.run(cfg, lambda question: True)
    assert "Toby 9.1.0" in asked[0] and github.started == [updates.FOLDER / "Toby-Setup-9.1.0.exe"] and github.started[0].read_bytes() == DATA


@pytest.mark.parametrize("came", [DATA + b"!", DATA[:-1], b"X" + DATA[1:]])
def test_another_file_than_github_named_is_never_started(github, cfg, came):
    cfg["updates"], github.file = 1, came
    assert "nothing changed" in updates.run(cfg, lambda question: True)
    assert not github.started and not list(updates.FOLDER.iterdir())


def test_not_from_the_phone_not_in_private_mode_and_not_the_source_folder(github, cfg, monkeypatch):
    cfg["updates"] = 1
    monkeypatch.setattr(tasks._local, "task", tasks.Task(1, "x", afar=True), raising=False)
    assert "at the PC" in updates.run(cfg, None)
    monkeypatch.setattr(tasks._local, "task", None)
    monkeypatch.setattr(install, "folder", lambda: None)
    assert "git pull" in updates.run(cfg, None)
    github.asked.clear()
    private.go()
    assert updates.run(cfg, None) == private.NO and not github.asked


@pytest.mark.parametrize("words, his", [("update toby", True), ("update yourself", True), ("is there a new version of toby", True), ("check for updates", True),
                                        ("update my resume", False), ("install the update", False), ("update", False)])
def test_which_words(words, his):
    assert bool(updates.ASK.fullmatch(words)) == his
