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
