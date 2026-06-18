# Bench Buddy v0.2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add three feature areas on top of the MVP — an upload-only bitstream/artifact workflow, board profile management (scaffold/guided/validate), and TUI feature parity (upload modal + live serial pane) — all sharing a wired-in transfer-targets foundation.

**Architecture:** Keep the UI-agnostic core. New pure modules (`artifacts`, `scaffold`) are fully unit-tested; the runner gains transfer-target resolution; CLI and TUI stay thin wrappers. No new heavy dependencies, no hardware in tests.

**Tech Stack:** Python 3.10+, Pydantic v2, PyYAML, Paramiko, pyserial, Typer, Textual, Rich, pytest.

## Global Constraints

- Python 3.10+ (no 3.11+-only syntax).
- Never store plaintext passwords. SSH auth order unchanged: agent → keys → in-memory password.
- The artifact workflow is **upload-only** — it never executes a remote load/program command.
- No cloud sync, no accounts, no database, no plugin system. Do not overengineer.
- Pydantic v2 API. Command is `bb` (alias of `bench-buddy`).
- Tests must not require hardware: mock Paramiko/SFTP, pyserial, and ping; use temp dirs for filesystem.
- Use TDD: failing test → see it fail → minimal implementation → see it pass → commit.
- Run tests with `.venv/Scripts/python.exe -m pytest` (Windows venv already set up).

---

## File Structure

```
bench_buddy/config/models.py         + artifacts_dir field on BoardProfile
bench_buddy/config/scaffold.py       NEW  scaffold_yaml()
bench_buddy/connections/artifacts.py NEW  ArtifactInfo, find_artifacts()
bench_buddy/workflows/runner.py      + resolve_transfer(), do_upload(target=...)
bench_buddy/cli.py                   + artifacts/validate/add-board commands; upload --target
bench_buddy/tui.py                   + UploadModal, SerialScreen, actions, transfer_choices()
tests/test_artifacts.py              NEW
tests/test_scaffold.py               NEW
tests/test_runner_transfers.py       NEW
tests/test_cli.py                    + new-command tests
tests/test_tui.py                    + modal/serial-screen tests
boards/kria_kr260.yaml               + artifacts_dir example
README.md                            + v0.2 docs
```

---

## Task 1: Transfer-targets foundation (model field + runner wiring)

**Files:**
- Modify: `bench_buddy/config/models.py` (add `artifacts_dir`)
- Modify: `bench_buddy/workflows/runner.py` (add `resolve_transfer`, extend `do_upload`)
- Test: `tests/test_runner_transfers.py`

**Interfaces:**
- Consumes: `BoardProfile.transfers: dict[str, TransferTarget]`, existing `Runner.do_upload(local_path, remote_path, host=None, password=None, sftp_factory=None)`.
- Produces:
  - `BoardProfile.artifacts_dir: Optional[str] = None`
  - `Runner.resolve_transfer(name: str) -> TransferTarget` (raises `KeyError` if absent)
  - `Runner.do_upload(local_path, remote_path=None, host=None, password=None, sftp_factory=None, target=None)` — when `target` (a `TransferTarget`) is provided and `remote_path` is None, the remote path is `target.remote_path`. At least one of `remote_path`/`target` must yield a remote path, else record an error and return None.

- [ ] **Step 1: Write the failing tests**

