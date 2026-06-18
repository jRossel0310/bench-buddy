# Bench Buddy MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a local terminal tool (TUI + CLI) for FPGA/embedded board bring-up: board profiles, ping, SSH command runner, SFTP upload, serial detection/logging, session logging, and Markdown reports.

**Architecture:** A UI-agnostic core (`config`, `boards`, `connections`, `workflows`, `logging`, `state`) that both a Typer CLI and a Textual TUI call. Every action flows through `workflows.runner`, which executes the operation, records a `SessionEvent`, and returns a typed result. Network/SSH/SFTP/serial are mocked in tests — no hardware required.

**Tech Stack:** Python 3.10+, Pydantic v2, PyYAML, Paramiko, pyserial, Typer, Textual, Rich, pytest.

## Global Constraints

- Python 3.10+ (target floor; do not use 3.11+-only syntax).
- Never store plaintext passwords anywhere (disk, YAML, state). SSH auth order: agent → keys → in-memory password passed by caller.
- Do not run arbitrary commands silently; always have the command text available to display. `dangerous: true` commands require confirmation before running.
- No cloud sync, no accounts/auth, no database, no plugin system. Do not overengineer.
- Pydantic v2 API (`model_config`, `field_validator`, `model_dump`).
- Package/module name: `bench_buddy`. Console script: `bench-buddy`.
- App state file is project-local: `.bench_buddy_state.json`. Logs under `logs/<board_id>/`.
- Use TDD: write the failing test, see it fail, implement minimally, see it pass, commit.

---

## File Structure

```
pyproject.toml                          packaging + deps + console script
README.md                               docs
.gitignore                              (exists)
boards/kria_kr260.yaml                  shipped profile
boards/pynq_z2.yaml                     shipped profile
boards/raspberry_pi.yaml                shipped profile
bench_buddy/__init__.py                 version
bench_buddy/config/models.py            Pydantic models + BoardConfigError
bench_buddy/config/loader.py            YAML -> BoardProfile
bench_buddy/boards/registry.py          discover/load boards/*.yaml
bench_buddy/logging/session.py          SessionEvent, SessionLog (+ JSONL)
bench_buddy/logging/reports.py          Markdown report generator
bench_buddy/state/app_state.py          AppState (last_good_ip per board)
bench_buddy/connections/network.py      ping()
bench_buddy/connections/ssh.py          SSHClient (Paramiko)
bench_buddy/connections/sftp.py         upload()/verify (Paramiko)
bench_buddy/connections/serial_conn.py  list_ports(), SerialSession
bench_buddy/workflows/runner.py         orchestration + logging glue
bench_buddy/cli.py                      Typer commands
bench_buddy/tui.py                      Textual app
bench_buddy/main.py                     entrypoint (default: TUI)
tests/...                               one test module per layer
```

---

## Task 1: Project scaffold & packaging

**Files:**
- Create: `pyproject.toml`, `bench_buddy/__init__.py`, and empty `__init__.py` for each subpackage (`config`, `boards`, `connections`, `workflows`, `logging`, `state`).
- Create: `tests/__init__.py`, `tests/conftest.py`
- Test: `tests/test_smoke.py`

**Interfaces:**
- Produces: importable `bench_buddy` package (`bench_buddy.__version__`).

- [ ] **Step 1: Write the failing test**

`tests/test_smoke.py`:
```python
def test_package_imports():
    import bench_buddy
    assert bench_buddy.__version__
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/test_smoke.py -v`
Expected: FAIL (ModuleNotFoundError: bench_buddy).

- [ ] **Step 3: Create package files**

`bench_buddy/__init__.py`:
```python
__version__ = "0.1.0"
```

Create empty `bench_buddy/config/__init__.py`, `bench_buddy/boards/__init__.py`, `bench_buddy/connections/__init__.py`, `bench_buddy/workflows/__init__.py`, `bench_buddy/logging/__init__.py`, `bench_buddy/state/__init__.py`, `tests/__init__.py`.

`tests/conftest.py`:
```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
```

`pyproject.toml`:
```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "bench-buddy"
version = "0.1.0"
description = "Local terminal tool for FPGA/embedded board bring-up"
readme = "README.md"
requires-python = ">=3.10"
dependencies = [
    "pydantic>=2.5",
    "pyyaml>=6.0",
    "paramiko>=3.3",
    "pyserial>=3.5",
    "typer>=0.12",
    "textual>=0.60",
    "rich>=13.0",
]

[project.optional-dependencies]
dev = ["pytest>=8.0"]

[project.scripts]
bench-buddy = "bench_buddy.main:app_entry"

[tool.setuptools.packages.find]
include = ["bench_buddy*"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python -m pytest tests/test_smoke.py -v`
Expected: PASS. (If pytest is missing: `python -m pip install pytest pyyaml pydantic`.)

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "chore: scaffold bench_buddy package and packaging"
```

---

## Task 2: Config models (Pydantic)

**Files:**
- Create: `bench_buddy/config/models.py`
- Test: `tests/test_board_profiles.py`

**Interfaces:**
- Produces:
  - `class BoardConfigError(Exception)`
  - `class Command(BaseModel)`: `description: str`, `command: str`, `dangerous: bool = False`
  - `class TransferTarget(BaseModel)`: `name: str`, `local_path: str | None = None`, `remote_path: str`
  - `class BoardProfile(BaseModel)`: `name: str`, `board_id: str`, `board_type: str`, `username: str`, `known_ips: list[str] = []`, `ssh_port: int = 22`, `serial_baud: int = 115200`, `preferred_serial_ports: list[str] = []`, `remote_paths: dict[str, str] = {}`, `commands: dict[str, Command] = {}`, `transfers: dict[str, TransferTarget] = {}`, `notes: str = ""`

- [ ] **Step 1: Write the failing tests**

`tests/test_board_profiles.py`:
```python
import pytest
from pydantic import ValidationError
from bench_buddy.config.models import BoardProfile, Command, TransferTarget


def _valid_kwargs():
    return dict(
        name="Kria KR260",
        board_id="kria_kr260",
        board_type="fpga-soc",
        username="ubuntu",
        known_ips=["192.168.137.2", "192.168.50.2"],
        ssh_port=22,
        serial_baud=115200,
        commands={
            "check_network": {"description": "net", "command": "ip -br addr"},
            "reboot": {"description": "reboot", "command": "sudo reboot", "dangerous": True},
        },
    )


def test_valid_profile_parses():
    p = BoardProfile(**_valid_kwargs())
    assert p.board_id == "kria_kr260"
    assert p.ssh_port == 22
    assert p.serial_baud == 115200
    assert p.commands["reboot"].dangerous is True
    assert p.commands["check_network"].dangerous is False


def test_defaults_applied():
    p = BoardProfile(name="b", board_id="b", board_type="t", username="u")
    assert p.ssh_port == 22
    assert p.serial_baud == 115200
    assert p.known_ips == []
    assert p.notes == ""


def test_bad_port_rejected():
    kw = _valid_kwargs()
    kw["ssh_port"] = 70000
    with pytest.raises(ValidationError):
        BoardProfile(**kw)


def test_bad_baud_rejected():
    kw = _valid_kwargs()
    kw["serial_baud"] = 0
    with pytest.raises(ValidationError):
        BoardProfile(**kw)


def test_empty_board_id_rejected():
    kw = _valid_kwargs()
    kw["board_id"] = ""
    with pytest.raises(ValidationError):
        BoardProfile(**kw)


def test_transfer_target_optional_local():
    t = TransferTarget(name="bit", remote_path="/home/ubuntu/x.bin")
    assert t.local_path is None
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_board_profiles.py -v`
Expected: FAIL (ModuleNotFoundError on `bench_buddy.config.models`).

- [ ] **Step 3: Implement models**

`bench_buddy/config/models.py`:
```python
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, field_validator


class BoardConfigError(Exception):
    """Raised when a board profile cannot be loaded or validated."""


class Command(BaseModel):
    description: str = ""
    command: str
    dangerous: bool = False


class TransferTarget(BaseModel):
    name: str
    local_path: Optional[str] = None
    remote_path: str


