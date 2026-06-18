from __future__ import annotations


def scaffold_yaml(
    board_id: str,
    name: str = "",
    board_type: str = "",
    username: str = "",
    known_ips: list[str] | None = None,
    ssh_port: int = 22,
    serial_baud: int = 115200,
) -> str:
    ips = known_ips or []
    ip_lines = "\n".join(f"  - {ip}" for ip in ips) if ips else "  - 192.168.1.10"
    user = username or "user"
    return f"""\
name: {name or board_id}
board_id: {board_id}
board_type: {board_type or "embedded-linux"}
username: {user}
known_ips:
{ip_lines}
ssh_port: {ssh_port}
serial_baud: {serial_baud}
preferred_serial_ports: []
remote_paths:
  home: /home/{user}

# artifacts_dir: C:/path/to/build/outputs   # where .bit/.bit.bin/.xsa live

# commands:
#   check_network:
#     description: Show network interfaces
#     command: ip -br addr
#     dangerous: false
#   reboot:
#     description: Reboot the board
#     command: sudo reboot
#     dangerous: true

# transfers:
#   bitstream:
#     name: bitstream
#     local_path: null
#     remote_path: /home/{user}/design.bit.bin

notes: ""
"""
