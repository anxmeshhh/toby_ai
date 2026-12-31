"""ngrok, without ngrok: no download, no program, no network."""

import io
import os
import threading
import time
import zipfile
from types import SimpleNamespace

import pytest

from toby import config, ngrok, tools

KEY = "2abcDEFghiJKLmnoPQRstuVWXyz_1234567890"
UP = b'{"lvl":"info","msg":"started tunnel","url":"https://made-up.ngrok-free.app"}\n'


@pytest.fixture
def program(monkeypatch):
    """The fake ngrok: .says = its lines; it runs until .over. .started: [(command, env)]"""
    box = SimpleNamespace(says=[UP], over=threading.Event(), started=[], signature='Valid\r\nCN="ngrok, Inc.", O="ngrok, Inc.", C=US')

    def popen(command, env=None, **how):
        box.started.append((command, env))

        def lines():
            yield from box.says
            box.over.wait(5)
        return SimpleNamespace(pid=0, stdout=lines(), wait=lambda: 0)

    monkeypatch.setattr(tools.subprocess, "Popen", popen)
    monkeypatch.setattr(tools.subprocess, "run", lambda command, **how: SimpleNamespace(stdout=box.signature.encode()))
    monkeypatch.setattr(ngrok, "kill_ours", box.over.set)
    monkeypatch.setattr(ngrok, "AGAIN", (0.01,))
    config.write_file(ngrok.EXE, b"MZ")
    ngrok.save_key(KEY)
    yield box
    box.over.set()


def wait(done):
    end = time.monotonic() + 5
    while not done() and time.monotonic() < end:
        time.sleep(0.01)
    return done()


def run(box):
    box.over.clear()
    monkey = ngrok.kill_ours
    ngrok.kill_ours = lambda: None  # starting clears up first; here only close() ends it
    road = ngrok.Road()
    road.start(4567)
    assert wait(lambda: road.address or road.problem)
    ngrok.kill_ours = monkey
    return road


def test_it_gives_the_address_and_ends_with_the_door(program):
    road = run(program)
    assert road.address == "wss://made-up.ngrok-free.app" and not road.problem
    road.close()
    assert road.address == "" and program.over.is_set()
    time.sleep(0.05)
    assert len(program.started) == 1  # not started again


def test_its_own_settings_and_the_key_nowhere_to_be_seen(program, monkeypatch, caplog):
    monkeypatch.setenv("NGROK_CONFIG", "C:/somebody/else.yml")
    program.says = [f'{{"lvl":"info","msg":"authtoken {KEY}"}}\n'.encode(), b"not json\n", UP]
    caplog.set_level(0)
    road = run(program)
    [(command, env)] = program.started
    assert command == [str(ngrok.EXE), "http", "127.0.0.1:4567", "--config", str(ngrok.SETTINGS)]
    assert {k: v for k, v in env.items() if k.startswith("NGROK")} == {"NGROK_AUTHTOKEN": KEY}
    assert "web_addr: false" in ngrok.SETTINGS.read_text("utf-8")
    assert KEY not in caplog.text and all(KEY.encode() not in f.read_bytes() for f in config.HOME.rglob("*") if f.is_file())
    assert "NGROK_AUTHTOKEN" not in os.environ
    road.close()


def test_a_wrong_key_is_said_and_not_tried_again(program):
    program.says = [b'{"lvl":"eror","err":"authentication failed\\r\\nERR_NGROK_107\\r\\n"}\n']
    program.over.set()
    road = ngrok.Road()
    road.start(1)
    assert wait(lambda: road.problem) and "doesn't accept the key" in road.problem
    time.sleep(0.05)
    assert len(program.started) == 1


def test_when_it_ends_by_itself_it_is_started_again(program):
    program.over.set()
    road = ngrok.Road()
    road.start(1)
    assert wait(lambda: len(program.started) >= 3) and road.problem
    road.close()


def test_a_changed_program_is_not_started(program):
    program.signature = "HashMismatch\r\nO=\"ngrok, Inc.\""
    road = ngrok.Road()
    road.start(1)
    assert wait(lambda: road.problem) and "Get it again" in road.problem and not program.started


def test_without_the_program_or_the_key_nothing_starts(program):
    ngrok.EXE.unlink()
    road = ngrok.Road()
    road.start(1)
    time.sleep(0.05)
    assert not program.started and not road.address


@pytest.mark.parametrize("said, yes", [
    ('Valid\r\nCN="ngrok, Inc.", O="ngrok, Inc.", L=San Francisco, C=US', True), ("Valid\r\nCN=x, O=ngrok Inc.", True),
    ('NotSigned\r\n', False), ('Valid\r\nCN="ngrok, Inc.", O=Somebody', False), ('Valid\r\nO="Not ngrok, Inc."', False), ("", False)])
def test_only_what_ngrok_signed(program, said, yes):
    program.signature = said
    assert ngrok.signed(ngrok.EXE) is yes


@pytest.fixture
def site(monkeypatch):
    """What the download gives."""
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        z.writestr("ngrok.exe", b"MZ new")
        z.writestr("../evil.exe", b"MZ")
    box = SimpleNamespace(url=ngrok.SITE, data=packed.getvalue())

    class Reply(io.BytesIO):
        pass

    def urlopen(url, timeout):
        assert url == ngrok.SITE
        reply = Reply(box.data)
        reply.url = box.url
        return reply

    monkeypatch.setattr(ngrok, "urlopen", urlopen)
    return box


def test_it_is_fetched_and_only_kept_when_signed(program, site):
    ngrok.get()
    assert ngrok.EXE.read_bytes() == b"MZ new" and sorted(f.name for f in ngrok.FOLDER.rglob("*.exe")) == ["ngrok.exe"]
    program.signature = "NotSigned"
    site.data = site.data.replace(b"MZ new", b"MZ bad")
    with pytest.raises(tools.ToolError):
        ngrok.get()
    assert ngrok.EXE.read_bytes() == b"MZ new" and not list((ngrok.FOLDER / "new").iterdir())


@pytest.mark.parametrize("url, data", [("https://ngrok.com.evil.example/x.zip", None), ("http://bin.ngrok.com/x.zip", None), (ngrok.SITE, b"<html>")])
def test_nothing_from_another_site_and_nothing_broken(program, site, url, data):
    site.url, site.data = url, data or site.data
    with pytest.raises(tools.ToolError):
        ngrok.get()
    assert ngrok.EXE.read_bytes() == b"MZ"


@pytest.mark.parametrize("key", ["", "short", "two words that are long enough", "x" * 201, "--config=C:/evil.yml ......"])
def test_what_is_no_key(program, key):
    with pytest.raises(tools.ToolError):
        ngrok.save_key(key)


def test_only_our_own_ngrok_is_ended(monkeypatch):
    killed = []
    fake = SimpleNamespace(exe=lambda: "C:/Tools/ngrok.exe", kill=lambda: killed.append(1), wait=lambda s: None)
    monkeypatch.setattr(ngrok.psutil, "Process", lambda pid: fake)
    config.write_file(ngrok.RUNNING, "77")
    ngrok.kill_ours()
    assert not killed and not ngrok.RUNNING.exists()
    config.write_file(ngrok.RUNNING, "77")
    fake.exe = lambda: str(ngrok.EXE)
    ngrok.kill_ours()
    assert killed == [1]