`tests/test_runner_transfers.py`:
```python
from datetime import datetime
from pathlib import Path

import pytest

from bench_buddy.config.models import BoardProfile, TransferTarget
from bench_buddy.logging.session import SessionLog
from bench_buddy.state.app_state import AppState
from bench_buddy.workflows.runner import Runner


class _FakeStat:
    def __init__(self, size): self.st_size = size


class _FakeSFTP:
    def __init__(self, size=10):
        self.size = size
        self.put_calls = []
    def put(self, local, remote): self.put_calls.append((local, remote))
    def stat(self, remote): return _FakeStat(self.size)
    def close(self): pass


class _FakeSSH:
    def __init__(self, *a, **k): pass
    def open_sftp(self): return _FakeSFTP()
    def close(self): pass


def _runner(tmp_path):
    board = BoardProfile(
        name="B", board_id="b", board_type="t", username="u",
        known_ips=["10.0.0.1"],
        transfers={"bitstream": TransferTarget(name="bitstream", remote_path="/home/u/x.bin")},
    )
    session = SessionLog("b", now=lambda: datetime(2026, 6, 18, 10, 0, 0))
    state = AppState(tmp_path / "s.json")
    return Runner(board, session, state, ssh_factory=lambda **k: _FakeSSH()), session


def test_resolve_transfer_found(tmp_path):
    runner, _ = _runner(tmp_path)
    t = runner.resolve_transfer("bitstream")
    assert t.remote_path == "/home/u/x.bin"


def test_resolve_transfer_missing_raises(tmp_path):
    runner, _ = _runner(tmp_path)
    with pytest.raises(KeyError):
        runner.resolve_transfer("nope")


def test_do_upload_with_target_uses_remote_path(tmp_path):
    local = tmp_path / "f.bin"
    local.write_bytes(b"0123456789")
    runner, session = _runner(tmp_path)
    target = runner.resolve_transfer("bitstream")
    res = runner.do_upload(str(local), target=target)
    assert res.remote_path == "/home/u/x.bin"
    assert res.verified is True
    assert any(e.action == "upload" for e in session.events)


def test_do_upload_no_remote_records_error(tmp_path):
    local = tmp_path / "f.bin"
    local.write_bytes(b"x")
    runner, session = _runner(tmp_path)
    res = runner.do_upload(str(local))
    assert res is None
    assert any(e.action == "upload" and e.error for e in session.events)


def test_artifacts_dir_defaults_none():
    b = BoardProfile(name="B", board_id="b", board_type="t", username="u")
    assert b.artifacts_dir is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_runner_transfers.py -v`
Expected: FAIL (`resolve_transfer` missing; `do_upload` has no `target`).

- [ ] **Step 3: Implement field + runner changes**

In `bench_buddy/config/models.py`, add to `BoardProfile` (after `notes` or near other optionals):
```python
    artifacts_dir: Optional[str] = None
```
(Confirm `Optional` is imported — it already is in the MVP file.)

In `bench_buddy/workflows/runner.py`, add the import for `TransferTarget`:
```python
from bench_buddy.config.models import BoardProfile, Command, TransferTarget
```
Add the resolver method to `Runner`:
```python
    def resolve_transfer(self, name: str) -> TransferTarget:
        return self.board.transfers[name]
```
Change the `do_upload` signature and remote-path resolution. Replace the existing
`do_upload` method header and the first lines up to host resolution with:
```python
    def do_upload(
        self,
        local_path: str,
        remote_path: Optional[str] = None,
        host: Optional[str] = None,
        password: Optional[str] = None,
        sftp_factory: Optional[Callable[..., object]] = None,
        target: Optional[TransferTarget] = None,
    ) -> Optional[TransferResult]:
        if remote_path is None and target is not None:
            remote_path = target.remote_path
        if remote_path is None:
            self.session.record("upload", error="no remote path (pass remote_path or target)")
            return None
        host_target = self.resolve_host(host)
        if host_target is None:
            self.session.record("upload", target=remote_path, error="no host available")
            return None
```
Then keep the remainder of the method, but rename the local variable used for the
SSH host so it does not clash: the existing body used `target` for the host string.
Update those references to `host_target`. The full method body after the header
above is:
```python
        client = self._ssh_factory(
            host=host_target, username=self.board.username, port=self.board.ssh_port, password=password,
        )
        try:
            sftp = sftp_factory(client) if sftp_factory else client.open_sftp()
            result = upload(sftp, local_path, remote_path)
        except FileNotFoundError as exc:
            self.session.record("upload", target=remote_path, error=f"local not found: {exc}")
            return None
        except Exception as exc:  # noqa: BLE001
            self.session.record("upload", target=remote_path, error=str(exc))
            return None
        finally:
            client.close()
        self.session.record(
            "upload",
            target=f"{host_target}:{remote_path}",
            result=f"{'verified' if result.verified else 'UNVERIFIED'} {result.size_bytes} bytes",
            error="" if result.verified else "remote file not found after upload",
        )
        return result
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_runner_transfers.py tests/test_runner_upload.py -v`
Expected: PASS (5 new + 2 existing upload tests still green).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/config/models.py bench_buddy/workflows/runner.py tests/test_runner_transfers.py
git commit -m "feat: wire transfer targets into uploads and add artifacts_dir field"
```

---

## Task 2: Artifact detection module

**Files:**
- Create: `bench_buddy/connections/artifacts.py`
- Test: `tests/test_artifacts.py`

**Interfaces:**
- Produces:
  - `class ArtifactInfo(BaseModel)`: `path: str`, `size_bytes: int`, `mtime: float`
  - `find_artifacts(root, patterns=(".bit", ".bit.bin", ".xsa")) -> list[ArtifactInfo]` — recursive, case-insensitive suffix match, sorted newest-first (largest `mtime` first). Missing/non-dir root → `[]`.

- [ ] **Step 1: Write the failing tests**

`tests/test_artifacts.py`:
```python
import os
from pathlib import Path

