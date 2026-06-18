import json
from datetime import datetime
from pathlib import Path

from bench_buddy.logging.session import SessionLog, SessionEvent


def _fixed_now():
    return datetime(2026, 6, 18, 10, 30, 0)


def test_record_appends_event():
    log = SessionLog("kria_kr260", now=_fixed_now)
    ev = log.record("ping", target="192.168.137.2", result="reachable")
    assert isinstance(ev, SessionEvent)
    assert len(log.events) == 1
    assert log.events[0].action == "ping"
    assert log.events[0].board_id == "kria_kr260"
    assert log.events[0].timestamp.startswith("2026-06-18")


def test_record_error_field():
    log = SessionLog("b", now=_fixed_now)
    log.record("ssh_test", target="192.168.1.2", error="auth failed")
    assert log.events[0].error == "auth failed"


def test_to_jsonl_roundtrip():
    log = SessionLog("b", now=_fixed_now)
    log.record("ping", target="x", result="ok")
    log.record("ports", result="2 found")
    lines = log.to_jsonl().strip().splitlines()
    assert len(lines) == 2
    parsed = json.loads(lines[0])
    assert parsed["action"] == "ping"


def test_save_writes_file(tmp_path: Path):
    log = SessionLog("kria_kr260", now=_fixed_now)
    log.record("ping", target="x", result="ok")
    out = log.save(tmp_path)
    assert out.exists()
    assert out.parent.name == "kria_kr260"
    assert out.read_text().strip()
