from pathlib import Path

from typer.testing import CliRunner

from bench_buddy.cli import app, _set_root_for_tests
import bench_buddy.cli as cli_mod

runner = CliRunner()


def _setup(tmp_path: Path):
    boards = tmp_path / "boards"
    boards.mkdir()
    (boards / "a.yaml").write_text(
        "name: Alpha\nboard_id: a\nboard_type: t\nusername: u\n"
        "known_ips: [10.0.0.1]\n"
        "commands:\n  safe: { description: d, command: 'echo hi', dangerous: false }\n"
        "  boom: { description: d, command: 'sudo reboot', dangerous: true }\n"
    )
    _set_root_for_tests(tmp_path)


def test_boards_lists_profiles(tmp_path):
    _setup(tmp_path)
    result = runner.invoke(app, ["boards"])
    assert result.exit_code == 0
    assert "Alpha" in result.stdout


def test_ports_runs(tmp_path, monkeypatch):
    _setup(tmp_path)
    monkeypatch.setattr(cli_mod, "list_ports", lambda: [])
    result = runner.invoke(app, ["ports"])
    assert result.exit_code == 0


def test_ping_uses_injected(tmp_path, monkeypatch):
    _setup(tmp_path)
    from bench_buddy.connections.network import PingResult
    monkeypatch.setattr(cli_mod, "ping", lambda host, **k: PingResult(host=host, reachable=True))
    result = runner.invoke(app, ["ping", "a"])
    assert result.exit_code == 0
    assert "10.0.0.1" in result.stdout


def test_run_dangerous_requires_yes(tmp_path):
    _setup(tmp_path)
    result = runner.invoke(app, ["run", "a", "boom"])  # no --yes, no tty
    assert "dangerous" in result.stdout.lower()


def test_report_writes_markdown(tmp_path, monkeypatch):
    _setup(tmp_path)
    from bench_buddy.connections.network import PingResult
    monkeypatch.setattr(cli_mod, "ping", lambda host, **k: PingResult(host=host, reachable=True))
    result = runner.invoke(app, ["report", "a"])
    assert result.exit_code == 0
    assert "Bench Buddy Debug Report" in result.stdout
