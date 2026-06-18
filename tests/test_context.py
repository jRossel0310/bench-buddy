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
