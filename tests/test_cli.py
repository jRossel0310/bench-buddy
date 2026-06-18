from pathlib import Path

from typer.testing import CliRunner

from bench_buddy.cli import app, _set_root_for_tests, _set_serial_factory_for_tests
import bench_buddy.cli as cli_mod

runner = CliRunner()


class _FakeSerial:
    def __init__(self, *a, **k):
        self._sent = False

    def readline(self):
        if not self._sent:
            self._sent = True
            return b"boot complete\n"
        return b""

    def write(self, data):
        pass

    def close(self):
        pass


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


def test_serial_logs_to_file(tmp_path):
    _setup(tmp_path)
    _set_serial_factory_for_tests(_FakeSerial)
    try:
        result = runner.invoke(app, ["serial", "a", "--port", "COM_TEST", "--seconds", "0.3"])
    finally:
        _set_serial_factory_for_tests(None)
    assert result.exit_code == 0
    logs = list((tmp_path / "logs" / "a").glob("*_serial.log"))
    assert logs, "expected a serial log file to be written"
    assert "boot complete" in logs[0].read_text()


def test_report_writes_markdown(tmp_path, monkeypatch):
    _setup(tmp_path)
    from bench_buddy.connections.network import PingResult
    monkeypatch.setattr(cli_mod, "ping", lambda host, **k: PingResult(host=host, reachable=True))
    result = runner.invoke(app, ["report", "a"])
    assert result.exit_code == 0
    assert "Bench Buddy Debug Report" in result.stdout
