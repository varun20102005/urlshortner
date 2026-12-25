import os
import subprocess
from pathlib import Path
from types import SimpleNamespace
import pytest
from ops.maintenance import maintain


def runner(calls, failure=None):
    def run(args, **kwargs):
        calls.append(args[0])
        assert kwargs["check"]
        if args[0] == failure:
            raise subprocess.CalledProcessError(1, args)
        if args[0] == "pg_dump":
            Path(args[-1]).write_bytes(b"test archive")
        if args[0] == "psql":
            if "-c" in args:
                return SimpleNamespace(stdout="t")
            assert "days=90" in args
            assert "daily_clicks" in kwargs["input"]
            return SimpleNamespace(stdout="5000" if calls.count("psql") == 2 else "2")
    return run


def test_verified_rotation_without_pruning(tmp_path):
    old = tmp_path / "vkurl-20240101T000000Z-12345678.dump"
    old.write_bytes(b"old")
    os.utime(old, (10, 10))
    calls = []
    archive = maintain(tmp_path, run=runner(calls))
    assert archive.read_bytes() == b"test archive"
    assert not old.exists()
    assert calls == ["pg_dump", "pg_restore"]


@pytest.mark.parametrize("failure", ["pg_dump", "pg_restore"])
def test_failure_preserves_archives_and_events(tmp_path, failure):
    calls = []
    old = tmp_path / "vkurl-20240101T000000Z-12345678.dump"
    old.write_bytes(b"old")
    os.utime(old, (10, 10))
    with pytest.raises(subprocess.CalledProcessError):
        maintain(tmp_path, 90, runner(calls, failure))
    assert list(tmp_path.iterdir()) == [old]
    assert "psql" not in calls


def test_batches_run_after_verification(tmp_path):
    calls = []
    maintain(tmp_path, 90, runner(calls))
    assert calls == ["pg_dump", "pg_restore", "createdb", "pg_restore", "psql", "dropdb", "psql", "psql"]


def test_retention_guard(tmp_path):
    with pytest.raises(ValueError):
        maintain(tmp_path, 1, runner([]))
