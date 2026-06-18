from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError

from bench_buddy.config.models import BoardConfigError, BoardProfile


def load_board(path: str | Path) -> BoardProfile:
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise BoardConfigError(f"Failed to read/parse {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise BoardConfigError(f"{path}: top-level YAML must be a mapping")
    try:
        return BoardProfile(**raw)
    except ValidationError as exc:
        raise BoardConfigError(f"{path}: invalid board profile:\n{exc}") from exc
