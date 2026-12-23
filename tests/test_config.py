"""Reading Toby's own files."""

import os

from toby import config


def test_a_quick_second_change_is_not_missed(tmp_path):
    path = tmp_path / "x.json"
    path.write_text('{"n": 1}', "utf-8")
    first = path.stat()
    assert config.cached_json(path) == {"n": 1}
    path.write_text('{"n": 2}', "utf-8")
    os.utime(path, ns=(first.st_mtime_ns, first.st_mtime_ns))  # Windows gave both writes the same time
    assert config.cached_json(path) == {"n": 2}


def test_a_file_that_settled_is_read_once(tmp_path, monkeypatch):
    path = tmp_path / "x.json"
    path.write_text('{"n": 1}', "utf-8")
    os.utime(path, (1_000_000, 1_000_000))
    assert config.cached_json(path) == {"n": 1}
    monkeypatch.setattr(type(path), "read_text", lambda *a: 1 / 0)
    assert config.cached_json(path) == {"n": 1}
