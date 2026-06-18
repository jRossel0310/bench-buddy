from __future__ import annotations

from bench_buddy.config.models import BoardProfile
from bench_buddy.logging.session import SessionEvent, SessionLog

_NETWORK = {"ping", "ssh_test"}
_SSH = {"run_command"}
_TRANSFER = {"upload"}
_SERIAL = {"serial"}


def _fmt(ev: SessionEvent) -> str:
    parts = [f"- `{ev.action}`"]
    if ev.target:
        parts.append(f"target=`{ev.target}`")
    if ev.result:
        parts.append(f"-> {ev.result}")
    if ev.error:
        parts.append(f"**ERROR:** {ev.error}")
    return " ".join(parts)


def _section(title: str, events: list[SessionEvent]) -> str:
    lines = [f"## {title}", ""]
    if not events:
        lines.append("_None._")
    else:
        lines.extend(_fmt(e) for e in events)
    lines.append("")
    return "\n".join(lines)


def generate_markdown(session: SessionLog, board: BoardProfile) -> str:
    evs = session.events
    errors = [e for e in evs if e.error]
    out = [
        "# Bench Buddy Debug Report",
        "",
        "## Board",
        "",
        f"{board.name} (`{board.board_id}`, {board.board_type})",
        "",
        "## Session Summary",
        "",
        f"- Started: {session.started_at.isoformat(timespec='seconds')}",
        f"- Total events: {len(evs)}",
        f"- Errors: {len(errors)}",
        "",
        _section("Network Checks", [e for e in evs if e.action in _NETWORK]),
        _section("SSH Commands Run", [e for e in evs if e.action in _SSH]),
        _section("File Transfers", [e for e in evs if e.action in _TRANSFER]),
        _section("Serial Logs", [e for e in evs if e.action in _SERIAL]),
        _section("Errors / Open Issues", errors),
    ]
    return "\n".join(out)
