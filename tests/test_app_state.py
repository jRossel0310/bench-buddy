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
