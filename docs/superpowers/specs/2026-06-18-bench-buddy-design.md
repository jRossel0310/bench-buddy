# Bench Buddy — Design Spec

**Date:** 2026-06-18
**Status:** Approved for implementation

## What it is

Bench Buddy is a local, terminal-based developer/hardware bring-up tool for FPGA
and embedded-Linux dev boards (e.g. Kria KR260, PYNQ-Z2, Raspberry Pi). It
reduces the friction of board bring-up: finding serial ports, checking IPs,
testing SSH, transferring files, running common commands, and saving useful
logs.

It is a single-user local tool. **Non-goals:** no cloud sync, no accounts/auth,
no database, no plugin system, no full terminal emulator. Prioritize a correct,
usable MVP over polish.

## Architecture

Layered, with a **UI-agnostic core** so the Textual TUI and the Typer CLI both
call the same logic. Every user action flows through `workflows.runner`, which
runs the operation, records a session event, and returns a typed result object.
The CLI prints it (via Rich); the TUI renders it into its status panel. One code
path, two front-ends.

```
bench_buddy/
  config/      Pydantic models + YAML loader (BoardProfile, Command, TransferTarget)
  boards/      registry: discover & load boards/*.yaml
  connections/ network (ping), ssh (Paramiko), sftp (Paramiko), serial_conn (pyserial)
  workflows/   runner: action -> execute -> log -> typed result
  logging/     session (in-memory + JSONL on disk), reports (Markdown)
  state/       app_state: last-successful-IP per board, persisted to JSON
  cli.py       Typer commands (thin wrappers over workflows)
  tui.py       Textual app (thin wrapper over workflows)
  main.py      entrypoint dispatch (default: launch TUI)
```

### Layer responsibilities & interfaces

- **config/models.py** — Pydantic models:
  - `Command{ description: str, command: str, dangerous: bool = False }`
  - `TransferTarget{ name: str, local_path: str | None, remote_path: str }`
  - `BoardProfile{ name, board_id, board_type, username, known_ips: list[str],
    ssh_port: int = 22, serial_baud: int = 115200, preferred_serial_ports:
    list[str] = [], remote_paths: dict[str,str] = {}, commands: dict[str,Command]
    = {}, transfers: dict[str,TransferTarget] = {}, notes: str = "" }`.
  - Validation: non-empty name/board_id, port in 1..65535, baud > 0, IPs parse as
    host/IP strings.
- **config/loader.py** — `load_board(path) -> BoardProfile`, raising a clear
  `BoardConfigError` on YAML or validation failure (wraps Pydantic
  `ValidationError` with the file path).
- **boards/registry.py** — `BoardRegistry(boards_dir)` with `list_boards()`,
  `get(board_id)`, `all()`. Loads every `*.yaml`, skips+reports invalid ones.
- **connections/network.py** — `ping(host, timeout=2) -> PingResult{host,
  reachable, latency_ms|None, raw}`. Uses `subprocess` to call the system `ping`
  with platform-correct flags (`-n 1 -w <ms>` on Windows, `-c 1 -W <s>` on
  POSIX). No raw sockets / no admin needed.
- **connections/ssh.py** — `SSHClient` wrapper over Paramiko. Auth order:
  agent -> private keys -> in-memory password (prompted by the caller, passed in;
  never persisted). `run_command(cmd) -> CommandResult{exit_status, stdout,
  stderr}`. `test_connection() -> bool`.
- **connections/sftp.py** — `upload(local, remote) -> TransferResult{remote_path,
  size_bytes, verified}`. Verifies via SFTP `stat` after upload; returns size.
- **connections/serial_conn.py** — `list_ports() -> list[PortInfo]`. `SerialSession`
  opens a port at the board baud, runs a background reader thread that pushes
  timestamped lines onto a thread-safe `queue.Queue`, tees them to a log file,
  and exposes `send_line(text)` and `read_pending()`.
- **workflows/runner.py** — orchestration functions: `do_ping_all`,
  `do_ssh_test`, `do_run_command`, `do_upload`, `do_detect_ports`,
  `start_serial`, `do_generate_report`. Each appends a `SessionEvent` and
  updates app state where relevant (e.g. last successful IP).
- **logging/session.py** — `SessionLog` holding `SessionEvent{timestamp,
  board_id, action, target, result, error}`. Append-only; persisted as JSONL to
  `logs/<board_id>/session_<ts>.jsonl`.
- **logging/reports.py** — `generate_markdown(session, board) -> str` producing
  the report structure below.
