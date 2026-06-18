from __future__ import annotations

from pathlib import Path

from bench_buddy.config.loader import load_board
from bench_buddy.config.models import BoardConfigError, BoardProfile


class BoardRegistry:
    def __init__(self, boards_dir: str | Path):
        self._dir = Path(boards_dir)
        self._boards: dict[str, BoardProfile] = {}
        self._errors: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        self._boards.clear()
        self._errors.clear()
        if not self._dir.is_dir():
            return
        for path in sorted(self._dir.glob("*.yaml")):
            try:
                profile = load_board(path)
            except BoardConfigError as exc:
                self._errors[path.name] = str(exc)
                continue
            self._boards[profile.board_id] = profile

    def all(self) -> list[BoardProfile]:
        return [self._boards[k] for k in sorted(self._boards)]

    def get(self, board_id: str) -> BoardProfile:
        return self._boards[board_id]

    def errors(self) -> dict[str, str]:
        return dict(self._errors)
