from datetime import datetime
from pathlib import Path

from bench_buddy.config.models import BoardProfile, Command
from bench_buddy.logging.session import SessionLog
from bench_buddy.state.app_state import AppState
from bench_buddy.connections.network import PingResult
from bench_buddy.connections.ssh import CommandResult
from bench_buddy.workflows.runner import Runner


def _board(**over):
    base = dict(
        name="B", board_id="b", board_type="t", username="u",
        known_ips=["10.0.0.1", "10.0.0.2"],
        commands={
            "safe": Command(description="d", command="ls", dangerous=False),
            "boom": Command(description="d", command="sudo reboot", dangerous=True),
        },
    )
    base.update(over)
    return BoardProfile(**base)


def _runner(tmp_path, board=None, ssh_factory=None, ping_fn=None):
    board = board or _board()
    session = SessionLog(board.board_id, now=lambda: datetime(2026, 6, 18, 10, 0, 0))
    state = AppState(tmp_path / "state.json")
    return Runner(board, session, state, ssh_factory=ssh_factory, ping_fn=ping_fn), session, state


class _FakeSSH:
    def __init__(self, *a, **k): pass
    def run_command(self, cmd): return CommandResult(exit_status=0, stdout="ok:" + cmd, stderr="")
    def test_connection(self): return True
    def close(self): pass


def test_ping_all_records_and_saves_last_good(tmp_path):
    def ping_fn(host, **k):
        return PingResult(host=host, reachable=(host == "10.0.0.2"))
    runner, session, state = _runner(tmp_path, ping_fn=ping_fn)
    results = runner.ping_all()
    assert len(results) == 2
    assert state.get_last_good_ip("b") == "10.0.0.2"
    assert any(e.action == "ping" for e in session.events)


def test_run_safe_command_executes(tmp_path):
    runner, session, _ = _runner(tmp_path, ssh_factory=lambda **k: _FakeSSH())
    res = runner.run_saved_command("safe", confirm=lambda c: True)
    assert res.stdout == "ok:ls"
    assert any(e.action == "run_command" for e in session.events)


def test_dangerous_command_aborts_when_declined(tmp_path):
    runner, session, _ = _runner(tmp_path, ssh_factory=lambda **k: _FakeSSH())
    res = runner.run_saved_command("boom", confirm=lambda c: False)
    assert res is None
    assert any("aborted" in (e.result or "") for e in session.events)


def test_dangerous_command_runs_when_confirmed(tmp_path):
    seen = {}
    def confirm(cmd):
        seen["cmd"] = cmd.command
        return True
    runner, _, _ = _runner(tmp_path, ssh_factory=lambda **k: _FakeSSH())
    res = runner.run_saved_command("boom", confirm=confirm)
    assert seen["cmd"] == "sudo reboot"
    assert res.exit_status == 0


def test_resolve_host_prefers_last_good(tmp_path):
    runner, _, state = _runner(tmp_path)
    state.set_last_good_ip("b", "10.0.0.2")
    assert runner.resolve_host(None) == "10.0.0.2"


def test_resolve_host_falls_back_to_first_known(tmp_path):
    runner, _, _ = _runner(tmp_path)
    assert runner.resolve_host(None) == "10.0.0.1"