from bench_buddy.connections.artifacts import find_artifacts, ArtifactInfo


def _touch(p: Path, data=b"x", mtime=None):
    p.write_bytes(data)
    if mtime is not None:
        os.utime(p, (mtime, mtime))


def test_finds_known_suffixes(tmp_path: Path):
    _touch(tmp_path / "a.bit")
    _touch(tmp_path / "b.xsa")
    _touch(tmp_path / "c.bit.bin")
    _touch(tmp_path / "ignore.txt")
    found = {Path(a.path).name for a in find_artifacts(tmp_path)}
    assert found == {"a.bit", "b.xsa", "c.bit.bin"}


def test_case_insensitive(tmp_path: Path):
    _touch(tmp_path / "DESIGN.BIT")
    found = {Path(a.path).name for a in find_artifacts(tmp_path)}
    assert "DESIGN.BIT" in found


def test_recursive(tmp_path: Path):
    sub = tmp_path / "build" / "out"
    sub.mkdir(parents=True)
    _touch(sub / "top.bit")
    found = {Path(a.path).name for a in find_artifacts(tmp_path)}
    assert "top.bit" in found


def test_sorted_newest_first(tmp_path: Path):
    _touch(tmp_path / "old.bit", mtime=1000)
    _touch(tmp_path / "new.bit", mtime=2000)
    names = [Path(a.path).name for a in find_artifacts(tmp_path)]
    assert names[0] == "new.bit"


def test_size_reported(tmp_path: Path):
    _touch(tmp_path / "a.bit", data=b"12345")
    res = find_artifacts(tmp_path)
    assert res[0].size_bytes == 5
    assert isinstance(res[0], ArtifactInfo)


def test_missing_root_returns_empty(tmp_path: Path):
    assert find_artifacts(tmp_path / "nope") == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_artifacts.py -v`
Expected: FAIL (no artifacts module).

- [ ] **Step 3: Implement the module**

`bench_buddy/connections/artifacts.py`:
```python
from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel


class ArtifactInfo(BaseModel):
    path: str
    size_bytes: int
    mtime: float


def find_artifacts(
    root: str | Path,
    patterns: tuple[str, ...] = (".bit", ".bit.bin", ".xsa"),
) -> list[ArtifactInfo]:
    root = Path(root)
    if not root.is_dir():
        return []
    lowered = tuple(p.lower() for p in patterns)
    out: list[ArtifactInfo] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        name = path.name.lower()
        if name.endswith(lowered):
            st = path.stat()
            out.append(ArtifactInfo(path=str(path), size_bytes=st.st_size, mtime=st.st_mtime))
    out.sort(key=lambda a: a.mtime, reverse=True)
    return out
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_artifacts.py -v`
Expected: PASS (6 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/connections/artifacts.py tests/test_artifacts.py
git commit -m "feat: add FPGA build-artifact detection"
```

---

## Task 3: Profile scaffold module

**Files:**
- Create: `bench_buddy/config/scaffold.py`
- Test: `tests/test_scaffold.py`

**Interfaces:**
- Consumes: `load_board` (for the round-trip test only).
- Produces: `scaffold_yaml(board_id, name="", board_type="", username="", known_ips=None, ssh_port=22, serial_baud=115200) -> str`. The result, once required fields are non-empty, parses and validates via `load_board`.

