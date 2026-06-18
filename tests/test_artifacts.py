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