class BoardProfile(BaseModel):
    name: str
    board_id: str
    board_type: str
    username: str
    known_ips: list[str] = Field(default_factory=list)
    ssh_port: int = 22
    serial_baud: int = 115200
    preferred_serial_ports: list[str] = Field(default_factory=list)
    remote_paths: dict[str, str] = Field(default_factory=dict)
    commands: dict[str, Command] = Field(default_factory=dict)
    transfers: dict[str, TransferTarget] = Field(default_factory=dict)
    notes: str = ""

    @field_validator("name", "board_id", "board_type", "username")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must not be empty")
        return v

    @field_validator("ssh_port")
    @classmethod
    def _valid_port(cls, v: int) -> int:
        if not (1 <= v <= 65535):
            raise ValueError("ssh_port must be between 1 and 65535")
        return v

    @field_validator("serial_baud")
    @classmethod
    def _valid_baud(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("serial_baud must be positive")
        return v
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_board_profiles.py -v`
Expected: PASS (6 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/config/models.py tests/test_board_profiles.py
git commit -m "feat: add Pydantic board profile models with validation"
```

---

## Task 3: Config loader & board YAML profiles

**Files:**
- Create: `bench_buddy/config/loader.py`
- Create: `boards/kria_kr260.yaml`, `boards/pynq_z2.yaml`, `boards/raspberry_pi.yaml`
- Test: `tests/test_config_loader.py`

**Interfaces:**
- Consumes: `BoardProfile`, `BoardConfigError` from `bench_buddy.config.models`.
- Produces: `load_board(path: str | Path) -> BoardProfile` (raises `BoardConfigError` with the file path on YAML/validation error).

- [ ] **Step 1: Write the failing tests**

`tests/test_config_loader.py`:
```python
import textwrap
from pathlib import Path

import pytest
from bench_buddy.config.loader import load_board
from bench_buddy.config.models import BoardConfigError


VALID = textwrap.dedent(
    """
    name: Test Board
    board_id: test_board
    board_type: test
    username: ubuntu
    known_ips: [192.168.1.10]
    ssh_port: 22
    serial_baud: 115200
    commands:
      check: { description: check, command: "ls -lh ~", dangerous: false }
      reboot: { description: reboot, command: "sudo reboot", dangerous: true }
    """
)


def test_load_valid(tmp_path: Path):
    f = tmp_path / "b.yaml"
    f.write_text(VALID)
    p = load_board(f)
    assert p.board_id == "test_board"
    assert p.commands["reboot"].dangerous is True


def test_load_bad_yaml_raises(tmp_path: Path):
    f = tmp_path / "b.yaml"
    f.write_text("name: [unclosed\n")
    with pytest.raises(BoardConfigError):
        load_board(f)


def test_load_invalid_fields_raises(tmp_path: Path):
    f = tmp_path / "b.yaml"
    f.write_text("name: x\nboard_id: x\nboard_type: x\nusername: u\nssh_port: 99999\n")
    with pytest.raises(BoardConfigError):
        load_board(f)


def test_shipped_profiles_load():
    root = Path(__file__).resolve().parent.parent / "boards"
    for name in ("kria_kr260.yaml", "pynq_z2.yaml", "raspberry_pi.yaml"):
        p = load_board(root / name)
        assert p.board_id
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_config_loader.py -v`
Expected: FAIL (no loader module; shipped profiles missing).

- [ ] **Step 3: Implement loader and YAML profiles**

`bench_buddy/config/loader.py`:
```python
from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError

from bench_buddy.config.models import BoardConfigError, BoardProfile


def load_board(path: str | Path) -> BoardProfile:
    path = Path(path)
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise BoardConfigError(f"Failed to read/parse {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise BoardConfigError(f"{path}: top-level YAML must be a mapping")
    try:
        return BoardProfile(**raw)
    except ValidationError as exc:
        raise BoardConfigError(f"{path}: invalid board profile:\n{exc}") from exc
```

`boards/kria_kr260.yaml`:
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
  list_home:
    description: List home directory
    command: ls -lh ~
    dangerous: false
  py_version:
    description: Python version
    command: python3 --version
    dangerous: false
  tclk_read:
    description: Run tclk reader script
    command: python3 ~/tclk_read.py
    dangerous: false
  reboot:
    description: Reboot the board
    command: sudo reboot
    dangerous: true
transfers:
  bitstream:
    name: bitstream
    local_path: null
    remote_path: /home/ubuntu/uart_echo_bd_wrapper.bit.bin
notes: KR260 starter kit, typically reached over the USB-Ethernet gadget.
```

`boards/pynq_z2.yaml`:
```yaml
name: PYNQ-Z2
board_id: pynq_z2
board_type: fpga-soc
username: xilinx
known_ips:
  - 192.168.2.99
  - 192.168.137.3
ssh_port: 22
serial_baud: 115200
preferred_serial_ports:
  - COM4
  - /dev/ttyUSB0
remote_paths:
  home: /home/xilinx
  jupyter: /home/xilinx/jupyter_notebooks
commands:
  check_network:
    description: Show network interfaces
    command: ip -br addr
    dangerous: false
  list_home:
    description: List home directory
    command: ls -lh ~
    dangerous: false
  py_version:
    description: Python version
    command: python3 --version
    dangerous: false
  reboot:
    description: Reboot the board
    command: sudo reboot
    dangerous: true
notes: PYNQ-Z2 running the PYNQ image; default user xilinx.
```

`boards/raspberry_pi.yaml`:
```yaml
name: Raspberry Pi
board_id: raspberry_pi
board_type: embedded-linux
username: pi
known_ips:
  - 192.168.1.50
  - raspberrypi.local
ssh_port: 22
serial_baud: 115200
preferred_serial_ports:
  - COM5
  - /dev/ttyAMA0
  - /dev/serial0
remote_paths:
  home: /home/pi
commands:
  check_network:
    description: Show network interfaces
    command: ip -br addr
    dangerous: false
  list_home:
    description: List home directory
    command: ls -lh ~
    dangerous: false
  temp:
    description: SoC temperature
    command: vcgencmd measure_temp
    dangerous: false
  reboot:
    description: Reboot the board
    command: sudo reboot
    dangerous: true
notes: Generic Raspberry Pi OS install.
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_config_loader.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/config/loader.py boards/
git add tests/test_config_loader.py
git commit -m "feat: add YAML board loader and shipped board profiles"
```

---

## Task 4: Board registry

**Files:**
- Create: `bench_buddy/boards/registry.py`
- Test: `tests/test_registry.py`

**Interfaces:**
- Consumes: `load_board`, `BoardProfile`, `BoardConfigError`.
- Produces: `class BoardRegistry(boards_dir: str | Path)` with:
  - `all() -> list[BoardProfile]` (sorted by `board_id`)
  - `get(board_id: str) -> BoardProfile` (raises `KeyError` if absent)
  - `errors() -> dict[str, str]` (filename → error message for invalid files)

- [ ] **Step 1: Write the failing tests**

`tests/test_registry.py`:
```python
from pathlib import Path

import pytest
from bench_buddy.boards.registry import BoardRegistry


def _write(dir_: Path, name: str, body: str):
    (dir_ / name).write_text(body)


def test_loads_all_valid(tmp_path: Path):
    _write(tmp_path, "a.yaml", "name: A\nboard_id: a\nboard_type: t\nusername: u\n")
    _write(tmp_path, "b.yaml", "name: B\nboard_id: b\nboard_type: t\nusername: u\n")
    reg = BoardRegistry(tmp_path)
    ids = [p.board_id for p in reg.all()]
    assert ids == ["a", "b"]


def test_get_by_id(tmp_path: Path):
    _write(tmp_path, "a.yaml", "name: A\nboard_id: a\nboard_type: t\nusername: u\n")
    reg = BoardRegistry(tmp_path)
    assert reg.get("a").name == "A"


def test_get_missing_raises(tmp_path: Path):
    reg = BoardRegistry(tmp_path)
    with pytest.raises(KeyError):
        reg.get("nope")


def test_invalid_file_recorded_not_raised(tmp_path: Path):
    _write(tmp_path, "good.yaml", "name: A\nboard_id: a\nboard_type: t\nusername: u\n")
    _write(tmp_path, "bad.yaml", "name: x\nboard_id: x\nboard_type: x\nusername: u\nssh_port: 99999\n")
    reg = BoardRegistry(tmp_path)
    assert [p.board_id for p in reg.all()] == ["a"]
    assert "bad.yaml" in reg.errors()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_registry.py -v`
Expected: FAIL (no registry module).

- [ ] **Step 3: Implement registry**

`bench_buddy/boards/registry.py`:
```python
from __future__ import annotations

from pathlib import Path

from bench_buddy.config.loader import load_board
from bench_buddy.config.models import BoardConfigError, BoardProfile


class BoardRegistry:
    def __init__(self, boards_dir: str | Path):
        self._dir = Path(boards_dir)
        self._boards: dict[str, BoardProfile] = {}
        self._errors: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        self._boards.clear()
        self._errors.clear()
        if not self._dir.is_dir():
            return
        for path in sorted(self._dir.glob("*.yaml")):
            try:
                profile = load_board(path)
            except BoardConfigError as exc:
                self._errors[path.name] = str(exc)
                continue
            self._boards[profile.board_id] = profile

    def all(self) -> list[BoardProfile]:
        return [self._boards[k] for k in sorted(self._boards)]

    def get(self, board_id: str) -> BoardProfile:
        return self._boards[board_id]

    def errors(self) -> dict[str, str]:
        return dict(self._errors)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_registry.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/boards/registry.py tests/test_registry.py
git commit -m "feat: add board registry for discovering YAML profiles"
```

---

## Task 5: Session logging

**Files:**
- Create: `bench_buddy/logging/session.py`
- Test: `tests/test_session_logging.py`

**Interfaces:**
- Produces:
  - `class SessionEvent(BaseModel)`: `timestamp: str`, `board_id: str`, `action: str`, `target: str = ""`, `result: str = ""`, `error: str = ""`
  - `class SessionLog`:
    - `__init__(board_id: str, now: Callable[[], datetime] = datetime.now)`
    - `record(action, target="", result="", error="") -> SessionEvent`
    - `events: list[SessionEvent]` (attribute)
    - `to_jsonl() -> str`
    - `save(logs_root: str | Path) -> Path` (writes `logs/<board_id>/session_<ts>.jsonl`)

- [ ] **Step 1: Write the failing tests**

`tests/test_session_logging.py`:
```python
import json
from datetime import datetime
from pathlib import Path

from bench_buddy.logging.session import SessionLog, SessionEvent


def _fixed_now():
    return datetime(2026, 6, 18, 10, 30, 0)


def test_record_appends_event():
    log = SessionLog("kria_kr260", now=_fixed_now)
    ev = log.record("ping", target="192.168.137.2", result="reachable")
    assert isinstance(ev, SessionEvent)
    assert len(log.events) == 1
    assert log.events[0].action == "ping"
    assert log.events[0].board_id == "kria_kr260"
    assert log.events[0].timestamp.startswith("2026-06-18")


def test_record_error_field():
    log = SessionLog("b", now=_fixed_now)
    log.record("ssh_test", target="192.168.1.2", error="auth failed")
    assert log.events[0].error == "auth failed"


def test_to_jsonl_roundtrip():
    log = SessionLog("b", now=_fixed_now)
    log.record("ping", target="x", result="ok")
    log.record("ports", result="2 found")
    lines = log.to_jsonl().strip().splitlines()
    assert len(lines) == 2
    parsed = json.loads(lines[0])
    assert parsed["action"] == "ping"


def test_save_writes_file(tmp_path: Path):
    log = SessionLog("kria_kr260", now=_fixed_now)
    log.record("ping", target="x", result="ok")
    out = log.save(tmp_path)
    assert out.exists()
    assert out.parent.name == "kria_kr260"
    assert out.read_text().strip()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_session_logging.py -v`
Expected: FAIL (no session module).

- [ ] **Step 3: Implement session logging**

`bench_buddy/logging/session.py`:
```python
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Callable

from pydantic import BaseModel


class SessionEvent(BaseModel):
    timestamp: str
    board_id: str
    action: str
    target: str = ""
    result: str = ""
    error: str = ""


class SessionLog:
    def __init__(self, board_id: str, now: Callable[[], datetime] = datetime.now):
        self.board_id = board_id
        self._now = now
        self.started_at = now()
        self.events: list[SessionEvent] = []

    def record(self, action: str, target: str = "", result: str = "", error: str = "") -> SessionEvent:
        ev = SessionEvent(
            timestamp=self._now().isoformat(timespec="seconds"),
            board_id=self.board_id,
            action=action,
            target=target,
            result=result,
            error=error,
        )
        self.events.append(ev)
        return ev

    def to_jsonl(self) -> str:
        return "\n".join(e.model_dump_json() for e in self.events) + ("\n" if self.events else "")

    def save(self, logs_root: str | Path) -> Path:
        stamp = self.started_at.strftime("%Y%m%d_%H%M%S")
        out_dir = Path(logs_root) / self.board_id
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / f"session_{stamp}.jsonl"
        out.write_text(self.to_jsonl(), encoding="utf-8")
        return out
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_session_logging.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/logging/session.py tests/test_session_logging.py
git commit -m "feat: add session logging with JSONL persistence"
```

---

## Task 6: Markdown report generator

**Files:**
- Create: `bench_buddy/logging/reports.py`
- Test: `tests/test_reports.py`

**Interfaces:**
- Consumes: `SessionLog`, `SessionEvent`, `BoardProfile`.
- Produces: `generate_markdown(session: SessionLog, board: BoardProfile) -> str`.
  - Groups events by action category: network checks (`ping`, `ssh_test`), SSH commands (`run_command`), file transfers (`upload`), serial (`serial`). Errors collected into "Errors / Open Issues".

- [ ] **Step 1: Write the failing tests**

`tests/test_reports.py`:
```python
from datetime import datetime

from bench_buddy.config.models import BoardProfile
from bench_buddy.logging.session import SessionLog
from bench_buddy.logging.reports import generate_markdown


def _board():
    return BoardProfile(name="Kria KR260", board_id="kria_kr260", board_type="fpga-soc", username="ubuntu")


def _session():
    log = SessionLog("kria_kr260", now=lambda: datetime(2026, 6, 18, 10, 0, 0))
    log.record("ping", target="192.168.137.2", result="reachable")
    log.record("ssh_test", target="192.168.137.2", result="ssh ok")
    log.record("run_command", target="ip -br addr", result="eth0 UP")
    log.record("upload", target="/home/ubuntu/x.bin", result="verified 1024 bytes")
    log.record("serial", target="COM3", result="logged to logs/...")
    log.record("run_command", target="bad_cmd", error="exit 127")
    return log


def test_report_has_all_sections():
    md = generate_markdown(_session(), _board())
    for section in [
        "# Bench Buddy Debug Report",
        "## Board",
        "## Session Summary",
        "## Network Checks",
        "## SSH Commands Run",
        "## File Transfers",
        "## Serial Logs",
        "## Errors / Open Issues",
    ]:
        assert section in md


def test_report_includes_board_name():
    md = generate_markdown(_session(), _board())
    assert "Kria KR260" in md


def test_report_lists_errors():
    md = generate_markdown(_session(), _board())
    assert "exit 127" in md


def test_report_includes_command_output():
    md = generate_markdown(_session(), _board())
    assert "ip -br addr" in md
    assert "/home/ubuntu/x.bin" in md
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_reports.py -v`
Expected: FAIL (no reports module).

- [ ] **Step 3: Implement report generator**

`bench_buddy/logging/reports.py`:
```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_reports.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/logging/reports.py tests/test_reports.py
git commit -m "feat: add Markdown debug report generator"
```

---

## Task 7: App state (last good IP)

**Files:**
- Create: `bench_buddy/state/app_state.py`
- Test: `tests/test_app_state.py`

**Interfaces:**
- Produces: `class AppState`:
  - `__init__(path: str | Path)`
  - `get_last_good_ip(board_id: str) -> str | None`
  - `set_last_good_ip(board_id: str, ip: str) -> None` (persists immediately)
  - JSON file shape: `{"boards": {"<board_id>": {"last_good_ip": "<ip>"}}}`

- [ ] **Step 1: Write the failing tests**

`tests/test_app_state.py`:
```python
from pathlib import Path

from bench_buddy.state.app_state import AppState


def test_set_and_get(tmp_path: Path):
    p = tmp_path / "state.json"
    st = AppState(p)
    assert st.get_last_good_ip("kria_kr260") is None
    st.set_last_good_ip("kria_kr260", "192.168.137.2")
    assert st.get_last_good_ip("kria_kr260") == "192.168.137.2"


def test_persists_across_instances(tmp_path: Path):
    p = tmp_path / "state.json"
    AppState(p).set_last_good_ip("b", "10.0.0.1")
    assert AppState(p).get_last_good_ip("b") == "10.0.0.1"


def test_missing_file_is_empty(tmp_path: Path):
    st = AppState(tmp_path / "nope.json")
    assert st.get_last_good_ip("x") is None


def test_corrupt_file_tolerated(tmp_path: Path):
    p = tmp_path / "state.json"
    p.write_text("{not valid json")
    st = AppState(p)
    assert st.get_last_good_ip("x") is None
    st.set_last_good_ip("x", "1.2.3.4")
    assert st.get_last_good_ip("x") == "1.2.3.4"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_app_state.py -v`
Expected: FAIL (no app_state module).

- [ ] **Step 3: Implement app state**

`bench_buddy/state/app_state.py`:
```python
from __future__ import annotations

import json
from pathlib import Path


class AppState:
    def __init__(self, path: str | Path):
        self._path = Path(path)
        self._data: dict = {"boards": {}}
        self._load()

    def _load(self) -> None:
        if not self._path.exists():
            return
        try:
            loaded = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self._data = {"boards": dict(loaded.get("boards", {}))}
        except (OSError, json.JSONDecodeError):
            self._data = {"boards": {}}

    def _save(self) -> None:
        self._path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")

    def get_last_good_ip(self, board_id: str) -> str | None:
        return self._data["boards"].get(board_id, {}).get("last_good_ip")

    def set_last_good_ip(self, board_id: str, ip: str) -> None:
        self._data["boards"].setdefault(board_id, {})["last_good_ip"] = ip
        self._save()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_app_state.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/state/app_state.py tests/test_app_state.py
git commit -m "feat: add project-local app state for last good IP"
```

---

## Task 8: Network ping (cross-platform)

**Files:**
- Create: `bench_buddy/connections/network.py`
- Test: `tests/test_network.py`

**Interfaces:**
- Produces:
  - `class PingResult(BaseModel)`: `host: str`, `reachable: bool`, `latency_ms: float | None = None`, `raw: str = ""`
  - `ping(host: str, timeout: float = 2.0, runner: Callable[[list[str]], tuple[int, str]] = _default_runner) -> PingResult`
  - `_ping_cmd(host: str, timeout: float) -> list[str]` (platform-correct; injectable for tests)
  - The `runner` returns `(returncode, combined_output)`; injectable so tests never spawn a real process.

- [ ] **Step 1: Write the failing tests**

`tests/test_network.py`:
```python
from bench_buddy.connections import network
from bench_buddy.connections.network import ping, PingResult


def test_ping_success_via_injected_runner():
    res = ping("192.168.1.2", runner=lambda cmd: (0, "Reply from 192.168.1.2 time=1ms"))
    assert isinstance(res, PingResult)
    assert res.reachable is True
    assert res.host == "192.168.1.2"


def test_ping_failure_via_injected_runner():
    res = ping("10.0.0.9", runner=lambda cmd: (1, "Request timed out."))
    assert res.reachable is False


def test_ping_runner_exception_is_unreachable():
    def boom(cmd):
        raise OSError("ping not found")

    res = ping("x", runner=boom)
    assert res.reachable is False
    assert "ping not found" in res.raw


def test_ping_cmd_contains_host():
    cmd = network._ping_cmd("192.168.1.2", 2.0)
    assert "192.168.1.2" in cmd
    assert cmd[0] == "ping"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_network.py -v`
Expected: FAIL (no network module).

- [ ] **Step 3: Implement ping**

`bench_buddy/connections/network.py`:
```python
from __future__ import annotations

import platform
import subprocess
from typing import Callable, Optional

from pydantic import BaseModel


class PingResult(BaseModel):
    host: str
    reachable: bool
    latency_ms: Optional[float] = None
    raw: str = ""


def _ping_cmd(host: str, timeout: float) -> list[str]:
    if platform.system().lower().startswith("win"):
        # -n 1 (one echo), -w timeout in milliseconds
        return ["ping", "-n", "1", "-w", str(int(timeout * 1000)), host]
    # POSIX: -c 1 (one echo), -W timeout in seconds (integer)
    return ["ping", "-c", "1", "-W", str(max(1, int(timeout))), host]


def _default_runner(cmd: list[str]) -> tuple[int, str]:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def ping(
    host: str,
    timeout: float = 2.0,
    runner: Callable[[list[str]], tuple[int, str]] = _default_runner,
) -> PingResult:
    cmd = _ping_cmd(host, timeout)
    try:
        code, out = runner(cmd)
    except Exception as exc:  # noqa: BLE001 - any spawn failure means unreachable
        return PingResult(host=host, reachable=False, raw=str(exc))
    return PingResult(host=host, reachable=(code == 0), raw=out)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_network.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/connections/network.py tests/test_network.py
git commit -m "feat: add cross-platform ping check"
```

---

## Task 9: SSH client (Paramiko)

**Files:**
- Create: `bench_buddy/connections/ssh.py`
- Test: `tests/test_ssh.py`

**Interfaces:**
- Produces:
  - `class CommandResult(BaseModel)`: `exit_status: int`, `stdout: str`, `stderr: str`
  - `class SSHClient`:
    - `__init__(host, username, port=22, password=None, client_factory=paramiko.SSHClient)`
    - `connect() -> None` (sets `AutoAddPolicy`; `look_for_keys=True`, `allow_agent=True`; `password` only passed if provided)
    - `run_command(command: str) -> CommandResult`
    - `test_connection() -> bool` (connect, run `true`/`echo`, return success)
    - `close() -> None`
  - `client_factory` is injectable so tests pass a fake Paramiko client.

- [ ] **Step 1: Write the failing tests**

`tests/test_ssh.py`:
```python
from bench_buddy.connections.ssh import SSHClient, CommandResult


class _FakeChannel:
    def __init__(self, status): self._status = status
    def recv_exit_status(self): return self._status


class _FakeStream:
    def __init__(self, data, status=0):
        self._data = data.encode()
        self.channel = _FakeChannel(status)
    def read(self): return self._data


class _FakeClient:
    def __init__(self):
        self.connected_kwargs = None
        self.closed = False
    def set_missing_host_key_policy(self, policy): self.policy = policy
    def connect(self, **kwargs): self.connected_kwargs = kwargs
    def exec_command(self, command):
        self._last = command
        return None, _FakeStream("OUT", 0), _FakeStream("ERR", 0)
    def close(self): self.closed = True


def test_connect_passes_host_user_port():
    fake = _FakeClient()
    c = SSHClient("192.168.1.2", "ubuntu", port=2222, client_factory=lambda: fake)
    c.connect()
    assert fake.connected_kwargs["hostname"] == "192.168.1.2"
    assert fake.connected_kwargs["username"] == "ubuntu"
    assert fake.connected_kwargs["port"] == 2222
    assert fake.connected_kwargs["allow_agent"] is True
    assert fake.connected_kwargs["look_for_keys"] is True


def test_no_password_key_when_password_none():
    fake = _FakeClient()
    c = SSHClient("h", "u", client_factory=lambda: fake)
    c.connect()
    assert "password" not in fake.connected_kwargs


def test_password_passed_when_provided():
    fake = _FakeClient()
    c = SSHClient("h", "u", password="secret", client_factory=lambda: fake)
    c.connect()
    assert fake.connected_kwargs["password"] == "secret"


def test_run_command_returns_streams():
    fake = _FakeClient()
    c = SSHClient("h", "u", client_factory=lambda: fake)
    c.connect()
    res = c.run_command("ip -br addr")
    assert isinstance(res, CommandResult)
    assert res.stdout == "OUT"
    assert res.stderr == "ERR"
    assert res.exit_status == 0


def test_test_connection_true_on_success():
    fake = _FakeClient()
    c = SSHClient("h", "u", client_factory=lambda: fake)
    assert c.test_connection() is True
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_ssh.py -v`
Expected: FAIL (no ssh module).

- [ ] **Step 3: Implement SSH client**

`bench_buddy/connections/ssh.py`:
```python
from __future__ import annotations

from typing import Callable, Optional

import paramiko
from pydantic import BaseModel


class CommandResult(BaseModel):
    exit_status: int
    stdout: str
    stderr: str


class SSHClient:
    def __init__(
        self,
        host: str,
        username: str,
        port: int = 22,
        password: Optional[str] = None,
        timeout: float = 10.0,
        client_factory: Callable[[], "paramiko.SSHClient"] = paramiko.SSHClient,
    ):
        self.host = host
        self.username = username
        self.port = port
        self._password = password
        self._timeout = timeout
        self._client_factory = client_factory
        self._client = None

    def connect(self) -> None:
        client = self._client_factory()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs = dict(
            hostname=self.host,
            username=self.username,
            port=self.port,
            timeout=self._timeout,
            allow_agent=True,
            look_for_keys=True,
        )
        if self._password is not None:
            kwargs["password"] = self._password
        client.connect(**kwargs)
        self._client = client

    def run_command(self, command: str) -> CommandResult:
        if self._client is None:
            self.connect()
        _stdin, stdout, stderr = self._client.exec_command(command)
        out = stdout.read().decode(errors="replace")
        err = stderr.read().decode(errors="replace")
        status = stdout.channel.recv_exit_status()
        return CommandResult(exit_status=status, stdout=out, stderr=err)

    def test_connection(self) -> bool:
        try:
            self.connect()
            res = self.run_command("echo bench_buddy_ok")
            return res.exit_status == 0
        except Exception:
            return False
        finally:
            self.close()

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_ssh.py -v`
Expected: PASS (5 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/connections/ssh.py tests/test_ssh.py
git commit -m "feat: add Paramiko SSH client with agent/key/in-memory-password auth"
```

---

## Task 10: SFTP upload + verify

**Files:**
- Create: `bench_buddy/connections/sftp.py`
- Test: `tests/test_sftp.py`

**Interfaces:**
- Consumes: `SSHClient` (reuses its connect/auth contract; for SFTP we open via Paramiko transport).
- Produces:
  - `class TransferResult(BaseModel)`: `remote_path: str`, `size_bytes: int`, `verified: bool`
  - `upload(sftp, local_path: str, remote_path: str) -> TransferResult` where `sftp` is a Paramiko SFTP-like object exposing `put(local, remote)` and `stat(remote).st_size`. Injectable; tests pass a fake.

- [ ] **Step 1: Write the failing tests**

`tests/test_sftp.py`:
```python
from pathlib import Path

import pytest
from bench_buddy.connections.sftp import upload, TransferResult


class _FakeStat:
    def __init__(self, size): self.st_size = size


class _FakeSFTP:
    def __init__(self, exists=True, size=1024):
        self.put_calls = []
        self._exists = exists
        self._size = size
    def put(self, local, remote): self.put_calls.append((local, remote))
    def stat(self, remote):
        if not self._exists:
            raise FileNotFoundError(remote)
        return _FakeStat(self._size)


def test_upload_calls_put_and_verifies(tmp_path: Path):
    local = tmp_path / "f.bin"
    local.write_bytes(b"x" * 1024)
    sftp = _FakeSFTP(exists=True, size=1024)
    res = upload(sftp, str(local), "/home/ubuntu/f.bin")
    assert isinstance(res, TransferResult)
    assert res.verified is True
    assert res.size_bytes == 1024
    assert sftp.put_calls == [(str(local), "/home/ubuntu/f.bin")]


def test_upload_unverified_when_missing(tmp_path: Path):
    local = tmp_path / "f.bin"
    local.write_bytes(b"x")
    sftp = _FakeSFTP(exists=False)
    res = upload(sftp, str(local), "/home/ubuntu/f.bin")
    assert res.verified is False


def test_upload_missing_local_raises():
    sftp = _FakeSFTP()
    with pytest.raises(FileNotFoundError):
        upload(sftp, "/no/such/local.bin", "/remote/x.bin")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_sftp.py -v`
Expected: FAIL (no sftp module).

- [ ] **Step 3: Implement upload**

`bench_buddy/connections/sftp.py`:
```python
from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel


class TransferResult(BaseModel):
    remote_path: str
    size_bytes: int
    verified: bool


def upload(sftp, local_path: str, remote_path: str) -> TransferResult:
    local = Path(local_path)
    if not local.is_file():
        raise FileNotFoundError(local_path)
    sftp.put(str(local), remote_path)
    try:
        size = sftp.stat(remote_path).st_size
        verified = True
    except FileNotFoundError:
        size = 0
        verified = False
    return TransferResult(remote_path=remote_path, size_bytes=size, verified=verified)
```

Note: a helper to open an SFTP channel from an `SSHClient` will be added in the runner (Task 12) using `paramiko` transport; the pure `upload` function stays hardware-free and fully tested here.

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_sftp.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/connections/sftp.py tests/test_sftp.py
git commit -m "feat: add SFTP upload with post-transfer verification"
```

---

## Task 11: Serial detection & session

**Files:**
- Create: `bench_buddy/connections/serial_conn.py`
- Test: `tests/test_serial.py`

**Interfaces:**
- Produces:
  - `class PortInfo(BaseModel)`: `device: str`, `description: str = ""`
  - `list_ports(lister=serial.tools.list_ports.comports) -> list[PortInfo]` (injectable lister for tests)
  - `def timestamp_line(text: str, now=datetime.now) -> str` — returns `"[HH:MM:SS] text"`.
  - `class SerialSession`:
    - `__init__(port, baud, log_path, serial_factory=serial.Serial, now=datetime.now)`
    - `open() -> None` / `close() -> None`
    - `send_line(text: str) -> None` (writes `text + "\n"`)
    - `_handle_incoming(raw: bytes) -> str` — decode, timestamp, append to log file, return formatted line
  - Background thread wiring lives in `SerialSession.start_reader()` but is NOT unit-tested against hardware; tests cover `timestamp_line`, `list_ports`, `send_line`, and `_handle_incoming` (file write).

- [ ] **Step 1: Write the failing tests**

`tests/test_serial.py`:
```python
from datetime import datetime
from pathlib import Path

from bench_buddy.connections.serial_conn import (
    PortInfo, list_ports, timestamp_line, SerialSession,
)


class _FakePort:
    def __init__(self, device, description):
        self.device = device
        self.description = description


class _FakeSerial:
    def __init__(self, *a, **k):
        self.written = b""
        self.is_open = True
    def write(self, data): self.written += data
    def close(self): self.is_open = False


def test_list_ports_maps_fields():
    ports = list_ports(lister=lambda: [_FakePort("COM3", "USB Serial")])
    assert ports == [PortInfo(device="COM3", description="USB Serial")]


def test_timestamp_line_format():
    line = timestamp_line("hello", now=lambda: datetime(2026, 6, 18, 10, 30, 5))
    assert line == "[10:30:05] hello"


def test_send_line_writes_newline(tmp_path: Path):
    s = SerialSession("COM3", 115200, tmp_path / "s.log", serial_factory=_FakeSerial)
    s.open()
    s.send_line("reboot")
    assert s._serial.written == b"reboot\n"


def test_handle_incoming_writes_log(tmp_path: Path):
    log = tmp_path / "s.log"
    s = SerialSession(
        "COM3", 115200, log,
        serial_factory=_FakeSerial,
        now=lambda: datetime(2026, 6, 18, 10, 0, 0),
    )
    s.open()
    line = s._handle_incoming(b"boot complete")
    assert line == "[10:00:00] boot complete"
    assert "boot complete" in log.read_text()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_serial.py -v`
Expected: FAIL (no serial_conn module).

- [ ] **Step 3: Implement serial support**

`bench_buddy/connections/serial_conn.py`:
```python
from __future__ import annotations

import queue
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

import serial
import serial.tools.list_ports
from pydantic import BaseModel


class PortInfo(BaseModel):
    device: str
    description: str = ""


def list_ports(lister: Callable = serial.tools.list_ports.comports) -> list[PortInfo]:
    return [PortInfo(device=p.device, description=getattr(p, "description", "") or "") for p in lister()]


def timestamp_line(text: str, now: Callable[[], datetime] = datetime.now) -> str:
    return f"[{now().strftime('%H:%M:%S')}] {text}"


class SerialSession:
    def __init__(
        self,
        port: str,
        baud: int,
        log_path: str | Path,
        serial_factory: Callable = serial.Serial,
        now: Callable[[], datetime] = datetime.now,
    ):
        self.port = port
        self.baud = baud
        self.log_path = Path(log_path)
        self._serial_factory = serial_factory
        self._now = now
        self._serial = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.incoming: "queue.Queue[str]" = queue.Queue()

    def open(self) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self._serial = self._serial_factory(self.port, self.baud, timeout=1)

    def _handle_incoming(self, raw: bytes) -> str:
        text = raw.decode(errors="replace").rstrip("\r\n")
        line = timestamp_line(text, now=self._now)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        self.incoming.put(line)
        return line

    def _reader_loop(self) -> None:
        while not self._stop.is_set():
            try:
                raw = self._serial.readline()
            except Exception:
                break
            if raw:
                self._handle_incoming(raw)

    def start_reader(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._reader_loop, daemon=True)
        self._thread.start()

    def send_line(self, text: str) -> None:
        self._serial.write((text + "\n").encode())

    def close(self) -> None:
        self._stop.set()
        if self._serial is not None:
            try:
                self._serial.close()
            finally:
                self._serial = None
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_serial.py -v`
Expected: PASS (4 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/connections/serial_conn.py tests/test_serial.py
git commit -m "feat: add serial port detection and logging session"
```

---

## Task 12: Workflow runner (orchestration + logging glue)

**Files:**
- Create: `bench_buddy/workflows/runner.py`
- Test: `tests/test_runner.py`

**Interfaces:**
- Consumes: `BoardProfile`, `BoardRegistry`, `SessionLog`, `AppState`, `ping`, `SSHClient`, `upload`, `list_ports`, `Command`, `BoardConfigError`.
- Produces: `class Runner`:
  - `__init__(board: BoardProfile, session: SessionLog, state: AppState, *, ssh_factory=SSHClient, ping_fn=ping)`
  - `ping_all() -> list[PingResult]` — pings each known IP, records events, saves last reachable IP to state.
  - `ssh_test(host: str | None = None) -> bool` — uses given host or `state.last_good_ip` or first known IP; records event.
  - `run_saved_command(command_name: str, confirm: Callable[[Command], bool], host: str | None = None) -> CommandResult | None` — looks up command; if `dangerous`, calls `confirm(cmd)` and aborts (returns `None`, records `aborted`) if it returns False; otherwise runs over SSH and records stdout/stderr.
  - `detect_ports() -> list[PortInfo]` — records count.
  - `resolve_host(explicit: str | None) -> str | None` — explicit → last_good_ip → first known IP → None.

- [ ] **Step 1: Write the failing tests**

`tests/test_runner.py`:
```python
from datetime import datetime
from pathlib import Path

from bench_buddy.config.models import BoardProfile, Command
from bench_buddy.logging.session import SessionLog
from bench_buddy.state.app_state import AppState
from bench_buddy.connections.network import PingResult
from bench_buddy.connections.ssh import CommandResult
from bench_buddy.workflows.runner import Runner


def _board(**over):
    base = dict(
        name="B", board_id="b", board_type="t", username="u",
        known_ips=["10.0.0.1", "10.0.0.2"],
        commands={
            "safe": Command(description="d", command="ls", dangerous=False),
            "boom": Command(description="d", command="sudo reboot", dangerous=True),
        },
    )
    base.update(over)
    return BoardProfile(**base)


def _runner(tmp_path, board=None, ssh_factory=None, ping_fn=None):
    board = board or _board()
    session = SessionLog(board.board_id, now=lambda: datetime(2026, 6, 18, 10, 0, 0))
    state = AppState(tmp_path / "state.json")
    return Runner(board, session, state, ssh_factory=ssh_factory, ping_fn=ping_fn), session, state


class _FakeSSH:
    def __init__(self, *a, **k): pass
    def run_command(self, cmd): return CommandResult(exit_status=0, stdout="ok:" + cmd, stderr="")
    def test_connection(self): return True
    def close(self): pass


def test_ping_all_records_and_saves_last_good(tmp_path):
    def ping_fn(host, **k):
        return PingResult(host=host, reachable=(host == "10.0.0.2"))
    runner, session, state = _runner(tmp_path, ping_fn=ping_fn)
    results = runner.ping_all()
    assert len(results) == 2
    assert state.get_last_good_ip("b") == "10.0.0.2"
    assert any(e.action == "ping" for e in session.events)


def test_run_safe_command_executes(tmp_path):
    runner, session, _ = _runner(tmp_path, ssh_factory=lambda **k: _FakeSSH())
    res = runner.run_saved_command("safe", confirm=lambda c: True)
    assert res.stdout == "ok:ls"
    assert any(e.action == "run_command" for e in session.events)


def test_dangerous_command_aborts_when_declined(tmp_path):
    runner, session, _ = _runner(tmp_path, ssh_factory=lambda **k: _FakeSSH())
    res = runner.run_saved_command("boom", confirm=lambda c: False)
    assert res is None
    assert any("aborted" in (e.result or "") for e in session.events)


def test_dangerous_command_runs_when_confirmed(tmp_path):
    seen = {}
    def confirm(cmd):
        seen["cmd"] = cmd.command
        return True
    runner, _, _ = _runner(tmp_path, ssh_factory=lambda **k: _FakeSSH())
    res = runner.run_saved_command("boom", confirm=confirm)
    assert seen["cmd"] == "sudo reboot"
    assert res.exit_status == 0


def test_resolve_host_prefers_last_good(tmp_path):
    runner, _, state = _runner(tmp_path)
    state.set_last_good_ip("b", "10.0.0.2")
    assert runner.resolve_host(None) == "10.0.0.2"


def test_resolve_host_falls_back_to_first_known(tmp_path):
    runner, _, _ = _runner(tmp_path)
    assert runner.resolve_host(None) == "10.0.0.1"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_runner.py -v`
Expected: FAIL (no runner module).

- [ ] **Step 3: Implement runner**

`bench_buddy/workflows/runner.py`:
```python
from __future__ import annotations

from typing import Callable, Optional

from bench_buddy.config.models import BoardProfile, Command
from bench_buddy.connections.network import PingResult, ping as _ping
from bench_buddy.connections.serial_conn import PortInfo, list_ports
from bench_buddy.connections.ssh import CommandResult, SSHClient
from bench_buddy.logging.session import SessionLog
from bench_buddy.state.app_state import AppState


class Runner:
    def __init__(
        self,
        board: BoardProfile,
        session: SessionLog,
        state: AppState,
        *,
        ssh_factory: Callable[..., SSHClient] = SSHClient,
        ping_fn: Callable[..., PingResult] = _ping,
    ):
        self.board = board
        self.session = session
        self.state = state
        self._ssh_factory = ssh_factory
        self._ping = ping_fn

    def resolve_host(self, explicit: Optional[str]) -> Optional[str]:
        if explicit:
            return explicit
        last = self.state.get_last_good_ip(self.board.board_id)
        if last:
            return last
        return self.board.known_ips[0] if self.board.known_ips else None

    def ping_all(self) -> list[PingResult]:
        results: list[PingResult] = []
        last_good: Optional[str] = None
        for host in self.board.known_ips:
            res = self._ping(host)
            results.append(res)
            self.session.record(
                "ping", target=host,
                result="reachable" if res.reachable else "",
                error="" if res.reachable else "unreachable",
            )
            if res.reachable:
                last_good = host
        if last_good:
            self.state.set_last_good_ip(self.board.board_id, last_good)
        return results

    def ssh_test(self, host: Optional[str] = None) -> bool:
        target = self.resolve_host(host)
        if target is None:
            self.session.record("ssh_test", error="no host available")
            return False
        client = self._ssh_factory(
            host=target, username=self.board.username, port=self.board.ssh_port,
        )
        ok = client.test_connection()
        self.session.record(
            "ssh_test", target=target,
            result="ssh ok" if ok else "",
            error="" if ok else "ssh failed",
        )
        if ok:
            self.state.set_last_good_ip(self.board.board_id, target)
        return ok

    def run_saved_command(
        self,
        command_name: str,
        confirm: Callable[[Command], bool],
        host: Optional[str] = None,
        password: Optional[str] = None,
    ) -> Optional[CommandResult]:
        cmd = self.board.commands.get(command_name)
        if cmd is None:
            self.session.record("run_command", target=command_name, error="unknown command")
            return None
        if cmd.dangerous and not confirm(cmd):
            self.session.record("run_command", target=cmd.command, result="aborted (dangerous, not confirmed)")
            return None
        target = self.resolve_host(host)
        if target is None:
            self.session.record("run_command", target=cmd.command, error="no host available")
            return None
        client = self._ssh_factory(
            host=target, username=self.board.username, port=self.board.ssh_port, password=password,
        )
        try:
            res = client.run_command(cmd.command)
        except Exception as exc:  # noqa: BLE001
            self.session.record("run_command", target=cmd.command, error=str(exc))
            return None
        finally:
            client.close()
        summary = res.stdout.strip() or res.stderr.strip() or f"exit {res.exit_status}"
        self.session.record(
            "run_command", target=cmd.command,
            result=summary[:500],
            error=res.stderr.strip()[:500] if res.exit_status != 0 else "",
        )
        return res

    def detect_ports(self) -> list[PortInfo]:
        ports = list_ports()
        self.session.record("ports", result=f"{len(ports)} port(s)")
        return ports
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_runner.py -v`
Expected: PASS (6 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/workflows/runner.py tests/test_runner.py
git commit -m "feat: add workflow runner orchestrating actions with session logging"
```

---

## Task 12b: Upload wiring (runner + SSHClient SFTP channel)

**Files:**
- Modify: `bench_buddy/connections/ssh.py` (add `open_sftp()`)
- Modify: `bench_buddy/workflows/runner.py` (add `do_upload`)
- Test: `tests/test_runner_upload.py`

**Interfaces:**
- Consumes: `upload`, `TransferResult` from `bench_buddy.connections.sftp`; `SSHClient`.
- Produces:
  - `SSHClient.open_sftp() -> <sftp>` — connects if needed and returns `self._client.open_sftp()`.
  - `Runner.do_upload(local_path: str, remote_path: str, host: str | None = None, sftp_factory: Callable[[SSHClient], object] | None = None) -> TransferResult | None` — resolves host, opens SFTP (via `sftp_factory` if injected, else `client.open_sftp()`), calls `upload`, records event with size + verified status.

- [ ] **Step 1: Write the failing tests**

`tests/test_runner_upload.py`:
```python
from datetime import datetime
from pathlib import Path

from bench_buddy.config.models import BoardProfile
from bench_buddy.logging.session import SessionLog
from bench_buddy.state.app_state import AppState
from bench_buddy.workflows.runner import Runner


class _FakeStat:
    def __init__(self, size): self.st_size = size


class _FakeSFTP:
    def __init__(self, size=2048):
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
    board = BoardProfile(name="B", board_id="b", board_type="t", username="u", known_ips=["10.0.0.1"])
    session = SessionLog("b", now=lambda: datetime(2026, 6, 18, 10, 0, 0))
    state = AppState(tmp_path / "s.json")
    return Runner(board, session, state, ssh_factory=lambda **k: _FakeSSH()), session


def test_do_upload_records_and_verifies(tmp_path):
    local = tmp_path / "f.bin"
    local.write_bytes(b"x" * 2048)
    runner, session = _runner(tmp_path)
    res = runner.do_upload(str(local), "/home/u/f.bin")
    assert res.verified is True
    assert res.size_bytes == 2048
    assert any(e.action == "upload" for e in session.events)


def test_do_upload_missing_local_records_error(tmp_path):
    runner, session = _runner(tmp_path)
    res = runner.do_upload("/no/such.bin", "/home/u/f.bin")
    assert res is None
    assert any(e.action == "upload" and e.error for e in session.events)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_runner_upload.py -v`
Expected: FAIL (`Runner` has no `do_upload`).

- [ ] **Step 3: Implement open_sftp and do_upload**

Add to `bench_buddy/connections/ssh.py` inside `SSHClient`:
```python
    def open_sftp(self):
        if self._client is None:
            self.connect()
        return self._client.open_sftp()
```

Add to the top imports of `bench_buddy/workflows/runner.py`:
```python
from bench_buddy.connections.sftp import TransferResult, upload
```

Add this method to `Runner` (alongside the others):
```python
    def do_upload(
        self,
        local_path: str,
        remote_path: str,
        host: Optional[str] = None,
        password: Optional[str] = None,
        sftp_factory: Optional[Callable[..., object]] = None,
    ) -> Optional[TransferResult]:
        target = self.resolve_host(host)
        if target is None:
            self.session.record("upload", target=remote_path, error="no host available")
            return None
        client = self._ssh_factory(
            host=target, username=self.board.username, port=self.board.ssh_port, password=password,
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
            target=f"{target}:{remote_path}",
            result=f"{'verified' if result.verified else 'UNVERIFIED'} {result.size_bytes} bytes",
            error="" if result.verified else "remote file not found after upload",
        )
        return result
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_runner_upload.py -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/connections/ssh.py bench_buddy/workflows/runner.py tests/test_runner_upload.py
git commit -m "feat: wire SFTP upload through runner with session logging"
```

---

## Task 13: Shared context helper (paths + factories)

**Files:**
- Create: `bench_buddy/context.py`
- Test: `tests/test_context.py`

**Interfaces:**
- Produces: `class AppContext`:
  - `__init__(root: str | Path | None = None)` — `root` defaults to cwd.
  - properties: `boards_dir` (`<root>/boards`), `logs_dir` (`<root>/logs`), `state_path` (`<root>/.bench_buddy_state.json`)
  - `registry() -> BoardRegistry`
  - `state() -> AppState`
  - `new_session(board_id) -> SessionLog`
- Centralizes path conventions so CLI and TUI share them (DRY).

- [ ] **Step 1: Write the failing tests**

`tests/test_context.py`:
```python
from pathlib import Path

from bench_buddy.context import AppContext


def test_paths_relative_to_root(tmp_path: Path):
    ctx = AppContext(tmp_path)
    assert ctx.boards_dir == tmp_path / "boards"
    assert ctx.logs_dir == tmp_path / "logs"
    assert ctx.state_path == tmp_path / ".bench_buddy_state.json"


def test_registry_and_state_constructed(tmp_path: Path):
    (tmp_path / "boards").mkdir()
    (tmp_path / "boards" / "a.yaml").write_text(
        "name: A\nboard_id: a\nboard_type: t\nusername: u\n"
    )
    ctx = AppContext(tmp_path)
    assert ctx.registry().get("a").name == "A"
    assert ctx.state().get_last_good_ip("a") is None


def test_new_session_has_board_id(tmp_path: Path):
    ctx = AppContext(tmp_path)
    s = ctx.new_session("a")
    assert s.board_id == "a"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_context.py -v`
Expected: FAIL (no context module).

- [ ] **Step 3: Implement context**

`bench_buddy/context.py`:
```python
from __future__ import annotations

from pathlib import Path

from bench_buddy.boards.registry import BoardRegistry
from bench_buddy.logging.session import SessionLog
from bench_buddy.state.app_state import AppState


class AppContext:
    def __init__(self, root: str | Path | None = None):
        self.root = Path(root) if root is not None else Path.cwd()

    @property
    def boards_dir(self) -> Path:
        return self.root / "boards"

    @property
    def logs_dir(self) -> Path:
        return self.root / "logs"

    @property
    def state_path(self) -> Path:
        return self.root / ".bench_buddy_state.json"

    def registry(self) -> BoardRegistry:
        return BoardRegistry(self.boards_dir)

    def state(self) -> AppState:
        return AppState(self.state_path)

    def new_session(self, board_id: str) -> SessionLog:
        return SessionLog(board_id)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_context.py -v`
Expected: PASS (3 tests).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/context.py tests/test_context.py
git commit -m "feat: add AppContext for shared paths and factories"
```

---

## Task 14: Typer CLI

**Files:**
- Create: `bench_buddy/cli.py`
- Create: `bench_buddy/main.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `AppContext`, `Runner`, `generate_markdown`, `list_ports`.
- Produces: a Typer `app` with commands: `boards`, `ping`, `ssh-test`, `run`, `ports`, `report`, `tui`. `main.py` exposes `app_entry()` calling `cli.app()`.
- Uses Rich for output. `run` aborts dangerous commands unless `--yes` passed (CLI confirm uses `typer.confirm` when interactive; tests pass `--yes`).

- [ ] **Step 1: Write the failing tests**

`tests/test_cli.py`:
```python
from pathlib import Path

from typer.testing import CliRunner

from bench_buddy.cli import app, _set_root_for_tests
import bench_buddy.cli as cli_mod

runner = CliRunner()


def _setup(tmp_path: Path):
    boards = tmp_path / "boards"
    boards.mkdir()
    (boards / "a.yaml").write_text(
        "name: Alpha\nboard_id: a\nboard_type: t\nusername: u\n"
        "known_ips: [10.0.0.1]\n"
        "commands:\n  safe: { description: d, command: 'echo hi', dangerous: false }\n"
        "  boom: { description: d, command: 'sudo reboot', dangerous: true }\n"
    )
    _set_root_for_tests(tmp_path)


def test_boards_lists_profiles(tmp_path):
    _setup(tmp_path)
    result = runner.invoke(app, ["boards"])
    assert result.exit_code == 0
    assert "Alpha" in result.stdout


def test_ports_runs(tmp_path, monkeypatch):
    _setup(tmp_path)
    monkeypatch.setattr(cli_mod, "list_ports", lambda: [])
    result = runner.invoke(app, ["ports"])
    assert result.exit_code == 0


def test_ping_uses_injected(tmp_path, monkeypatch):
    _setup(tmp_path)
    from bench_buddy.connections.network import PingResult
    monkeypatch.setattr(cli_mod, "ping", lambda host, **k: PingResult(host=host, reachable=True))
    result = runner.invoke(app, ["ping", "a"])
    assert result.exit_code == 0
    assert "10.0.0.1" in result.stdout


def test_run_dangerous_requires_yes(tmp_path):
    _setup(tmp_path)
    result = runner.invoke(app, ["run", "a", "boom"])  # no --yes, no tty
    assert "dangerous" in result.stdout.lower()


def test_report_writes_markdown(tmp_path, monkeypatch):
    _setup(tmp_path)
    from bench_buddy.connections.network import PingResult
    monkeypatch.setattr(cli_mod, "ping", lambda host, **k: PingResult(host=host, reachable=True))
    result = runner.invoke(app, ["report", "a"])
    assert result.exit_code == 0
    assert "Bench Buddy Debug Report" in result.stdout
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_cli.py -v`
Expected: FAIL (no cli module).

- [ ] **Step 3: Implement CLI**

`bench_buddy/cli.py`:
```python
from __future__ import annotations

import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from bench_buddy.context import AppContext
from bench_buddy.connections.network import ping
from bench_buddy.connections.serial_conn import list_ports
from bench_buddy.logging.reports import generate_markdown
from bench_buddy.workflows.runner import Runner

app = typer.Typer(help="Bench Buddy - FPGA/embedded board bring-up helper.")
console = Console()

_TEST_ROOT: Optional[Path] = None


def _set_root_for_tests(root: Path) -> None:
    global _TEST_ROOT
    _TEST_ROOT = root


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


@app.command()
def ping(board_id: str) -> None:
    """Ping a board's known IPs."""
    ctx = _ctx()
    board = _get_board(ctx, board_id)
    runner = Runner(board, ctx.new_session(board_id), ctx.state())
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
def report(board_id: str) -> None:
    """Run quick checks and print a Markdown debug report."""
    ctx = _ctx()
    board = _get_board(ctx, board_id)
    session = ctx.new_session(board_id)
    runner = Runner(board, session, ctx.state())
    runner.ping_all()
    md = generate_markdown(session, board)
    out = session.save(ctx.logs_dir)
    console.print(md)
    console.print(f"\n[dim]Session log: {out}[/dim]")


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
def tui() -> None:
    """Launch the Textual TUI."""
    from bench_buddy.tui import run_tui
    run_tui(_TEST_ROOT)
```

`bench_buddy/main.py`:
```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_cli.py -v`
Expected: PASS (5 tests). Note: `test_run_dangerous_requires_yes` relies on no TTY in the test runner.

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/cli.py bench_buddy/main.py tests/test_cli.py
git commit -m "feat: add Typer CLI and entrypoint"
```

---

## Task 15: Textual TUI

**Files:**
- Create: `bench_buddy/tui.py`
- Test: `tests/test_tui.py`

**Interfaces:**
- Consumes: `AppContext`, `Runner`, `generate_markdown`, `list_ports`.
- Produces:
  - `class BenchBuddyApp(App)` with a board list (left), board details (main), an actions row, and a status log (bottom).
  - `def run_tui(root=None) -> None` — constructs `AppContext` and runs the app.
  - The app exposes pure helper methods that tests can call without a running terminal: `board_detail_text(board) -> str` and `action_labels() -> list[str]`.

- [ ] **Step 1: Write the failing tests**

`tests/test_tui.py`:
```python
from pathlib import Path

from bench_buddy.context import AppContext
from bench_buddy.tui import BenchBuddyApp, board_detail_text


def _ctx(tmp_path: Path) -> AppContext:
    boards = tmp_path / "boards"
    boards.mkdir()
    (boards / "a.yaml").write_text(
        "name: Alpha\nboard_id: a\nboard_type: t\nusername: u\n"
        "known_ips: [10.0.0.1]\nserial_baud: 115200\n"
    )
    return AppContext(tmp_path)


def test_board_detail_text_contains_key_fields(tmp_path):
    ctx = _ctx(tmp_path)
    board = ctx.registry().get("a")
    text = board_detail_text(board)
    assert "Alpha" in text
    assert "10.0.0.1" in text
    assert "115200" in text


def test_app_constructs_with_context(tmp_path):
    ctx = _ctx(tmp_path)
    app = BenchBuddyApp(ctx)
    assert app.context is ctx
    assert [b.board_id for b in app.boards] == ["a"]


async def test_app_runs_headless(tmp_path):
    ctx = _ctx(tmp_path)
    app = BenchBuddyApp(ctx)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.is_running
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_tui.py -v`
Expected: FAIL (no tui module). (If async test errors with "async def not natively supported", install `pytest-asyncio` OR rely on Textual's bundled test support; this plan uses Textual's `run_test()` which requires `pytest` to collect async — add `pytest-asyncio` to dev deps and `asyncio_mode = "auto"`.)

- [ ] **Step 3: Update dev deps for async tests, then implement TUI**

First add to `pyproject.toml` under `[project.optional-dependencies]`:
```toml
dev = ["pytest>=8.0", "pytest-asyncio>=0.23"]
```
And under `[tool.pytest.ini_options]` add:
```toml
asyncio_mode = "auto"
```

`bench_buddy/tui.py`:
```python
from __future__ import annotations

from pathlib import Path
from typing import Optional

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Footer, Header, ListItem, ListView, Label, Log, Static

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
        "Commands:",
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


class BenchBuddyApp(App):
    CSS = """
    #sidebar { width: 30; border: solid $accent; }
    #main { border: solid $accent; }
    #status { height: 10; border: solid $accent; }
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
                with Horizontal(id="actions"):
                    for key, label in ACTIONS:
                        yield Button(label, id=f"act-{key}")
        yield Log(id="status")
        yield Footer()

    def _log(self, msg: str) -> None:
        self.query_one("#status", Log).write_line(msg)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        bid = event.item.id.replace("board-", "")
        try:
            self.selected = self.registry.get(bid)
        except KeyError:
            return
        self.query_one("#details", Static).update(board_detail_text(self.selected))
        self._log(f"Selected {self.selected.name}")

    def on_button_pressed(self, event: Button.Pressed) -> None:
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python -m pytest tests/test_tui.py -v`
Expected: PASS (3 tests). If Textual widget import names differ in the installed version, adjust imports to match (Log/Static/ListView are stable in Textual ≥0.60).

- [ ] **Step 5: Commit**

```bash
git add bench_buddy/tui.py tests/test_tui.py pyproject.toml
git commit -m "feat: add Textual TUI dashboard"
```

---

## Task 16: README & full test run

**Files:**
- Create: `README.md`
- Test: full suite

**Interfaces:** none (docs + verification).

- [ ] **Step 1: Write the README**

`README.md` covering: what Bench Buddy is; install (`python -m pip install -e ".[dev]"`); run the TUI (`bench-buddy` or `bench-buddy tui`); CLI commands list; how to create a board profile (YAML schema + example); how to test ping/SSH; how to upload files; how serial logging works (`logs/<board_id>/<ts>_serial.log`); safety notes (no plaintext passwords, key/agent auth, dangerous-command confirmation, no cloud/db/accounts); and the future roadmap (desktop GUI, MCP server, real-time plotting, workflow templates, Vivado/Vitis artifact detection, Jupyter/PYNQ helpers, register map viewer, waveform/log parser, session replay timeline, encrypted credential storage).

- [ ] **Step 2: Run the full test suite**

Run: `python -m pytest -v`
Expected: PASS (all tests across all modules).

- [ ] **Step 3: Smoke-test the CLI**

Run: `python -m bench_buddy.main boards`
Expected: table listing kria_kr260, pynq_z2, raspberry_pi.

- [ ] **Step 4: Commit**

```bash
git add README.md
git commit -m "docs: add README with usage, safety notes, and roadmap"
```

---

## Self-Review

**Spec coverage:**
- Board profile system + Pydantic validation → Tasks 2, 3.
- Example profiles (Kria/PYNQ/Pi with realistic values + commands) → Task 3.
- Textual TUI (left list / main details / actions / status) → Task 15.
- Networking checks (ping, reachable, last good IP, tri-state) → Tasks 8, 12.
- SSH runner (Paramiko, key/agent, no plaintext pw, stdout/stderr, dangerous confirm) → Tasks 9, 12, 14.
- SFTP upload + verify + size → Tasks 10 (pure upload), 12b (runner `do_upload` + `SSHClient.open_sftp`, tested with injected SFTP), 14 (`upload` CLI command).
- Serial detect/open/baud/timestamp/log path → Task 11.
- Session logging (timestamp/board/action/target/result/error) → Task 5.
- Markdown report with required sections → Task 6.
- CLI commands (tui/boards/ping/ssh-test/run/ports/report) → Task 14.
- Safety constraints (no pw storage, key/agent, show command, confirm dangerous, no cloud/db/accounts/plugins) → Tasks 9, 12, 14; documented in Task 16.
- Project structure & tests → all tasks; tests per layer.
- README + roadmap → Task 16.

**Note on SFTP:** Task 10 delivers the pure `upload()` + verification; Task 12b adds `SSHClient.open_sftp()` and `Runner.do_upload` (tested with an injected fake SFTP, so still hardware-free); Task 14 exposes a `bench-buddy upload` CLI command. The only path not exercised by automated tests is Paramiko's real network transport, which requires a live board.

**Placeholder scan:** No TBD/TODO; every code step contains complete code.

**Type consistency:** `SessionLog.record(...)`, `Runner.run_saved_command(command_name, confirm, host=None, password=None)`, `ping(host, timeout, runner)`, `upload(sftp, local, remote)`, `SSHClient(host, username, port, password, client_factory)`, `AppContext(root)` names are consistent across tasks 5–16.
