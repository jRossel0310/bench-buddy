from __future__ import annotations

from pathlib import Path
from typing import Optional

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Label, ListItem, ListView, Log, Static

from bench_buddy.config.models import BoardProfile
from bench_buddy.context import AppContext
from bench_buddy.connections.serial_conn import list_ports
from bench_buddy.logging.reports import generate_markdown
from bench_buddy.workflows.runner import Runner


def board_detail_text(board: BoardProfile) -> str:
    lines = [
        f"Name: {board.name}",
        f"ID: {board.board_id}   Type: {board.board_type}",
        f"User: {board.username}   SSH port: {board.ssh_port}",
        f"Baud: {board.serial_baud}",
        f"Known IPs: {', '.join(board.known_ips) or '(none)'}",
        f"Serial ports: {', '.join(board.preferred_serial_ports) or '(none)'}",
        "",
        "Commands (select below to run):",
    ]
    for name, cmd in board.commands.items():
        flag = "  [DANGEROUS]" if cmd.dangerous else ""
        lines.append(f"  {name}: {cmd.command}{flag}")
    if board.notes:
        lines += ["", f"Notes: {board.notes}"]
    return "\n".join(lines)


ACTIONS = [
    ("ping", "Ping IPs"),
    ("ssh_test", "Test SSH"),
    ("ports", "Detect Ports"),
    ("report", "Gen Report"),
]


class ConfirmModal(ModalScreen[bool]):
    """Confirmation dialog for dangerous commands."""

    CSS = """
    ConfirmModal { align: center middle; }
    #dialog { width: 60; height: auto; border: thick $error; padding: 1 2; background: $surface; }
    """

    def __init__(self, command: str):
        super().__init__()
        self.command = command

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label(f"DANGEROUS command:\n\n  {self.command}\n\nRun it?")
            with Horizontal():
                yield Button("Run", id="confirm-yes", variant="error")
                yield Button("Cancel", id="confirm-no")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm-yes")


class BenchBuddyApp(App):
    CSS = """
    #sidebar { width: 32; border: solid $accent; }
    #main { border: solid $accent; }
    #cmd-list { height: 8; border: solid $accent; }
    #status { height: 12; border: solid $accent; }
    """
    BINDINGS = [("q", "quit", "Quit")]

    def __init__(self, context: AppContext):
        super().__init__()
        self.context = context
        self.registry = context.registry()
        self.boards = self.registry.all()
        self.state = context.state()
        self.selected: Optional[BoardProfile] = self.boards[0] if self.boards else None

    def action_labels(self) -> list[str]:
        return [label for _key, label in ACTIONS]

    def _command_items(self) -> list[ListItem]:
        if self.selected is None:
            return []
        return [
            ListItem(Label(f"{name}: {cmd.command}"), id=f"cmd-{name}")
            for name, cmd in self.selected.commands.items()
        ]

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Label("Boards")
                yield ListView(
                    *[ListItem(Label(b.name), id=f"board-{b.board_id}") for b in self.boards],
                    id="board-list",
                )
            with Vertical(id="main"):
                yield Static(
                    board_detail_text(self.selected) if self.selected else "No boards found.",
                    id="details",
                )
                yield ListView(*self._command_items(), id="cmd-list")
                with Horizontal(id="actions"):
                    for key, label in ACTIONS:
                        yield Button(label, id=f"act-{key}")
        yield Log(id="status")
        yield Footer()

    def _log(self, msg: str) -> None:
        self.query_one("#status", Log).write_line(msg)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        list_id = event.list_view.id
        if list_id == "board-list":
            bid = event.item.id.replace("board-", "")
            try:
                self.selected = self.registry.get(bid)
            except KeyError:
                return
            self.query_one("#details", Static).update(board_detail_text(self.selected))
            cmd_list = self.query_one("#cmd-list", ListView)
            cmd_list.clear()
            for item in self._command_items():
                cmd_list.append(item)
            self._log(f"Selected {self.selected.name}")
        elif list_id == "cmd-list" and event.item is not None:
            self._run_command(event.item.id.replace("cmd-", ""))

    def _run_command(self, name: str) -> None:
        if self.selected is None:
            return
        cmd = self.selected.commands.get(name)
        if cmd is None:
            return
        if cmd.dangerous:
            def after(confirmed: bool) -> None:
                if confirmed:
                    self._do_run(name)
                else:
                    self._log(f"Aborted dangerous command: {name}")

            self.push_screen(ConfirmModal(cmd.command), after)
        else:
            self._do_run(name)

    def _do_run(self, name: str) -> None:
        cmd = self.selected.commands[name]
        session = self.context.new_session(self.selected.board_id)
        runner = Runner(self.selected, session, self.state)
        self._log(f"$ {cmd.command}")
        res = runner.run_saved_command(name, confirm=lambda c: True)
        if res is None:
            self._log(f"Command '{name}' failed (see session log).")
            return
        for line in (res.stdout or "").splitlines():
            self._log(line)
        if res.stderr.strip():
            self._log(f"[stderr] {res.stderr.strip()}")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if not (event.button.id or "").startswith("act-"):
            return
        if self.selected is None:
            self._log("No board selected.")
            return
        key = event.button.id.replace("act-", "")
        session = self.context.new_session(self.selected.board_id)
        runner = Runner(self.selected, session, self.state)
        if key == "ping":
            for res in runner.ping_all():
                self._log(f"ping {res.host}: {'reachable' if res.reachable else 'unreachable'}")
        elif key == "ssh_test":
            ok = runner.ssh_test()
            self._log(f"SSH {'OK' if ok else 'failed'}")
        elif key == "ports":
            ports = list_ports()
            self._log(f"{len(ports)} serial port(s): " + ", ".join(p.device for p in ports))
        elif key == "report":
            md = generate_markdown(session, self.selected)
            out = session.save(self.context.logs_dir)
            self._log(f"Report saved alongside session log {out}")
            for line in md.splitlines():
                self._log(line)


def run_tui(root: str | Path | None = None) -> None:
    BenchBuddyApp(AppContext(root)).run()
