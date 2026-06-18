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
