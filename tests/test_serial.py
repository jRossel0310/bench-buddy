from datetime import datetime
from pathlib import Path

from bench_buddy.connections.serial_conn import (
    PortInfo, list_ports, timestamp_line, SerialSession,
)


class _FakePort:
    def __init__(self, device, description):
        self.device = device
        self.description = description


class _FakeSerial:
    def __init__(self, *a, **k):
        self.written = b""
        self.is_open = True
    def write(self, data): self.written += data
    def close(self): self.is_open = False


def test_list_ports_maps_fields():
    ports = list_ports(lister=lambda: [_FakePort("COM3", "USB Serial")])
    assert ports == [PortInfo(device="COM3", description="USB Serial")]


def test_timestamp_line_format():
    line = timestamp_line("hello", now=lambda: datetime(2026, 6, 18, 10, 30, 5))
    assert line == "[10:30:05] hello"


def test_send_line_writes_newline(tmp_path: Path):
    s = SerialSession("COM3", 115200, tmp_path / "s.log", serial_factory=_FakeSerial)
    s.open()
    s.send_line("reboot")
    assert s._serial.written == b"reboot\n"


def test_handle_incoming_writes_log(tmp_path: Path):
    log = tmp_path / "s.log"
    s = SerialSession(
        "COM3", 115200, log,
        serial_factory=_FakeSerial,
        now=lambda: datetime(2026, 6, 18, 10, 0, 0),
    )
    s.open()
    line = s._handle_incoming(b"boot complete")
    assert line == "[10:00:00] boot complete"
    assert "boot complete" in log.read_text()
