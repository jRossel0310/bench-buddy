from __future__ import annotations

import sys


def app_entry() -> None:
    from bench_buddy.cli import app

    # Default to the TUI when invoked with no arguments.
    if len(sys.argv) == 1:
        from bench_buddy.tui import run_tui

        run_tui()
        return
    app()


if __name__ == "__main__":
    app_entry()
