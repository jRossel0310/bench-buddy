from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Footer, Header, Input, Label, ListItem, ListView, Log, Static

from bench_buddy.config.models import BoardProfile
from bench_buddy.context import AppContext
from bench_buddy.connections.serial_conn import SerialSession, list_ports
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


def transfer_choices(board: BoardProfile) -> list[tuple[str, str]]:
    return [(name, t.remote_path) for name, t in board.transfers.items()]


ACTIONS = [
    ("ping", "Ping IPs"),
    ("ssh_test", "Test SSH"),
    ("ports", "Detect Ports"),
    ("upload", "Upload"),
    ("serial", "Serial"),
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


class UploadModal(ModalScreen[tuple]):
    """Collects a local path + remote path for an SFTP upload."""

    CSS = """
    UploadModal { align: center middle; }
    #dialog { width: 70; height: auto; border: thick $accent; padding: 1 2; background: $surface; }
    #xfers { height: 6; border: solid $accent; }
    """

    def __init__(self, choices: list[tuple[str, str]]):
        super().__init__()
        self.choices = choices

    def compose(self) -> ComposeResult:
        with Vertical(id="dialog"):
            yield Label("Upload a file (Esc to cancel)")
            yield Input(placeholder="Local path", id="local-input")
            yield Input(placeholder="Remote path", id="remote-input")
            if self.choices:
                yield Label("Saved targets (select to fill remote path):")
                yield ListView(
                    *[ListItem(Label(f"{n}: {r}"), id=f"xfer-{n}") for n, r in self.choices],
                    id="xfers",
                )
            with Horizontal():
                yield Button("Upload", id="up-go", variant="primary")
                yield Button("Cancel", id="up-cancel")

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        name = event.item.id.replace("xfer-", "")
        for n, r in self.choices:
            if n == name:
                self.query_one("#remote-input", Input).value = r

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "up-cancel":
            self.dismiss(None)
            return
        local = self.query_one("#local-input", Input).value.strip()
        remote = self.query_one("#remote-input", Input).value.strip()
        if not local or not remote:
            return
        self.dismiss((local, remote))

    def on_key(self, event) -> None:
        if event.key == "escape":
            self.dismiss(None)


class SerialScreen(Screen):
    """Live serial logging pane: streams incoming lines and sends typed lines."""

    CSS = """
    #serial-log { height: 1fr; border: solid $accent; }
    #serial-input { dock: bottom; }
    """
    BINDINGS = [("escape", "close", "Close")]

    def __init__(self, board, log_dir, port=None, serial_factory=None, now=datetime.now):
        super().__init__()
        self.board = board
        chosen_port = port or (board.preferred_serial_ports[0] if board.preferred_serial_ports else "COM1")
        stamp = now().strftime("%Y%m%d_%H%M%S")
        log_path = Path(log_dir) / board.board_id / f"{stamp}_serial.log"
        kwargs = {"now": now}
        if serial_factory is not None:
            kwargs["serial_factory"] = serial_factory
        self.session = SerialSession(chosen_port, board.serial_baud, log_path, **kwargs)
        self._timer = None

    def compose(self) -> ComposeResult:
        yield Label(f"Serial: {self.session.port} @ {self.session.baud}  (Esc to close)")
        yield Log(id="serial-log")
        yield Input(placeholder="Type a line and Enter to send", id="serial-input")

    def on_mount(self) -> None:
        try:
            self.session.open()
            self.session.start_reader()
        except Exception as exc:  # noqa: BLE001
            self.query_one("#serial-log", Log).write_line(f"[error] could not open port: {exc}")
            return
        self._timer = self.set_interval(0.1, self._drain)

    def _drain(self) -> None:
        log = self.query_one("#serial-log", Log)
        while not self.session.incoming.empty():
            log.write_line(self.session.incoming.get())

    def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if text:
            try:
                self.session.send_line(text)
            except Exception as exc:  # noqa: BLE001
                self.query_one("#serial-log", Log).write_line(f"[error] send failed: {exc}")
        event.input.value = ""

    def close_session(self) -> None:
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        self.session.close()

    def action_close(self) -> None:
        self.close_session()
        self.app.pop_screen()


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

    async def on_list_view_selected(self, event: ListView.Selected) -> None:
        list_id = event.list_view.id
        if list_id == "board-list":
            bid = event.item.id.replace("board-", "")
            try:
                self.selected = self.registry.get(bid)
            except KeyError:
                return
            self.query_one("#details", Static).update(board_detail_text(self.selected))
            cmd_list = self.query_one("#cmd-list", ListView)
            # clear() is async (returns an awaitable); await it before repopulating
            # so the old items are gone before we mount new ones with the same IDs.
            await cmd_list.clear()
            await cmd_list.extend(self._command_items())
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
        elif key == "upload":
            def after(result):
                if not result:
                    self._log("Upload cancelled.")
                    return
                local, remote = result
                up_session = self.context.new_session(self.selected.board_id)
                up_runner = Runner(self.selected, up_session, self.state)
                res = up_runner.do_upload(local, remote_path=remote)
                if res is None:
                    self._log("Upload failed (see session log).")
                else:
                    self._log(f"Uploaded -> {res.remote_path} ({res.size_bytes} bytes, "
                              f"{'verified' if res.verified else 'UNVERIFIED'})")

            self.push_screen(UploadModal(transfer_choices(self.selected)), after)
            return
        elif key == "serial":
            self.push_screen(SerialScreen(self.selected, self.context.logs_dir))
            return
        elif key == "report":
            md = generate_markdown(session, self.selected)
            out = session.save(self.context.logs_dir)
            self._log(f"Report saved alongside session log {out}")
            for line in md.splitlines():
                self._log(line)


def run_tui(root: str | Path | None = None) -> None:
    BenchBuddyApp(AppContext(root)).run()