- [ ] **Step 1: Write the failing tests**

`tests/test_scaffold.py`:
```python
from pathlib import Path

from bench_buddy.config.scaffold import scaffold_yaml
from bench_buddy.config.loader import load_board


def test_scaffold_contains_required_fields():
    text = scaffold_yaml("kria_kr260", name="Kria KR260", board_type="fpga-soc", username="ubuntu")
    assert "board_id: kria_kr260" in text
    assert "name: Kria KR260" in text
    assert "username: ubuntu" in text


def test_scaffold_has_commented_sections():
    text = scaffold_yaml("b", name="B", board_type="t", username="u")
    assert "# commands:" in text
    assert "# transfers:" in text
    assert "# artifacts_dir:" in text


def test_scaffold_round_trips(tmp_path: Path):
    text = scaffold_yaml(
        "b", name="B", board_type="t", username="u",
        known_ips=["10.0.0.1", "10.0.0.2"], ssh_port=22, serial_baud=115200,
    )
    f = tmp_path / "b.yaml"
    f.write_text(text)
    board = load_board(f)
    assert board.board_id == "b"
    assert board.known_ips == ["10.0.0.1", "10.0.0.2"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_scaffold.py -v`
Expected: FAIL (no scaffold module).

- [ ] **Step 3: Implement the module**

`bench_buddy/config/scaffold.py`:
```python
from __future__ import annotations


def scaffold_yaml(
    board_id: str,
    name: str = "",
    board_type: str = "",
    username: str = "",
    known_ips: list[str] | None = None,
    ssh_port: int = 22,
    serial_baud: int = 115200,
) -> str:
    ips = known_ips or []
    ip_lines = "\n".join(f"  - {ip}" for ip in ips) if ips else "  - 192.168.1.10"
    return f"""\
name: {name or board_id}
board_id: {board_id}
board_type: {board_type or "embedded-linux"}
username: {username or "user"}
known_ips:
{ip_lines}
ssh_port: {ssh_port}
serial_baud: {serial_baud}
preferred_serial_ports: []
remote_paths:
  home: /home/{username or "user"}

# artifacts_dir: C:/path/to/build/outputs   # where .bit/.bit.bin/.xsa live

# commands:
#   check_network:
#     description: Show network interfaces
#     command: ip -br addr
#     dangerous: false
#   reboot:
#     description: Reboot the board
#     command: sudo reboot
#     dangerous: true

# transfers:
#   bitstream:
#     name: bitstream
#     local_path: null
#     remote_path: /home/{username or "user"}/design.bit.bin

notes: ""
"""
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_scaffold.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/config/scaffold.py tests/test_scaffold.py
git commit -m "feat: add board profile scaffold generator"
```

---

## Task 4: CLI — `upload --target`, `artifacts`, `validate`, `add-board`

