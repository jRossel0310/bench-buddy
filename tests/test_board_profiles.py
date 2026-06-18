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
