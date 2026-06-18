from bench_buddy.connections.ssh import SSHClient, CommandResult


class _FakeChannel:
    def __init__(self, status): self._status = status
    def recv_exit_status(self): return self._status


class _FakeStream:
    def __init__(self, data, status=0):
        self._data = data.encode()
        self.channel = _FakeChannel(status)
    def read(self): return self._data


class _FakeClient:
    def __init__(self):
        self.connected_kwargs = None
        self.closed = False
    def set_missing_host_key_policy(self, policy): self.policy = policy
    def connect(self, **kwargs): self.connected_kwargs = kwargs
    def exec_command(self, command):
        self._last = command
        return None, _FakeStream("OUT", 0), _FakeStream("ERR", 0)
    def close(self): self.closed = True


def test_connect_passes_host_user_port():
    fake = _FakeClient()
    c = SSHClient("192.168.1.2", "ubuntu", port=2222, client_factory=lambda: fake)
    c.connect()
    assert fake.connected_kwargs["hostname"] == "192.168.1.2"
    assert fake.connected_kwargs["username"] == "ubuntu"
    assert fake.connected_kwargs["port"] == 2222
    assert fake.connected_kwargs["allow_agent"] is True
    assert fake.connected_kwargs["look_for_keys"] is True


def test_no_password_key_when_password_none():
    fake = _FakeClient()
    c = SSHClient("h", "u", client_factory=lambda: fake)
    c.connect()
    assert "password" not in fake.connected_kwargs


def test_password_passed_when_provided():
    fake = _FakeClient()
    c = SSHClient("h", "u", password="secret", client_factory=lambda: fake)
    c.connect()
    assert fake.connected_kwargs["password"] == "secret"


def test_run_command_returns_streams():
    fake = _FakeClient()
    c = SSHClient("h", "u", client_factory=lambda: fake)
    c.connect()
    res = c.run_command("ip -br addr")
    assert isinstance(res, CommandResult)
    assert res.stdout == "OUT"
    assert res.stderr == "ERR"
    assert res.exit_status == 0


def test_test_connection_true_on_success():
    fake = _FakeClient()
    c = SSHClient("h", "u", client_factory=lambda: fake)
    assert c.test_connection() is True
