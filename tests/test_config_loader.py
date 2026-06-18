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
