from datetime import datetime

from bench_buddy.config.models import BoardProfile
from bench_buddy.logging.session import SessionLog
from bench_buddy.logging.reports import generate_markdown


def _board():
    return BoardProfile(name="Kria KR260", board_id="kria_kr260", board_type="fpga-soc", username="ubuntu")


def _session():
    log = SessionLog("kria_kr260", now=lambda: datetime(2026, 6, 18, 10, 0, 0))
    log.record("ping", target="192.168.137.2", result="reachable")
    log.record("ssh_test", target="192.168.137.2", result="ssh ok")
    log.record("run_command", target="ip -br addr", result="eth0 UP")
    log.record("upload", target="/home/ubuntu/x.bin", result="verified 1024 bytes")
    log.record("serial", target="COM3", result="logged to logs/...")
    log.record("run_command", target="bad_cmd", error="exit 127")
    return log


def test_report_has_all_sections():
    md = generate_markdown(_session(), _board())
    for section in [
        "# Bench Buddy Debug Report",
        "## Board",
        "## Session Summary",
        "## Network Checks",
        "## SSH Commands Run",
        "## File Transfers",
        "## Serial Logs",
        "## Errors / Open Issues",
    ]:
        assert section in md


def test_report_includes_board_name():
    md = generate_markdown(_session(), _board())
    assert "Kria KR260" in md


def test_report_lists_errors():
    md = generate_markdown(_session(), _board())
    assert "exit 127" in md


def test_report_includes_command_output():
    md = generate_markdown(_session(), _board())
    assert "ip -br addr" in md
    assert "/home/ubuntu/x.bin" in md
