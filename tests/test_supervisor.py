"""The supervisor restarts a crashed bar, stops on a clean exit, and gives up on a crash loop.
Bar runs are faked: each 'run' just returns the next exit code."""

import logging

import pytest

from toby import cli, config, supervisor


@pytest.fixture
def fake_bar(monkeypatch):
    runs = []

    def make(*codes):
        codes = list(codes)

        def call(cmd, **kwargs):
            runs.append(cmd)
            return codes.pop(0)

        monkeypatch.setattr(supervisor.subprocess, "call", call)
        monkeypatch.setattr(supervisor.time, "sleep", lambda s: None)
        return runs

    return make


def test_clean_exit_stops(fake_bar):
    runs = fake_bar(0)
    assert supervisor.run() == 0
    assert len(runs) == 1 and runs[0][-2:] == ["toby", "bar"]
    assert not config.PID_FILE.exists()


def test_crash_then_restart(fake_bar):
    runs = fake_bar(1, 3221225477, 0)  # crash, hard crash (access violation), then clean
    assert supervisor.run() == 0
    assert len(runs) == 3
    log = config.LOG_FILE.read_text() if config.LOG_FILE.exists() else ""
    assert log == "" or "crashed" in log


def test_crash_loop_gives_up(fake_bar):
    runs = fake_bar(1, 1, 1, 1)
    assert supervisor.run() == 1
    assert len(runs) == supervisor.MAX_CRASHES
    assert not config.PID_FILE.exists()


def test_stop_request_wins_over_exit_code(fake_bar):
    def call(cmd, **kwargs):
        config.STOP_FILE.write_text("stop")
        return 1  # killed while stopping

    fake_bar()
    supervisor.subprocess.call = call
    assert supervisor.run() == 0
    assert not config.STOP_FILE.exists()


def test_big_log_is_rotated():
    config.ensure_home()
    config.LOG_FILE.write_text("x" * (supervisor.LOG_LIMIT + 10))
    supervisor._rotate_log()
    assert config.LOG_FILE.with_suffix(".log.1").exists()
    assert not config.LOG_FILE.exists()


def test_logs_command(capsys):
    assert cli.main(["logs"]) == 0
    assert "No log yet" in capsys.readouterr().out
    config.LOG_FILE.write_text("\n".join(f"line {i} INFO ok" for i in range(50)) + "\n2026 ERROR boom\n")
    assert cli.main(["logs", "-n", "3"]) == 0
    out = capsys.readouterr().out
    assert "boom" in out and "line 48" in out and "line 10" not in out


def test_the_log_is_written_the_way_it_is_read(monkeypatch):
    seen = {}
    monkeypatch.setattr(logging, "basicConfig", lambda **options: seen.update(options))
    monkeypatch.setattr(config, "running_pid", lambda: 1)
    assert supervisor.run() == 1 and seen["encoding"] == "utf-8"