- **state/app_state.py** — `AppState` persisted to project-local
  `.bench_buddy_state.json`: maps `board_id -> { last_good_ip }`.

## Key behaviors

- **SSH auth:** agent -> keys -> in-memory password fallback prompted at connect
  time. The password is never written to disk, YAML, or state. No plaintext
  passwords stored anywhere.
- **Networking tri-state:** `unreachable`, `ping-ok`, `ssh-ok`. Ping each known
  IP; the last IP that is SSH-reachable (or ping-reachable if none SSH) is saved
  as `last_good_ip` in app state.
- **Dangerous commands** (`dangerous: true`) require explicit confirmation: a
  `--yes`/prompt in the CLI, a modal in the TUI. Always show the exact command
  text before running. Never run arbitrary commands silently.
- **Serial:** read-only streaming with timestamps PLUS a send-line input.
  Background reader thread + queue so the Textual event loop stays responsive.
  Logs to `logs/<board_id>/<ts>_serial.log`.

## TUI layout (Textual)

- Left panel: saved board list (selectable).
- Main panel: selected board details (IPs, port, baud, commands, paths, notes).
- Action panel / command palette: ping, ssh-test, detect ports, run saved
  command, upload file, serial session, generate report.
- Bottom status panel: recent output, errors, progress messages (fed by the
  session log).

The TUI is the primary interface but stays a thin wrapper over `workflows`.

## CLI (Typer)

```
bench-buddy tui
bench-buddy boards
bench-buddy ping <board_id>
bench-buddy ssh-test <board_id>
bench-buddy run <board_id> <command_name>     # dangerous -> confirm or --yes
bench-buddy ports
bench-buddy report <board_id>
```

## Disk layout

- `boards/*.yaml` — board profiles (Kria KR260, PYNQ-Z2, Raspberry Pi shipped).
- `.bench_buddy_state.json` — project-local app state (last good IP per board).
- `logs/<board_id>/<ts>_serial.log` — serial capture.
- `logs/<board_id>/session_<ts>.jsonl` — session events.

## Markdown report structure

```
# Bench Buddy Debug Report
## Board
## Session Summary
## Network Checks
## SSH Commands Run
## File Transfers
## Serial Logs
## Errors / Open Issues
```

## Example board profile (Kria KR260)

```yaml
name: Kria KR260
board_id: kria_kr260
board_type: fpga-soc
username: ubuntu
known_ips: [192.168.137.2, 192.168.50.2]
ssh_port: 22
serial_baud: 115200
preferred_serial_ports: [COM3, /dev/ttyUSB1]
remote_paths:
  home: /home/ubuntu
commands:
  check_network: { description: Show network interfaces, command: ip -br addr, dangerous: false }
  list_home:     { description: List home dir, command: ls -lh ~, dangerous: false }
  py_version:    { description: Python version, command: python3 --version, dangerous: false }
  tclk_read:     { description: Run tclk reader, command: python3 ~/tclk_read.py, dangerous: false }
  reboot:        { description: Reboot the board, command: sudo reboot, dangerous: true }
transfers:
  bitstream: { name: bitstream, local_path: null, remote_path: /home/ubuntu/uart_echo_bd_wrapper.bit.bin }
notes: KR260 starter kit on USB-Ethernet gadget.
```

## Testing strategy

No hardware required. Mock Paramiko, pyserial, and `subprocess` for ping.
Unit tests cover:
- board profile loading (valid YAML -> model)
- invalid board profile validation (malformed YAML / bad fields -> `BoardConfigError`)
- command config parsing (commands + dangerous flag)
- session logging (events appended, JSONL round-trip)
- Markdown report generation (sections present, content reflects events)

## Tech stack

Python 3.10+. Textual (TUI), Typer (CLI), pyserial (serial), Paramiko (SSH/SFTP),
Pydantic v2 (validation), PyYAML (profiles), Rich (console output), pytest
(tests). Packaged via `pyproject.toml` with a `bench-buddy` console script.

## Build order (TDD per layer)

config models -> loader/registry -> session logging + reports -> network -> ssh
-> sftp -> serial -> CLI -> TUI.

## Future roadmap (not implemented)

Desktop GUI; MCP server for controlled AI access; real-time plotting from
serial/SSH; board-specific workflow templates; Vivado/Vitis artifact detection;
Jupyter/PYNQ helpers; register map viewer; waveform/log parser; session replay
timeline; encrypted credential storage.