**Files:**
- Modify: `bench_buddy/cli.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `find_artifacts`, `scaffold_yaml`, `Runner.resolve_transfer`, `Runner.do_upload(target=...)`, `BoardRegistry`, `load_board`, `BoardConfigError`.
- Produces new Typer commands: `artifacts`, `validate`, `add-board`; and a `--target` option on `upload`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_cli.py`:
```python
def test_upload_with_target(tmp_path, monkeypatch):
    boards = tmp_path / "boards"
    boards.mkdir()
    (boards / "a.yaml").write_text(
        "name: Alpha\nboard_id: a\nboard_type: t\nusername: u\n"
        "known_ips: [10.0.0.1]\n"
        "transfers:\n  bit: { name: bit, remote_path: /home/u/x.bin }\n"
    )
    _set_root_for_tests(tmp_path)
    import bench_buddy.workflows.runner as runner_mod

    class _FakeStat:
        def __init__(self, s): self.st_size = s
    class _FakeSFTP:
        def put(self, l, r): pass
        def stat(self, r): return _FakeStat(7)
        def close(self): pass
    class _FakeSSH:
        def __init__(self, *a, **k): pass
        def open_sftp(self): return _FakeSFTP()
        def close(self): pass
    monkeypatch.setattr(runner_mod, "SSHClient", _FakeSSH)

    local = tmp_path / "f.bin"
    local.write_bytes(b"1234567")
    result = runner.invoke(app, ["upload", "a", str(local), "--target", "bit"])
    assert result.exit_code == 0
    assert "/home/u/x.bin" in result.stdout


def test_artifacts_lists(tmp_path):
    _setup(tmp_path)
    art = tmp_path / "art"
    art.mkdir()
    (art / "top.bit").write_bytes(b"xx")
    result = runner.invoke(app, ["artifacts", "a", str(art)])
    assert result.exit_code == 0
    assert "top.bit" in result.stdout


def test_validate_ok(tmp_path):
    _setup(tmp_path)
    result = runner.invoke(app, ["validate"])
    assert result.exit_code == 0
    assert "OK" in result.stdout


def test_validate_reports_bad(tmp_path):
    _setup(tmp_path)
    (tmp_path / "boards" / "bad.yaml").write_text(
        "name: x\nboard_id: x\nboard_type: x\nusername: u\nssh_port: 99999\n"
    )
    result = runner.invoke(app, ["validate"])
    assert result.exit_code == 1


def test_add_board_template_writes_valid_file(tmp_path):
    _setup(tmp_path)
    result = runner.invoke(app, ["add-board", "newpi", "--template"])
    assert result.exit_code == 0
    f = tmp_path / "boards" / "newpi.yaml"
    assert f.exists()
    from bench_buddy.config.loader import load_board
    assert load_board(f).board_id == "newpi"


def test_add_board_refuses_overwrite(tmp_path):
    _setup(tmp_path)
    result = runner.invoke(app, ["add-board", "a", "--template"])  # 'a' already exists
    assert result.exit_code == 1
    assert "exists" in result.stdout.lower()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_cli.py -v`
Expected: FAIL (new commands/options missing).

- [ ] **Step 3: Implement CLI additions**

Add imports near the top of `bench_buddy/cli.py`:
```python
from bench_buddy.connections.artifacts import find_artifacts
from bench_buddy.config.loader import load_board
from bench_buddy.config.models import BoardConfigError
from bench_buddy.config.scaffold import scaffold_yaml
```

Replace the existing `upload` command with a `--target`-aware version:
```python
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
```

Add the new commands (anywhere among the command defs, e.g. before `def tui`):
```python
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
        from datetime import datetime as _dt
        table.add_row(str(i), Path(a.path).name, f"{a.size_bytes}", _dt.fromtimestamp(a.mtime).isoformat(timespec="seconds"))
    console.print(table)
    if target is None:
        return
    if index < 0 or index >= len(found):
        console.print(f"[red]--index {index} out of range (0..{len(found) - 1}).[/red]")
        raise typer.Exit(code=1)
    runner = Runner(board, ctx.new_session(board_id), ctx.state())
    try:
        tgt = runner.resolve_transfer(target)
    except KeyError:
        console.print(f"[red]Unknown transfer target:[/red] {target}")
        raise typer.Exit(code=1)
    chosen = found[index]
    console.print(f"Uploading [bold]{Path(chosen.path).name}[/bold] -> {tgt.remote_path}")
    res = runner.do_upload(chosen.path, target=tgt)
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
```

Note: keep the existing `_get_board`, `_ctx`, and `Path` import (already present). `Table` is already imported.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_cli.py -v`
Expected: PASS (existing CLI tests + 6 new).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/cli.py tests/test_cli.py
git commit -m "feat: add artifacts, validate, add-board commands and upload --target"
```

---

## Task 5: TUI — transfer_choices helper + Upload modal

**Files:**
- Modify: `bench_buddy/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `Runner.do_upload(target=...)`, `BoardProfile.transfers`.
- Produces:
  - `transfer_choices(board) -> list[tuple[str, str]]` — `(name, remote_path)` per transfer.
  - `UploadModal(ModalScreen)` with `#local-input`, `#remote-input` Inputs and a transfers ListView; submitting calls back with `(local, remote)`.
  - A new `("upload", "Upload")` entry in `ACTIONS`; pressing it pushes `UploadModal` and on result runs `do_upload`, logging the outcome.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_tui.py`:
```python
from bench_buddy.tui import transfer_choices


