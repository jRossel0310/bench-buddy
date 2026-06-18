from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable

from pydantic import BaseModel


class SessionEvent(BaseModel):
    timestamp: str
    board_id: str
    action: str
    target: str = ""
    result: str = ""
    error: str = ""


class SessionLog:
    def __init__(self, board_id: str, now: Callable[[], datetime] = datetime.now):
        self.board_id = board_id
        self._now = now
        self.started_at = now()
        self.events: list[SessionEvent] = []

    def record(self, action: str, target: str = "", result: str = "", error: str = "") -> SessionEvent:
        ev = SessionEvent(
            timestamp=self._now().isoformat(timespec="seconds"),
            board_id=self.board_id,
            action=action,
            target=target,
            result=result,
            error=error,
        )
        self.events.append(ev)
        return ev

    def to_jsonl(self) -> str:
        return "\n".join(e.model_dump_json() for e in self.events) + ("\n" if self.events else "")

    def save(self, logs_root: str | Path) -> Path:
        stamp = self.started_at.strftime("%Y%m%d_%H%M%S")
        out_dir = Path(logs_root) / self.board_id
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"session_{stamp}.jsonl"
        out.write_text(self.to_jsonl(), encoding="utf-8")
        return out
