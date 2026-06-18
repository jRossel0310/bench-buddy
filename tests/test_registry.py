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