def test_transfer_choices(tmp_path):
    boards = tmp_path / "boards"
    boards.mkdir()
    (boards / "a.yaml").write_text(
        "name: A\nboard_id: a\nboard_type: t\nusername: u\n"
        "transfers:\n  bit: { name: bit, remote_path: /home/u/x.bin }\n"
    )
    from bench_buddy.context import AppContext
    board = AppContext(tmp_path).registry().get("a")
    assert transfer_choices(board) == [("bit", "/home/u/x.bin")]


def test_upload_action_in_labels(tmp_path):
    ctx = _ctx(tmp_path)
    app = BenchBuddyApp(ctx)
    assert "Upload" in app.action_labels()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_tui.py -v`
Expected: FAIL (`transfer_choices` missing; "Upload" not in labels).

- [ ] **Step 3: Implement helper, modal, and action**

In `bench_buddy/tui.py`, add the import for `Input`:
```python
from textual.widgets import Button, Footer, Header, Input, Label, ListItem, ListView, Log, Static
```
Add the pure helper near `board_detail_text`:
```python
def transfer_choices(board: BoardProfile) -> list[tuple[str, str]]:
    return [(name, t.remote_path) for name, t in board.transfers.items()]
```
Add `("upload", "Upload")` to `ACTIONS` (after `("ports", ...)`):
```python
ACTIONS = [
    ("ping", "Ping IPs"),
    ("ssh_test", "Test SSH"),
    ("ports", "Detect Ports"),
    ("upload", "Upload"),
    ("report", "Gen Report"),
]
```
Add the modal class (after `ConfirmModal`):
```python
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
```
In `on_button_pressed` of `BenchBuddyApp`, add an `upload` branch (inside the
`key == ...` chain, before the `report` branch):
```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_tui.py -v`
Expected: PASS (existing TUI tests + 2 new).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/tui.py tests/test_tui.py
git commit -m "feat: add TUI upload modal with saved transfer targets"
```

---

## Task 6: TUI — live serial screen (read + send)

**Files:**
- Modify: `bench_buddy/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `SerialSession` (existing), board `serial_baud` and `preferred_serial_ports`.
- Produces:
  - `SerialScreen(Screen)` constructed with `(board, log_dir, now=..., serial_factory=...)`; opens a session, streams `incoming` into a `Log`, sends typed lines, closes on Esc.
  - A `("serial", "Serial")` entry in `ACTIONS`; pressing it pushes the screen (using `serial.Serial` by default).

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_tui.py`:
```python
import asyncio


class _FakeSerialPort:
    def __init__(self, *a, **k):
        self._lines = [b"hello board\n"]
    def readline(self):
        if self._lines:
            return self._lines.pop(0)
        return b""
    def write(self, data): pass
    def close(self): pass


def test_serial_action_in_labels(tmp_path):
    ctx = _ctx(tmp_path)
    app = BenchBuddyApp(ctx)
    assert "Serial" in app.action_labels()


async def test_serial_screen_streams(tmp_path):
    from bench_buddy.tui import SerialScreen
    ctx = _ctx(tmp_path)
    board = ctx.registry().get("a")
    app = BenchBuddyApp(ctx)
    async with app.run_test() as pilot:
        screen = SerialScreen(
            board, ctx.logs_dir, port="COM_TEST",
            serial_factory=_FakeSerialPort,
        )
        await app.push_screen(screen)
        await pilot.pause()
        # Give the reader thread + drain interval a moment.
        for _ in range(20):
            await pilot.pause(0.05)
            text = screen.query_one("#serial-log").lines
            if any("hello board" in str(line) for line in text):
                break
        screen.close_session()
        joined = "\n".join(str(l) for l in screen.query_one("#serial-log").lines)
        assert "hello board" in joined
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/Scripts/python.exe -m pytest tests/test_tui.py -v`
Expected: FAIL (`SerialScreen` missing; "Serial" not in labels).

- [ ] **Step 3: Implement the serial screen and action**

In `bench_buddy/tui.py`, add imports:
```python
from datetime import datetime
from textual.screen import ModalScreen, Screen
from bench_buddy.connections.serial_conn import SerialSession, list_ports
```
(`list_ports` is already imported; ensure `Screen` and `datetime` and `SerialSession` are added. Avoid duplicate imports.)

