from pathlib import Path

from bench_buddy.context import AppContext
from bench_buddy.tui import BenchBuddyApp, board_detail_text


def _ctx(tmp_path: Path) -> AppContext:
    boards = tmp_path / "boards"
    boards.mkdir()
    (boards / "a.yaml").write_text(
        "name: Alpha\nboard_id: a\nboard_type: t\nusername: u\n"
        "known_ips: [10.0.0.1]\nserial_baud: 115200\n"
        "commands:\n  safe: { description: d, command: 'echo hi', dangerous: false }\n"
    )
    return AppContext(tmp_path)


def test_board_detail_text_contains_key_fields(tmp_path):
    ctx = _ctx(tmp_path)
    board = ctx.registry().get("a")
    text = board_detail_text(board)
    assert "Alpha" in text
    assert "10.0.0.1" in text
    assert "115200" in text


def test_app_constructs_with_context(tmp_path):
    ctx = _ctx(tmp_path)
    app = BenchBuddyApp(ctx)
    assert app.context is ctx
    assert [b.board_id for b in app.boards] == ["a"]


def test_action_labels(tmp_path):
    ctx = _ctx(tmp_path)
    app = BenchBuddyApp(ctx)
    labels = app.action_labels()
    assert "Ping IPs" in labels
    assert "Gen Report" in labels


async def test_app_runs_headless(tmp_path):
    ctx = _ctx(tmp_path)
    app = BenchBuddyApp(ctx)
    async with app.run_test() as pilot:
        await pilot.pause()
        assert app.is_running


async def test_selecting_board_repopulates_commands_without_duplicate_ids(tmp_path):
    # Two boards so selecting the second swaps the command list; selecting either
    # must not raise DuplicateIds from a not-yet-awaited clear().
    boards = tmp_path / "boards"
    boards.mkdir()
    (boards / "a.yaml").write_text(
        "name: Alpha\nboard_id: a\nboard_type: t\nusername: u\n"
        "commands:\n  safe: { description: d, command: 'echo hi' }\n"
    )
    (boards / "b.yaml").write_text(
        "name: Bravo\nboard_id: b\nboard_type: t\nusername: u\n"
        "commands:\n  other: { description: d, command: 'echo bye' }\n"
    )
    from bench_buddy.context import AppContext
    app = BenchBuddyApp(AppContext(tmp_path))
    async with app.run_test() as pilot:
        await pilot.pause()
        board_list = app.query_one("#board-list")
        board_list.focus()
        await pilot.press("enter")          # select highlighted board (index 0)
        await pilot.pause()
        assert app.is_running               # did not crash
        cmd_list = app.query_one("#cmd-list")
        item_ids = [c.id for c in cmd_list.children]
        assert item_ids == ["cmd-safe"]     # exactly one, no duplicates


def test_transfer_choices(tmp_path):
    boards = tmp_path / "boards"
    boards.mkdir()
    (boards / "a.yaml").write_text(
        "name: A\nboard_id: a\nboard_type: t\nusername: u\n"
        "transfers:\n  bit: { name: bit, remote_path: /home/u/x.bin }\n"
    )
    from bench_buddy.context import AppContext
    from bench_buddy.tui import transfer_choices
    board = AppContext(tmp_path).registry().get("a")
    assert transfer_choices(board) == [("bit", "/home/u/x.bin")]


def test_upload_action_in_labels(tmp_path):
    ctx = _ctx(tmp_path)
    app = BenchBuddyApp(ctx)
    assert "Upload" in app.action_labels()


class _FakeSerialPort:
    def __init__(self, *a, **k):
        self._lines = [b"hello board\n"]
    def readline(self):
        if self._lines:
            return self._lines.pop(0)
        return b""
    def write(self, data): pass
    def close(self): pass


def test_serial_action_in_labels(tmp_path):
    ctx = _ctx(tmp_path)
    app = BenchBuddyApp(ctx)
    assert "Serial" in app.action_labels()


async def test_serial_screen_streams(tmp_path):
    from bench_buddy.tui import SerialScreen
    ctx = _ctx(tmp_path)
    board = ctx.registry().get("a")
    app = BenchBuddyApp(ctx)
    async with app.run_test() as pilot:
        screen = SerialScreen(
            board, ctx.logs_dir, port="COM_TEST",
            serial_factory=_FakeSerialPort,
        )
        await app.push_screen(screen)
        await pilot.pause()
        for _ in range(20):
            await pilot.pause(0.05)
            lines = screen.query_one("#serial-log").lines
            if any("hello board" in str(line) for line in lines):
                break
        screen.close_session()
        joined = "\n".join(str(l) for l in screen.query_one("#serial-log").lines)
        assert "hello board" in joined
