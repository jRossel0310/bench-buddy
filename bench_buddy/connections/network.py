from __future__ import annotations

import platform
import subprocess
from typing import Callable, Optional

from pydantic import BaseModel


class PingResult(BaseModel):
    host: str
    reachable: bool
    latency_ms: Optional[float] = None
    raw: str = ""


def _ping_cmd(host: str, timeout: float) -> list[str]:
    if platform.system().lower().startswith("win"):
        # -n 1 (one echo), -w timeout in milliseconds
        return ["ping", "-n", "1", "-w", str(int(timeout * 1000)), host]
    # POSIX: -c 1 (one echo), -W timeout in seconds (integer)
    return ["ping", "-c", "1", "-W", str(max(1, int(timeout))), host]


def _default_runner(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def ping(
    host: str,
    timeout: float = 2.0,
    runner: Callable[[list[str]], tuple[int, str]] = _default_runner,
) -> PingResult:
    cmd = _ping_cmd(host, timeout)
    try:
        code, out = runner(cmd)
    except Exception as exc:  # noqa: BLE001 - any spawn failure means unreachable
        return PingResult(host=host, reachable=False, raw=str(exc))
    return PingResult(host=host, reachable=(code == 0), raw=out)
