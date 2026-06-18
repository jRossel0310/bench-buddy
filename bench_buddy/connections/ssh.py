from __future__ import annotations

from typing import Callable, Optional

import paramiko
from pydantic import BaseModel


class CommandResult(BaseModel):
    exit_status: int
    stdout: str
    stderr: str


class SSHClient:
    def __init__(
        self,
        host: str,
        username: str,
        port: int = 22,
        password: Optional[str] = None,
        timeout: float = 10.0,
        client_factory: Callable[[], "paramiko.SSHClient"] = paramiko.SSHClient,
    ):
        self.host = host
        self.username = username
        self.port = port
        self._password = password
        self._timeout = timeout
        self._client_factory = client_factory
        self._client = None

    def connect(self) -> None:
        client = self._client_factory()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs = dict(
            hostname=self.host,
            username=self.username,
            port=self.port,
            timeout=self._timeout,
            allow_agent=True,
            look_for_keys=True,
        )
        if self._password is not None:
            kwargs["password"] = self._password
        client.connect(**kwargs)
        self._client = client

    def run_command(self, command: str) -> CommandResult:
        if self._client is None:
            self.connect()
        _stdin, stdout, stderr = self._client.exec_command(command)
        out = stdout.read().decode(errors="replace")
        err = stderr.read().decode(errors="replace")
        status = stdout.channel.recv_exit_status()
        return CommandResult(exit_status=status, stdout=out, stderr=err)

    def open_sftp(self):
        if self._client is None:
            self.connect()
        return self._client.open_sftp()

    def test_connection(self) -> bool:
        try:
            self.connect()
            res = self.run_command("echo bench_buddy_ok")
            return res.exit_status == 0
        except Exception:
            return False
        finally:
            self.close()

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None
