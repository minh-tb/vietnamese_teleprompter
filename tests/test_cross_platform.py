from pathlib import Path
from unittest.mock import patch

from backend.main import resolve_launch_port
from backend.paths import user_data_root

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_user_data_root_per_platform():
    home = Path("/Users/tester")
    assert user_data_root("darwin", {}, home, frozen=True) == (
        home / "Library" / "Application Support" / "CueStudio"
    )
    assert user_data_root("win32", {"LOCALAPPDATA": r"C:\Users\tester\AppData\Local"}, home, frozen=True) == (
        Path(r"C:\Users\tester\AppData\Local") / "CueStudio"
    )
    assert user_data_root("linux", {"XDG_DATA_HOME": "/tmp/xdg"}, home, frozen=True) == (
        Path("/tmp/xdg") / "CueStudio"
    )
    assert user_data_root("darwin", {"TELEPROMPTER_DATA_DIR": "/custom/cue"}, home, frozen=True) == (
        Path("/custom/cue")
    )


def test_resolve_launch_port_behavior():
    with patch("backend.main._can_bind", return_value=True):
        assert resolve_launch_port("127.0.0.1", 8765, False) == (8765, False)

    with (
        patch("backend.main._can_bind", return_value=False),
        patch("backend.main._is_cue_studio_running", return_value=True),
    ):
        assert resolve_launch_port("127.0.0.1", 8765, False) == (8765, True)

    with (
        patch("backend.main._can_bind", side_effect=[False, False, True]),
        patch("backend.main._is_cue_studio_running", return_value=False),
    ):
        assert resolve_launch_port("127.0.0.1", 8765, False) == (8767, False)

    with patch("backend.main._can_bind", return_value=False):
        assert resolve_launch_port("127.0.0.1", 8765, True) == (8765, False)


def test_unix_launchers_exist_use_lf_and_are_portable():
    for name in ("setup.sh", "start.sh", "Start Teleprompter.command"):
        raw = (PROJECT_ROOT / name).read_bytes()
        assert b"\r\n" not in raw, f"{name} must use LF line endings"
        text = raw.decode("utf-8")
        assert text.startswith("#!/usr/bin/env bash\n")
        assert "d:\\teleprompter" not in text.lower()
        assert "c:\\users\\" not in text.lower()
