from __future__ import annotations

import os
from pathlib import Path

from bench_buddy.boards.registry import BoardRegistry
from bench_buddy.logging.session import SessionLog
from bench_buddy.state.app_state import AppState

#: Env var that pins where boards/, logs/, and state live, so ``bb`` works from
#: any directory. An explicit ``root`` argument still takes precedence.
HOME_ENV_VAR = "BENCH_BUDDY_HOME"


class AppContext:
    def __init__(self, root: str | Path | None = None):
        if root is not None:
            self.root = Path(root)
        else:
            env_home = os.environ.get(HOME_ENV_VAR)
            self.root = Path(env_home) if env_home else Path.cwd()

    @property
    def boards_dir(self) -> Path:
        return self.root / "boards"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    @property
    def state_path(self) -> Path:
        return self.root / ".bench_buddy_state.json"

    def registry(self) -> BoardRegistry:
        return BoardRegistry(self.boards_dir)

    def state(self) -> AppState:
        return AppState(self.state_path)

    def new_session(self, board_id: str) -> SessionLog:
        return SessionLog(board_id)
