from __future__ import annotations

import queue
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

import serial
import serial.tools.list_ports
from pydantic import BaseModel


class PortInfo(BaseModel):
    device: str
    description: str = ""


def list_ports(lister: Callable = serial.tools.list_ports.comports) -> list[PortInfo]:
    return [PortInfo(device=p.device, description=getattr(p, "description", "") or "") for p in lister()]


def timestamp_line(text: str, now: Callable[[], datetime] = datetime.now) -> str:
    return f"[{now().strftime('%H:%M:%S')}] {text}"


class SerialSession:
    def __init__(
        self,
        port: str,
        baud: int,
        log_path: str | Path,
        serial_factory: Callable = serial.Serial,
        now: Callable[[], datetime] = datetime.now,
    ):
        self.port = port
        self.baud = baud
        self.log_path = Path(log_path)
        self._serial_factory = serial_factory
        self._now = now
        self._serial = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.incoming: "queue.Queue[str]" = queue.Queue()

    def open(self) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._serial = self._serial_factory(self.port, self.baud, timeout=1)

    def _handle_incoming(self, raw: bytes) -> str:
        text = raw.decode(errors="replace").rstrip("\r\n")
        line = timestamp_line(text, now=self._now)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        self.incoming.put(line)
        return line

    def _reader_loop(self) -> None:
        while not self._stop.is_set():
            try:
                raw = self._serial.readline()
            except Exception:
                break
            if raw:
                self._handle_incoming(raw)

    def start_reader(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._thread.start()

    def send_line(self, text: str) -> None:
        self._serial.write((text + "\n").encode())

    def close(self) -> None:
        self._stop.set()
        if self._serial is not None:
            try:
                self._serial.close()
            finally:
                self._serial = None
