# Bench Buddy

A local, terminal-based developer/hardware bring-up tool for FPGA and embedded
Linux dev boards — Kria KR260, PYNQ-Z2, Raspberry Pi, and friends.

Bench Buddy reduces the friction of board bring-up: finding serial ports,
checking IPs, testing SSH, transferring files, running common commands, and
saving useful logs and debug reports. It is a single-user local tool — **no
cloud, no accounts, no database**.

It ships with both a **Textual TUI** (primary interface) and a **Typer CLI**
(for quick workflows). Both call the same core logic, so behavior is identical.

---

## Features

- **Board profiles** in `boards/*.yaml`, validated with Pydantic.
- **Network checks**: ping each known IP, track which IP last worked.
- **SSH command runner** (Paramiko): runs saved commands, shows stdout/stderr,
  confirms dangerous commands. Key/agent auth preferred; passwords are never
  stored.
- **SFTP upload** with post-transfer verification and file size.
- **Serial**: detect ports, open a timestamped logging session, send lines.
- **Session logging**: every action recorded; export a Markdown debug report.

---

## Installation

Requires **Python 3.10+**.

```bash
# from the project root
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

python -m pip install -e ".[dev]"
```

This installs the console script and all dependencies (Textual, Typer,
Paramiko, pyserial, Pydantic, PyYAML, Rich).

The command is available as **`bb`** (short) or **`bench-buddy`** (long) — they
are identical. Examples below use `bb`.

### Running `bb` from any directory

By default `bb` reads `boards/`, `logs/`, and its state from the **current
directory**. Set the `BENCH_BUDDY_HOME` environment variable to pin those to your
project so `bb` works anywhere:

```powershell
$env:BENCH_BUDDY_HOME = 'C:\Users\you\bench-buddy'
```

To make `bb` available in every PowerShell session without activating the venv,
add a function to your PowerShell profile (`$PROFILE`):

```powershell
function bb {
    $env:BENCH_BUDDY_HOME = 'C:\Users\you\bench-buddy'
    & 'C:\Users\you\bench-buddy\.venv\Scripts\bb.exe' @args
}
```

Open a new terminal (or run `. $PROFILE`) and `bb` works from anywhere. An
explicit location always wins over the env var; with neither set, `bb` falls
back to the current directory.

#### Git Bash

Add a function to `~/.bashrc` (and source it from `~/.bash_profile` so login
shells pick it up):

```bash
bb() {
    export BENCH_BUDDY_HOME="C:/Users/you/bench-buddy"
    local exe="/c/Users/you/bench-buddy/.venv/Scripts/bb.exe"
    # The TUI needs a real Windows console; standalone Git Bash (mintty) lacks one,
    # so wrap the TUI with winpty there. VS Code / Windows Terminal run it directly.
    if { [ "$#" -eq 0 ] || [ "$1" = "tui" ]; } && [ "$TERM_PROGRAM" = "mintty" ] && command -v winpty >/dev/null 2>&1; then
        winpty "$exe" "$@"
    else
        "$exe" "$@"
    fi
}
```

CLI commands (`bb boards`, `bb ping ...`) work in any Git Bash terminal. For the
**TUI** specifically: it runs directly in the VS Code integrated terminal and
Windows Terminal; in the standalone Git Bash window (mintty) the function above
auto-wraps it with `winpty` (or run `winpty bb tui` yourself).

---

## Running the TUI

```bash
bb           # no args -> launches the TUI
bb tui       # explicit
```

Layout:

- **Left**: saved board list (select a board).
- **Main**: selected board details + a list of saved commands (select one to
  run it; dangerous commands prompt for confirmation).
- **Action buttons**: Ping IPs, Test SSH, Detect Ports, Upload, Serial, Gen Report.
- **Bottom**: status log with recent output, errors, and progress.

**Upload** opens a dialog with local/remote path fields; selecting one of the
board's saved transfer targets fills in the remote path. **Serial** opens a live
pane that streams timestamped incoming lines and lets you type a line to send
(Esc closes it). Press `q` to quit the app.

---

## CLI commands

```bash
bb boards                         # list board profiles
bb validate [board_id]            # validate one or all profiles
bb add-board <board_id> [--template] [--force]   # create a profile (guided or scaffold)
bb ping <board_id>                # ping a board's known IPs
bb ssh-test <board_id>            # test SSH connectivity
bb run <board_id> <command_name>  # run a saved command (--yes for dangerous)
bb ports                          # list detected serial ports
bb upload <board_id> <local> [remote] [--target NAME]   # SFTP upload + verify
bb artifacts <board_id> [DIR] [--target NAME] [--index K]  # list/upload build artifacts
bb serial <board_id> [--port P] [--baud B] [--seconds N]  # serial logging
bb report <board_id>              # run quick checks, print Markdown report
bb tui                            # launch the TUI
```

Examples:

```bash
bb ping kria_kr260
bb run kria_kr260 check_network
bb upload kria_kr260 ./uart_echo_bd_wrapper.bit.bin /home/ubuntu/uart_echo_bd_wrapper.bit.bin
bb serial kria_kr260 --port COM3 --seconds 30
```

---

## Creating a board profile

Drop a YAML file in `boards/`. The filename is up to you; the `board_id` is the
identifier used on the command line. Minimum required fields are `name`,
`board_id`, `board_type`, and `username`.

