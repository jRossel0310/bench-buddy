from datetime import datetime
from pathlib import Path

from bench_buddy.config.models import BoardProfile
from bench_buddy.logging.session import SessionLog
from bench_buddy.state.app_state import AppState
from bench_buddy.workflows.runner import Runner


class _FakeStat:
    def __init__(self, size): self.st_size = size


class _FakeSFTP:
    def __init__(self, size=2048):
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
    board = BoardProfile(name="B", board_id="b", board_type="t", username="u", known_ips=["10.0.0.1"])
    session = SessionLog("b", now=lambda: datetime(2026, 6, 18, 10, 0, 0))
    state = AppState(tmp_path / "s.json")
    return Runner(board, session, state, ssh_factory=lambda **k: _FakeSSH()), session


def test_do_upload_records_and_verifies(tmp_path):
    local = tmp_path / "f.bin"
    local.write_bytes(b"x" * 2048)
    runner, session = _runner(tmp_path)
    res = runner.do_upload(str(local), "/home/u/f.bin")
    assert res.verified is True
    assert res.size_bytes == 2048
    assert any(e.action == "upload" for e in session.events)


def test_do_upload_missing_local_records_error(tmp_path):
    runner, session = _runner(tmp_path)
    res = runner.do_upload("/no/such.bin", "/home/u/f.bin")
    assert res is None
    assert any(e.action == "upload" and e.error for e in session.events)