Add `("serial", "Serial")` to `ACTIONS` (after `("upload", "Upload")`).

Add the screen class:
```python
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
```

Add a `serial` branch to `BenchBuddyApp.on_button_pressed` (before `report`):
```python
        elif key == "serial":
            self.push_screen(SerialScreen(self.selected, self.context.logs_dir))
            return
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_tui.py -v`
Expected: PASS (existing + 2 new). If the streaming assertion is flaky on a slow
machine, increase the retry loop count — the drain interval is 0.1s.

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/tui.py tests/test_tui.py
git commit -m "feat: add live serial pane (read + send) to the TUI"
```

---

## Task 7: Docs, example profile, and full verification

**Files:**
- Modify: `README.md`, `boards/kria_kr260.yaml`
- Test: full suite

- [ ] **Step 1: Add an `artifacts_dir` example to the Kria profile**

In `boards/kria_kr260.yaml`, add under the top-level fields (e.g. after `serial_baud`):
```yaml
# artifacts_dir: C:/Users/jacob/vivado_project/project.runs/impl_1
```
(Commented so it does not force a path that may not exist.)

- [ ] **Step 2: Update the README**

Add to the CLI command list and add short sections:
- `bb artifacts <board_id> [DIR] [--target NAME] [--index K]` — list/upload build artifacts.
- `bb validate [board_id]` — validate profiles.
- `bb add-board <board_id> [--template] [--force]` — create a profile (guided or scaffold).
- `bb upload ... --target <name>` — upload to a saved destination.
- Note the new TUI **Upload** and **Serial** actions (live serial pane with send).
- Mention the optional `artifacts_dir` profile field and the `transfers:` block now being used by uploads.

- [ ] **Step 3: Run the full suite**

Run: `.venv/Scripts/python.exe -m pytest -q`
Expected: PASS (all MVP + v0.2 tests).

- [ ] **Step 4: Smoke-test new CLI commands**

Run:
```bash
.venv/Scripts/bb.exe validate
.venv/Scripts/bb.exe add-board smoketest --template
.venv/Scripts/bb.exe artifacts kria_kr260 .
```
Expected: validate prints OK for all shipped boards; add-board writes `boards/smoketest.yaml`; artifacts prints "No artifacts found" or a table. Then delete the smoke file:
```bash
rm boards/smoketest.yaml
```

- [ ] **Step 5: Commit**

```bash
git add README.md boards/kria_kr260.yaml
git commit -m "docs: document v0.2 commands, artifacts_dir, and TUI parity"
```

---

## Self-Review

**Spec coverage:**
- Shared transfer foundation (`artifacts_dir` field, `resolve_transfer`, `do_upload(target=...)`) → Task 1.
- Artifact detection (`find_artifacts`, `.bit.bin` matching, newest-first) → Task 2.
- Profile scaffold generator → Task 3.
- CLI `artifacts` (list + `--target` upload + `--index`), `upload --target`, `validate`, `add-board` (guided + `--template` + `--force`) → Task 4.
- TUI upload modal with transfer targets → Task 5.
- TUI live serial pane (read + send, injectable factory) → Task 6.
- Docs + example `artifacts_dir` + full verification → Task 7.

**Placeholder scan:** No TBD/TODO; every code step contains complete code.

**Type consistency:** `find_artifacts(root, patterns) -> list[ArtifactInfo]`,
`scaffold_yaml(board_id, name, board_type, username, known_ips, ssh_port, serial_baud) -> str`,
`Runner.resolve_transfer(name) -> TransferTarget`,
`Runner.do_upload(local_path, remote_path=None, host=None, password=None, sftp_factory=None, target=None)`,
`transfer_choices(board) -> list[tuple[str,str]]`,
`SerialScreen(board, log_dir, port=None, serial_factory=None, now=datetime.now)` —
names/signatures consistent across Tasks 1–7.

**Note on `do_upload` host-variable rename:** Task 1 renames the internal SSH host
variable from `target` to `host_target` so the new `target: TransferTarget` parameter
does not collide. The existing `tests/test_runner_upload.py` (no `target` kwarg) must
still pass after the change — Task 1 Step 4 runs it explicitly.
