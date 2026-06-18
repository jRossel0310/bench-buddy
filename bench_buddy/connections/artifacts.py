from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel


class ArtifactInfo(BaseModel):
    path: str
    size_bytes: int
    mtime: float


def find_artifacts(
    root: str | Path,
    patterns: tuple[str, ...] = (".bit", ".bit.bin", ".xsa"),
) -> list[ArtifactInfo]:
    root = Path(root)
    if not root.is_dir():
        return []
    lowered = tuple(p.lower() for p in patterns)
    out: list[ArtifactInfo] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        name = path.name.lower()
        if name.endswith(lowered):
            st = path.stat()
            out.append(ArtifactInfo(path=str(path), size_bytes=st.st_size, mtime=st.st_mtime))
    out.sort(key=lambda a: a.mtime, reverse=True)
    return out
