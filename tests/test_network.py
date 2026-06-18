from bench_buddy.connections import network
from bench_buddy.connections.network import ping, PingResult


def test_ping_success_via_injected_runner():
    res = ping("192.168.1.2", runner=lambda cmd: (0, "Reply from 192.168.1.2 time=1ms"))
    assert isinstance(res, PingResult)
    assert res.reachable is True
    assert res.host == "192.168.1.2"


def test_ping_failure_via_injected_runner():
    res = ping("10.0.0.9", runner=lambda cmd: (1, "Request timed out."))
    assert res.reachable is False


def test_ping_runner_exception_is_unreachable():
    def boom(cmd):
        raise OSError("ping not found")

    res = ping("x", runner=boom)
    assert res.reachable is False
    assert "ping not found" in res.raw


def test_ping_cmd_contains_host():
    cmd = network._ping_cmd("192.168.1.2", 2.0)
    assert "192.168.1.2" in cmd
    assert cmd[0] == "ping"
