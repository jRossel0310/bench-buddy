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
