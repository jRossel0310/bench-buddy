from __future__ import annotations

import queue
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import serial
import typer
from rich.console import Console
from rich.table import Table

from bench_buddy.context import AppContext
from bench_buddy.connections.network import ping
from bench_buddy.connections.serial_conn import SerialSession, list_ports
from bench_buddy.logging.reports import generate_markdown
from bench_buddy.workflows.runner import Runner

app = typer.Typer(help="Bench Buddy - FPGA/embedded board bring-up helper.")
console = Console()

_TEST_ROOT: Optional[Path] = None
_SERIAL_FACTORY: Optional[Callable] = None


def _set_root_for_tests(root: Path) -> None:
    global _TEST_ROOT
    _TEST_ROOT = root


def _set_serial_factory_for_tests(factory: Optional[Callable]) -> None:
    global _SERIAL_FACTORY
    _SERIAL_FACTORY = factory


def _ctx() -> AppContext:
    return AppContext(_TEST_ROOT)


def _get_board(ctx: AppContext, board_id: str):
    reg = ctx.registry()
    try:
        return reg.get(board_id)
    except KeyError:
        console.print(f"[red]Unknown board:[/red] {board_id}")
        raise typer.Exit(code=1)


@app.command()
def boards() -> None:
    """List available board profiles."""
    ctx = _ctx()
    reg = ctx.registry()
    table = Table("board_id", "name", "type", "known IPs")
    for b in reg.all():
        table.add_row(b.board_id, b.name, b.board_type, ", ".join(b.known_ips))
    console.print(table)
    for fname, err in reg.errors().items():
        console.print(f"[yellow]Skipped {fname}:[/yellow] {err.splitlines()[0]}")


@app.command("ping")
def ping_cmd(board_id: str) -> None:
    """Ping a board's known IPs."""
    ctx = _ctx()
    board = _get_board(ctx, board_id)
    runner = Runner(board, ctx.new_session(board_id), ctx.state(), ping_fn=ping)
    for res in runner.ping_all():
        status = "[green]reachable[/green]" if res.reachable else "[red]unreachable[/red]"
        console.print(f"{res.host}: {status}")


@app.command("ssh-test")
def ssh_test(board_id: str) -> None:
    """Test SSH connectivity to a board."""
    ctx = _ctx()
    board = _get_board(ctx, board_id)
    runner = Runner(board, ctx.new_session(board_id), ctx.state())
    ok = runner.ssh_test()
    console.print("[green]SSH OK[/green]" if ok else "[red]SSH failed[/red]")
    raise typer.Exit(code=0 if ok else 1)


@app.command()
def run(board_id: str, command_name: str, yes: bool = typer.Option(False, "--yes", "-y")) -> None:
    """Run a saved command on a board."""
    ctx = _ctx()
    board = _get_board(ctx, board_id)
    cmd = board.commands.get(command_name)
    if cmd is None:
        console.print(f"[red]Unknown command:[/red] {command_name}")
        raise typer.Exit(code=1)
    console.print(f"Command: [bold]{cmd.command}[/bold]")

    def confirm(c) -> bool:
        if yes:
            return True
        if not sys.stdin.isatty():
            console.print("[yellow]This command is marked dangerous; pass --yes to run it.[/yellow]")
            return False
        return typer.confirm("This command is dangerous. Run it?")

    runner = Runner(board, ctx.new_session(board_id), ctx.state())
    res = runner.run_saved_command(command_name, confirm=confirm)
    if res is None:
        raise typer.Exit(code=1)
    if res.stdout:
        console.print(res.stdout)
    if res.stderr:
        console.print(f"[red]{res.stderr}[/red]")


@app.command()
def ports() -> None:
    """List detected serial ports."""
    for p in list_ports():
        console.print(f"{p.device}\t{p.description}")


@app.command()
def upload(board_id: str, local_path: str, remote_path: str) -> None:
    """Upload a local file to a board over SFTP and verify it."""
    ctx = _ctx()
    board = _get_board(ctx, board_id)
    console.print(f"Uploading [bold]{local_path}[/bold] -> {remote_path}")
    runner = Runner(board, ctx.new_session(board_id), ctx.state())
    res = runner.do_upload(local_path, remote_path)
    if res is None:
        console.print("[red]Upload failed.[/red]")
        raise typer.Exit(code=1)
    status = "[green]verified[/green]" if res.verified else "[yellow]UNVERIFIED[/yellow]"
    console.print(f"{status} {res.remote_path} ({res.size_bytes} bytes)")


@app.command()
def serial(
    board_id: str,
    port: Optional[str] = typer.Option(None, "--port", help="Serial port (defaults to the board's first preferred port)."),
    baud: Optional[int] = typer.Option(None, "--baud", help="Baud rate (defaults to the board's serial_baud)."),
    seconds: float = typer.Option(0.0, "--seconds", help="Log for N seconds then stop (0 = until Ctrl-C)."),
) -> None:
    """Open a serial logging session for a board, saving timestamped lines to logs/<board_id>/."""
    ctx = _ctx()
    board = _get_board(ctx, board_id)
    chosen = port or (board.preferred_serial_ports[0] if board.preferred_serial_ports else None)
    if chosen is None:
        console.print("[red]No serial port specified and the board has no preferred ports.[/red]")
        raise typer.Exit(code=1)
    chosen_baud = baud or board.serial_baud
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = ctx.logs_dir / board_id / f"{stamp}_serial.log"
    factory = _SERIAL_FACTORY or serial.Serial
    session = SerialSession(chosen, chosen_baud, log_path, serial_factory=factory)
    try:
        session.open()
    except Exception as exc:  # noqa: BLE001
        console.print(f"[red]Could not open {chosen}: {exc}[/red]")
        raise typer.Exit(code=1)
    session.start_reader()
    console.print(f"Logging [bold]{chosen}[/bold] @ {chosen_baud} -> {log_path}  (Ctrl-C to stop)")
    deadline = (time.monotonic() + seconds) if seconds > 0 else None
    try:
        while True:
            try:
                console.print(session.incoming.get(timeout=0.2))
            except queue.Empty:
                pass
            if deadline is not None and time.monotonic() >= deadline:
                break
    except KeyboardInterrupt:
        pass
    finally:
        session.close()
    console.print(f"[dim]Serial log: {log_path}[/dim]")


@app.command()
def report(board_id: str) -> None:
    """Run quick checks and print a Markdown debug report."""
    ctx = _ctx()
    board = _get_board(ctx, board_id)
    session = ctx.new_session(board_id)
    runner = Runner(board, session, ctx.state(), ping_fn=ping)
    runner.ping_all()
    md = generate_markdown(session, board)
    out = session.save(ctx.logs_dir)
    console.print(md)
    console.print(f"\n[dim]Session log: {out}[/dim]")


@app.command()
def tui() -> None:
    """Launch the Textual TUI."""
    from bench_buddy.tui import run_tui
    run_tui(_TEST_ROOT)
