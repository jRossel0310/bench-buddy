from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, field_validator


class BoardConfigError(Exception):
    """Raised when a board profile cannot be loaded or validated."""


class Command(BaseModel):
    description: str = ""
    command: str
    dangerous: bool = False


class TransferTarget(BaseModel):
    name: str
    local_path: Optional[str] = None
    remote_path: str


class BoardProfile(BaseModel):
    name: str
    board_id: str
    board_type: str
    username: str
    known_ips: list[str] = Field(default_factory=list)
    ssh_port: int = 22
    serial_baud: int = 115200
    preferred_serial_ports: list[str] = Field(default_factory=list)
    remote_paths: dict[str, str] = Field(default_factory=dict)
    commands: dict[str, Command] = Field(default_factory=dict)
    transfers: dict[str, TransferTarget] = Field(default_factory=dict)
    artifacts_dir: Optional[str] = None
    notes: str = ""

    @field_validator("name", "board_id", "board_type", "username")
    @classmethod
    def _non_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must not be empty")
        return v

    @field_validator("ssh_port")
    @classmethod
    def _valid_port(cls, v: int) -> int:
        if not (1 <= v <= 65535):
            raise ValueError("ssh_port must be between 1 and 65535")
        return v

    @field_validator("serial_baud")
    @classmethod
    def _valid_baud(cls, v: int) -> int:
        if v <= 0:
            raise ValueError("serial_baud must be positive")
        return v
