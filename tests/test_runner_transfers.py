from datetime import datetime
from pathlib import Path

import pytest

from bench_buddy.config.models import BoardProfile, TransferTarget
from bench_buddy.logging.session import SessionLog
from bench_buddy.state.app_state import AppState
from bench_buddy.workflows.runner import Runner


class _FakeStat:
    def __init__(self, size): self.st_size = size


class _FakeSFTP:
    def __init__(self, size=10):
        self.size = size
        self.put_calls = []
    def put(self, local, remote): self.put_calls.append((local, remote))
    def stat(self, remote): return _FakeStat(self.size)
    def close(self): pass


class _FakeSSH:
    def __init__(self, *a, **k): pass
    def open_sftp(self): return _FakeSFTP()
    def close(self): pass


def _runner(tmp_path):
    board = BoardProfile(
        name="B", board_id="b", board_type="t", username="u",
        known_ips=["10.0.0.1"],
        transfers={"bitstream": TransferTarget(name="bitstream", remote_path="/home/u/x.bin")},
    )
    session = SessionLog("b", now=lambda: datetime(2026, 6, 18, 10, 0, 0))
    state = AppState(tmp_path / "s.json")
    return Runner(board, session, state, ssh_factory=lambda **k: _FakeSSH()), session


def test_resolve_transfer_found(tmp_path):
    runner, _ = _runner(tmp_path)
    t = runner.resolve_transfer("bitstream")
    assert t.remote_path == "/home/u/x.bin"


def test_resolve_transfer_missing_raises(tmp_path):
    runner, _ = _runner(tmp_path)
    with pytest.raises(KeyError):
        runner.resolve_transfer("nope")


def test_do_upload_with_target_uses_remote_path(tmp_path):
    local = tmp_path / "f.bin"
    local.write_bytes(b"0123456789")
    runner, session = _runner(tmp_path)
    target = runner.resolve_transfer("bitstream")
    res = runner.do_upload(str(local), target=target)
    assert res.remote_path == "/home/u/x.bin"
    assert res.verified is True
    assert any(e.action == "upload" for e in session.events)


def test_do_upload_no_remote_records_error(tmp_path):
    local = tmp_path / "f.bin"
    local.write_bytes(b"x")
    runner, session = _runner(tmp_path)
    res = runner.do_upload(str(local))
    assert res is None
    assert any(e.action == "upload" and e.error for e in session.events)


def test_artifacts_dir_defaults_none():
    b = BoardProfile(name="B", board_id="b", board_type="t", username="u")
    assert b.artifacts_dir is None
