# Bench Buddy v0.2 — Design Spec

**Date:** 2026-06-18
**Status:** Approved for implementation
**Builds on:** [2026-06-18-bench-buddy-design.md](2026-06-18-bench-buddy-design.md) (MVP)

## What this adds

Three feature areas on top of the MVP, sharing one foundation (wiring the
existing-but-unused `transfers:` block into uploads):

1. **Bitstream / artifact workflow (upload-only):** detect local FPGA build
   artifacts and upload them to a saved destination on the board. No remote
   loading/programming — upload + verify only.
2. **Board profile management:** create profiles via guided prompts or a
   non-interactive scaffold, and validate existing profiles.
3. **TUI feature parity:** add an upload dialog and a live serial pane
   (read + send) to the Textual dashboard.

**Non-goals (unchanged):** no remote command execution in the artifact flow, no
cloud sync, no accounts, no database, no plugin system. Do not overengineer.

## Shared foundation: transfer targets

The MVP `BoardProfile` already models `transfers: dict[str, TransferTarget]`
(`name`, `local_path`, `remote_path`) but nothing consumes it. v0.2 wires it in.

- `BoardProfile` gains one optional field: `artifacts_dir: Optional[str] = None`
  — a local directory where build artifacts are expected.
- `Runner.do_upload` gains an optional `target` path: callers may pass a
  `TransferTarget` (or its name resolved by the runner) so the remote path comes
  from the profile rather than being typed.
  - New helper: `Runner.resolve_transfer(name: str) -> TransferTarget` — raises
    `KeyError` if the named target is absent.

## 1. Bitstream / artifact workflow

### Module: `bench_buddy/connections/artifacts.py` (new, pure)

```python
class ArtifactInfo(BaseModel):
    path: str
    size_bytes: int
    mtime: float          # epoch seconds, for newest-first sorting

def find_artifacts(
    root: str | Path,
    patterns: tuple[str, ...] = (".bit", ".bit.bin", ".xsa"),
) -> list[ArtifactInfo]:
    ...  # recursive scan, returns matches sorted newest-first
```

- Matching is by filename suffix (case-insensitive). `.bit.bin` must match even
  though `.bin`/`.bit` also appear — match on the longest applicable suffix.
- A missing or non-directory `root` returns `[]` (no exception).
- Fully unit-tested against temp directories. No hardware.

### CLI: `bb artifacts <board_id> [DIR]`

- Resolves the scan root: explicit `DIR` arg, else the board's `artifacts_dir`,
  else error with a clear message.
- Default behavior: list detected artifacts in a Rich table — index, filename,
  size, modified time (newest first).
- `--target <name>`: upload an artifact to the named saved transfer target's
  `remote_path`. `--index K` selects which artifact (default: newest = index 0).
  Uses `Runner.do_upload(..., target=...)`; records the transfer in the session
  log and prints verified/size. Listing artifacts is read-only and prints only;
  only the upload path records a session event (via the runner).

### CLI: `bb upload` gains `--target <name>`

- `bb upload <board_id> <local_path> [remote_path] [--target <name>]`
- If `--target` is given, the remote path comes from the target (and
  `remote_path` becomes optional / overrides when both supplied). Without
  `--target`, behavior is unchanged (explicit `remote_path` required).

## 2. Board profile management

### Module: `bench_buddy/config/scaffold.py` (new, pure)

```python
def scaffold_yaml(
    board_id: str,
    name: str = "",
    board_type: str = "",
    username: str = "",
    known_ips: list[str] | None = None,
    ssh_port: int = 22,
    serial_baud: int = 115200,
) -> str:
    ...  # returns a commented starter-YAML string that parses + validates
```

- The generated YAML must load cleanly via `load_board` when required fields are
  filled, and includes commented examples for `commands:`, `transfers:`,
  `preferred_serial_ports:`, `remote_paths:`, `artifacts_dir`, and `notes`.

### CLI: `bb add-board <board_id>`

- Interactive by default: prompts for name, board_type, username, known IPs
  (comma-separated), ssh_port, serial_baud (via `typer.prompt`, with defaults).
