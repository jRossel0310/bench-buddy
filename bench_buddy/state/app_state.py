from __future__ import annotations

import json
from pathlib import Path


class AppState:
    def __init__(self, path: str | Path):
        self._path = Path(path)
        self._data: dict = {"boards": {}}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            loaded = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self._data = {"boards": dict(loaded.get("boards", {}))}
        except (OSError, json.JSONDecodeError):
            self._data = {"boards": {}}

    def _save(self) -> None:
        self._path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")

    def get_last_good_ip(self, board_id: str) -> str | None:
        return self._data["boards"].get(board_id, {}).get("last_good_ip")

    def set_last_good_ip(self, board_id: str, ip: str) -> None:
        self._data["boards"].setdefault(board_id, {})["last_good_ip"] = ip
        self._save()
