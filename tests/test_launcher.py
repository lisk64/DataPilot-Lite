import sys

import pytest

import launcher


def test_chooses_valid_port_and_health_check_handles_closed_port():
    port = launcher.choose_available_port()

    assert 1 <= port <= 65535
    assert launcher.is_server_ready(port) is False


def test_builds_source_worker_command():
    command = launcher.worker_command(8765)

    assert command[0] == sys.executable
    assert command[-2:] == ["--port", "8765"]
    assert "--server-worker" in command
    assert "--port" in command
    assert command[command.index("--port") + 1] == "8765"


def test_builds_frozen_worker_command(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    assert launcher.worker_command(8765) == [
        sys.executable,
        "--server-worker",
        "--port",
        "8765",
    ]


def test_worker_environment_removes_parent_pyinstaller_state(monkeypatch):
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "parent.exe")
    monkeypatch.setenv("_PYI_PARENT_PROCESS_LEVEL", "1")
    monkeypatch.setenv("DATAPILOT_DATA_DIR", "kept")

    environment = launcher.worker_environment()

    assert "_PYI_ARCHIVE_FILE" not in environment
    assert "_PYI_PARENT_PROCESS_LEVEL" not in environment
    assert environment["DATAPILOT_DATA_DIR"] == "kept"


@pytest.mark.parametrize("arguments", [[], ["--port"], ["--port", "x"]])
def test_rejects_missing_or_invalid_worker_port(arguments):
    with pytest.raises(SystemExit):
        launcher._parse_worker_port(arguments)