- `--template`: skip prompts and write the commented scaffold instead.
- Writes `boards/<board_id>.yaml` under the active boards dir. Refuses to
  overwrite an existing file unless `--force`.
- After writing, loads the file via `load_board`; on validation failure, reports
  the error (the file is still written so the user can fix it) and exits
  non-zero.

### CLI: `bb validate [board_id]`

- No arg: validate every profile in the boards dir; print `OK <id>` per valid
  profile and the error for each invalid file (reusing `BoardRegistry.errors()`
  plus explicit load of each). Exit non-zero if any invalid.
- With `board_id`: validate just that file (by id → filename), printing OK or
  the detailed error.

## 3. TUI feature parity

### Upload modal: `UploadModal(ModalScreen)`

- Inputs: local path, remote path. A saved-transfer-target picker (ListView of
  the board's transfers) prefills the remote path when selected.
- On submit: calls `Runner.do_upload`; writes the verified/size result (or
  error) to the main status log; dismisses.
- Reachable from a new **Upload** action button.

### Live serial screen: `SerialScreen(Screen)`

- Opens a `SerialSession` for the board (port = first preferred port or a prompt;
  baud = board's `serial_baud`), starts the reader thread, and drains
  `session.incoming` into a `Log` widget via a Textual interval timer.
- An `Input` at the bottom sends a line (`session.send_line`) — read + send.
- Esc (or a Close button) stops the interval, closes the session, and pops the
  screen. Logs still land in `logs/<board_id>/<ts>_serial.log`.
- Takes an injectable `serial_factory` (defaulting to `serial.Serial`) so
  headless tests drive it with a fake port.
- Reachable from a new **Serial** action button.

### Helper for testability

- `board_detail_text` and `action_labels` stay pure. New: the action list adds
  `("upload", "Upload")` and `("serial", "Serial")`. A pure helper
  `transfer_choices(board) -> list[tuple[str, str]]` returns `(name, remote_path)`
  pairs for the modal/test.

## Testing strategy

No hardware, no new heavy dependencies. New tests:

- `test_artifacts.py`: suffix matching incl. `.bit.bin`, newest-first ordering,
  empty/missing root, size reporting.
- `test_scaffold.py`: generated YAML parses and validates; required fields
  present; commented sections included.
- `test_runner_transfers.py`: `resolve_transfer` found/missing;
  `do_upload(target=...)` uses the target's remote path.
- `test_cli` additions: `artifacts` list + `--target` upload (injected fake
  SFTP), `upload --target`, `add-board --template` writes a valid file,
  `add-board` refuses overwrite without `--force`, `validate` OK + failure exit
  codes.
- `test_tui` additions: upload modal composes and `transfer_choices` is correct;
  serial screen runs headless with an injected fake serial factory and streams a
  line into its Log.

## File-level change summary

```
bench_buddy/config/models.py       + artifacts_dir field
bench_buddy/config/scaffold.py     NEW  scaffold_yaml()
bench_buddy/connections/artifacts.py NEW  ArtifactInfo, find_artifacts()
bench_buddy/workflows/runner.py    + resolve_transfer(), do_upload(target=...)
bench_buddy/cli.py                 + artifacts, validate, add-board commands; upload --target
bench_buddy/tui.py                 + UploadModal, SerialScreen, Upload/Serial actions, transfer_choices()
tests/test_artifacts.py            NEW
tests/test_scaffold.py             NEW
tests/test_runner_transfers.py     NEW
tests/test_cli.py                  + new-command tests
tests/test_tui.py                  + modal/serial-screen tests
boards/kria_kr260.yaml             + artifacts_dir example (commented or real)
README.md                          + new commands, profile-creation, TUI parity docs
```

## Build order

1. `transfers` foundation: `artifacts_dir` field + `resolve_transfer` +
   `do_upload(target=...)`.
2. `find_artifacts` module.
3. `scaffold_yaml` module.
4. CLI: `upload --target`, `artifacts`, `validate`, `add-board`.
5. TUI: `UploadModal`, `SerialScreen`, new action buttons.
6. README + full test run.
