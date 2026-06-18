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
from bench_buddy.config.loader import load_board
from bench_buddy.config.models import BoardConfigError
from bench_buddy.config.scaffold import scaffold_yaml
from bench_buddy.connections.artifacts import find_artifacts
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
def upload(
    board_id: str,
    local_path: str,
    remote_path: Optional[str] = typer.Argument(None),
    target: Optional[str] = typer.Option(None, "--target", help="Use a saved transfer target's remote path."),
) -> None:
    """Upload a local file to a board over SFTP and verify it."""
    ctx = _ctx()
    board = _get_board(ctx, board_id)
    runner = Runner(board, ctx.new_session(board_id), ctx.state())
    tgt = None
    if target is not None:
        try:
            tgt = runner.resolve_transfer(target)
        except KeyError:
            console.print(f"[red]Unknown transfer target:[/red] {target}")
            raise typer.Exit(code=1)
    dest = remote_path or (tgt.remote_path if tgt else None)
    if dest is None:
        console.print("[red]Provide a remote_path or --target.[/red]")
        raise typer.Exit(code=1)
    console.print(f"Uploading [bold]{local_path}[/bold] -> {dest}")
    res = runner.do_upload(local_path, remote_path=remote_path, target=tgt)
    if res is None:
        console.print("[red]Upload failed.[/red]")
        raise typer.Exit(code=1)
    status = "[green]verified[/green]" if res.verified else "[yellow]UNVERIFIED[/yellow]"
    console.print(f"{status} {res.remote_path} ({res.size_bytes} bytes)")


@app.command()
def artifacts(
    board_id: str,
    directory: Optional[str] = typer.Argument(None, help="Scan dir (defaults to board.artifacts_dir)."),
    target: Optional[str] = typer.Option(None, "--target", help="Upload an artifact to this transfer target."),
    index: int = typer.Option(0, "--index", help="Which artifact (0 = newest)."),
) -> None:
    """List local FPGA build artifacts, optionally uploading one to the board."""
    ctx = _ctx()
    board = _get_board(ctx, board_id)
    root = directory or board.artifacts_dir
    if root is None:
        console.print("[red]No directory given and the board has no artifacts_dir.[/red]")
        raise typer.Exit(code=1)
    found = find_artifacts(root)
    if not found:
        console.print(f"No artifacts found under {root}.")
        raise typer.Exit(code=0)
    table = Table("#", "file", "size", "modified")
    for i, a in enumerate(found):
        table.add_row(
            str(i),
            Path(a.path).name,
            f"{a.size_bytes}",
            datetime.fromtimestamp(a.mtime).isoformat(timespec="seconds"),
        )
    console.print(table)
    if target is None:
        return
    if index < 0 or index >= len(found):
        console.print(f"[red]--index {index} out of range (0..{len(found) - 1}).[/red]")
        raise typer.Exit(code=1)
    runner = Runner(board, ctx.new_session(board_id), ctx.state())
    try:
        transfer = runner.resolve_transfer(target)
    except KeyError:
        console.print(f"[red]Unknown transfer target:[/red] {target}")
        raise typer.Exit(code=1)
    chosen = found[index]
    console.print(f"Uploading [bold]{Path(chosen.path).name}[/bold] -> {transfer.remote_path}")
    res = runner.do_upload(chosen.path, target=transfer)
    if res is None:
        console.print("[red]Upload failed.[/red]")
        raise typer.Exit(code=1)
    status = "[green]verified[/green]" if res.verified else "[yellow]UNVERIFIED[/yellow]"
    console.print(f"{status} {res.remote_path} ({res.size_bytes} bytes)")


@app.command()
def validate(board_id: Optional[str] = typer.Argument(None)) -> None:
    """Validate one or all board profiles."""
    ctx = _ctx()
    boards_dir = ctx.boards_dir
    if board_id is not None:
        path = boards_dir / f"{board_id}.yaml"
        try:
            load_board(path)
            console.print(f"[green]OK[/green] {board_id}")
        except BoardConfigError as exc:
            console.print(f"[red]INVALID[/red] {board_id}: {str(exc).splitlines()[0]}")
            raise typer.Exit(code=1)
        return
    bad = 0
    for path in sorted(boards_dir.glob("*.yaml")):
        try:
            board = load_board(path)
            console.print(f"[green]OK[/green] {board.board_id} ({path.name})")
        except BoardConfigError as exc:
            bad += 1
            console.print(f"[red]INVALID[/red] {path.name}: {str(exc).splitlines()[0]}")
    if bad:
        raise typer.Exit(code=1)


@app.command("add-board")
def add_board(
    board_id: str,
    template: bool = typer.Option(False, "--template", help="Write a commented scaffold instead of prompting."),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing profile."),
) -> None:
    """Create a new board profile (guided prompts by default)."""
    ctx = _ctx()
    ctx.boards_dir.mkdir(parents=True, exist_ok=True)
    path = ctx.boards_dir / f"{board_id}.yaml"
    if path.exists() and not force:
        console.print(f"[red]{path.name} already exists.[/red] Use --force to overwrite.")
        raise typer.Exit(code=1)
    if template:
        text = scaffold_yaml(board_id)
    else:
        name = typer.prompt("Board name", default=board_id)
        board_type = typer.prompt("Board type", default="embedded-linux")
        username = typer.prompt("Username", default="user")
        ips_raw = typer.prompt("Known IPs (comma-separated)", default="")
        ssh_port = int(typer.prompt("SSH port", default="22"))
        serial_baud = int(typer.prompt("Serial baud", default="115200"))
        ips = [ip.strip() for ip in ips_raw.split(",") if ip.strip()]
        text = scaffold_yaml(
            board_id, name=name, board_type=board_type, username=username,
            known_ips=ips, ssh_port=ssh_port, serial_baud=serial_baud,
        )
    path.write_text(text, encoding="utf-8")
    try:
        load_board(path)
        console.print(f"[green]Wrote {path}[/green]")
    except BoardConfigError as exc:
        console.print(f"[yellow]Wrote {path} but it is not yet valid:[/yellow] {str(exc).splitlines()[0]}")
        raise typer.Exit(code=1)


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