```yaml
name: Kria KR260
board_id: kria_kr260
board_type: fpga-soc
username: ubuntu
known_ips:
  - 192.168.137.2
  - 192.168.50.2
ssh_port: 22
serial_baud: 115200
preferred_serial_ports:
  - COM3
  - /dev/ttyUSB1
remote_paths:
  home: /home/ubuntu
commands:
  check_network:
    description: Show network interfaces
    command: ip -br addr
    dangerous: false
  reboot:
    description: Reboot the board
    command: sudo reboot
    dangerous: true        # requires confirmation before running
transfers:
  bitstream:
    name: bitstream
    local_path: null
    remote_path: /home/ubuntu/uart_echo_bd_wrapper.bit.bin
notes: Free-form notes about this board.
```

Invalid profiles are skipped with a clear message rather than crashing the app;
`bb boards` lists which files were skipped and why.

You don't have to hand-write YAML. To scaffold a new profile:

```bash
bb add-board mypi                 # guided prompts (name, IPs, user, port, baud)
bb add-board mypi --template      # write a commented starter file to fill in
bb validate                       # check every profile; non-zero exit if any invalid
bb validate mypi                  # check just one
```

`add-board` refuses to overwrite an existing profile unless you pass `--force`,
and validates the result after writing.

### Transfer targets and `artifacts_dir`

A profile's `transfers:` block names reusable upload destinations, and the
optional `artifacts_dir` points at where local build outputs land:

```yaml
artifacts_dir: C:/Users/you/vivado_project/project.runs/impl_1
transfers:
  bitstream:
    name: bitstream
    local_path: null
    remote_path: /home/ubuntu/design.bit.bin
```

Then `bb upload mypi ./file --target bitstream` uploads to the saved remote
path, and `bb artifacts` (below) can push a detected build artifact to it.

---

## Testing ping / SSH

```bash
bb ping kria_kr260      # reachable / unreachable per IP
bb ssh-test kria_kr260  # SSH OK / failed
```

Bench Buddy distinguishes three states: **unreachable**, **ping-ok**, and
**ssh-ok**. The last IP that responds is remembered per board in
`.bench_buddy_state.json` (project-local) and tried first next time.

Cross-platform note: ping shells out to the system `ping` with the correct flags
for Windows vs POSIX, so it works without admin privileges or raw sockets.

---

## Uploading files

```bash
bb upload kria_kr260 C:/path/to/file.bin /home/ubuntu/file.bin
```

The file is uploaded over SFTP, then Bench Buddy `stat`s the remote path to
verify it exists and reports the transferred size. The result is recorded in the
session log. Pass `--target <name>` to use a saved transfer destination instead
of typing the remote path.

### FPGA build artifacts

`bb artifacts` scans for `.bit`, `.bit.bin`, and `.xsa` files (newest first):

```bash
bb artifacts kria_kr260 ./project.runs/impl_1     # list detected artifacts
bb artifacts kria_kr260                            # uses the board's artifacts_dir
bb artifacts kria_kr260 --target bitstream         # upload the newest to a target
bb artifacts kria_kr260 --target bitstream --index 1   # upload a specific one
```

This is **upload-only** — Bench Buddy never programs/loads the bitstream on the
board for you. Load it yourself (e.g. via your board's `fpgautil` flow), or add
that as a saved command if you want it one keystroke away.

---

## Serial logging

```bash
bb ports                          # see available ports
bb serial kria_kr260 --port COM3  # log until Ctrl-C
bb serial kria_kr260 --seconds 30 # log for 30 seconds
```

Incoming lines are timestamped and saved to:

```
logs/<board_id>/<timestamp>_serial.log
```

If `--port` is omitted, the board's first `preferred_serial_ports` entry is
used; if `--baud` is omitted, the board's `serial_baud` is used. This is a
simple read/log session (with optional line sending in code) — not a full
terminal emulator.

---

## Safety notes

- **No plaintext passwords.** Bench Buddy prefers SSH key / agent auth. If a
  password is needed it is requested in-memory at connect time and never written
  to disk, YAML, or app state.
- **Dangerous commands** (`dangerous: true`) require explicit confirmation —
  `--yes` on the CLI or a modal in the TUI. The exact command text is always
  shown before it runs. Commands are never run silently.
- **No cloud sync, no accounts, no database, no plugin system.** Everything is
  local files you can read and version-control.

Session logs are written to `logs/<board_id>/session_<timestamp>.jsonl` and are
git-ignored by default.

---

## Project layout

```
bench_buddy/
  config/      Pydantic models + YAML loader
  boards/      registry that discovers boards/*.yaml
  connections/ network (ping), ssh, sftp, serial
  workflows/   runner: action -> execute -> log -> result
  logging/     session log (JSONL) + Markdown report
  state/       last-good-IP app state
  context.py   shared paths/factories
  cli.py       Typer CLI
  tui.py       Textual TUI
  main.py      entrypoint (default: TUI)
boards/        shipped profiles (kria_kr260, pynq_z2, raspberry_pi)
logs/          per-board serial + session logs (git-ignored)
tests/         pytest suite (no hardware required)
```

## Running the tests

```bash
python -m pytest
```

All network, SSH, SFTP, and serial behavior is mocked — the suite needs no real
hardware.

---

## Future roadmap

Not implemented yet, but on the radar:

- Desktop GUI
- MCP server for controlled AI access
- Real-time plotting from serial/SSH output
- Board-specific workflow templates
- Vivado/Vitis artifact detection
- Jupyter/PYNQ helpers
- Register map viewer
- Waveform/log parser
- Session replay timeline
- Encrypted credential storage
