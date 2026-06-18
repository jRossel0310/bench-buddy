from __future__ import annotations

from typing import Callable, Optional

from bench_buddy.config.models import BoardProfile, Command, TransferTarget
from bench_buddy.connections.network import PingResult, ping as _ping
from bench_buddy.connections.serial_conn import PortInfo, list_ports
from bench_buddy.connections.sftp import TransferResult, upload
from bench_buddy.connections.ssh import CommandResult, SSHClient
from bench_buddy.logging.session import SessionLog
from bench_buddy.state.app_state import AppState


class Runner:
    def __init__(
        self,
        board: BoardProfile,
        session: SessionLog,
        state: AppState,
        *,
        ssh_factory: Optional[Callable[..., SSHClient]] = None,
        ping_fn: Optional[Callable[..., PingResult]] = None,
    ):
        self.board = board
        self.session = session
        self.state = state
        # Resolve the module globals at call time so tests can monkeypatch them.
        self._ssh_factory = ssh_factory or SSHClient
        self._ping = ping_fn or _ping

    def resolve_host(self, explicit: Optional[str]) -> Optional[str]:
        if explicit:
            return explicit
        last = self.state.get_last_good_ip(self.board.board_id)
        if last:
            return last
        return self.board.known_ips[0] if self.board.known_ips else None

    def ping_all(self) -> list[PingResult]:
        results: list[PingResult] = []
        last_good: Optional[str] = None
        for host in self.board.known_ips:
            res = self._ping(host)
            results.append(res)
            self.session.record(
                "ping", target=host,
                result="reachable" if res.reachable else "",
                error="" if res.reachable else "unreachable",
            )
            if res.reachable:
                last_good = host
        if last_good:
            self.state.set_last_good_ip(self.board.board_id, last_good)
        return results

    def ssh_test(self, host: Optional[str] = None) -> bool:
        target = self.resolve_host(host)
        if target is None:
            self.session.record("ssh_test", error="no host available")
            return False
        client = self._ssh_factory(
            host=target, username=self.board.username, port=self.board.ssh_port,
        )
        ok = client.test_connection()
        self.session.record(
            "ssh_test", target=target,
            result="ssh ok" if ok else "",
            error="" if ok else "ssh failed",
        )
        if ok:
            self.state.set_last_good_ip(self.board.board_id, target)
        return ok

    def run_saved_command(
        self,
        command_name: str,
        confirm: Callable[[Command], bool],
        host: Optional[str] = None,
        password: Optional[str] = None,
    ) -> Optional[CommandResult]:
        cmd = self.board.commands.get(command_name)
        if cmd is None:
            self.session.record("run_command", target=command_name, error="unknown command")
            return None
        if cmd.dangerous and not confirm(cmd):
            self.session.record("run_command", target=cmd.command, result="aborted (dangerous, not confirmed)")
            return None
        target = self.resolve_host(host)
        if target is None:
            self.session.record("run_command", target=cmd.command, error="no host available")
            return None
        client = self._ssh_factory(
            host=target, username=self.board.username, port=self.board.ssh_port, password=password,
        )
        try:
            res = client.run_command(cmd.command)
        except Exception as exc:  # noqa: BLE001
            self.session.record("run_command", target=cmd.command, error=str(exc))
            return None
        finally:
            client.close()
        summary = res.stdout.strip() or res.stderr.strip() or f"exit {res.exit_status}"
        self.session.record(
            "run_command", target=cmd.command,
            result=summary[:500],
            error=res.stderr.strip()[:500] if res.exit_status != 0 else "",
        )
        return res

    def resolve_transfer(self, name: str) -> TransferTarget:
        return self.board.transfers[name]

    def do_upload(
        self,
        local_path: str,
        remote_path: Optional[str] = None,
        host: Optional[str] = None,
        password: Optional[str] = None,
        sftp_factory: Optional[Callable[..., object]] = None,
        target: Optional[TransferTarget] = None,
    ) -> Optional[TransferResult]:
        if remote_path is None and target is not None:
            remote_path = target.remote_path
        if remote_path is None:
            self.session.record("upload", error="no remote path (pass remote_path or target)")
            return None
        host_target = self.resolve_host(host)
        if host_target is None:
            self.session.record("upload", target=remote_path, error="no host available")
            return None
        client = self._ssh_factory(
            host=host_target, username=self.board.username, port=self.board.ssh_port, password=password,
        )
        try:
            sftp = sftp_factory(client) if sftp_factory else client.open_sftp()
            result = upload(sftp, local_path, remote_path)
        except FileNotFoundError as exc:
            self.session.record("upload", target=remote_path, error=f"local not found: {exc}")
            return None
        except Exception as exc:  # noqa: BLE001
            self.session.record("upload", target=remote_path, error=str(exc))
            return None
        finally:
            client.close()
        self.session.record(
            "upload",
            target=f"{host_target}:{remote_path}",
            result=f"{'verified' if result.verified else 'UNVERIFIED'} {result.size_bytes} bytes",
            error="" if result.verified else "remote file not found after upload",
        )
        return result

    def detect_ports(self) -> list[PortInfo]:
        ports = list_ports()
        self.session.record("ports", result=f"{len(ports)} port(s)")
        return ports
