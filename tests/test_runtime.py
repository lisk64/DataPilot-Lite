import sys

from utils.runtime import (
    get_database_path,
    get_runtime_root,
    get_user_data_directory,
    is_packaged_app,
)


def test_source_run_uses_project_data_directory(monkeypatch, tmp_path):
    monkeypatch.delenv("DATAPILOT_DATA_DIR", raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)

    assert is_packaged_app() is False
    assert get_user_data_directory() is None
    assert get_runtime_root(tmp_path) == tmp_path
    assert get_database_path(tmp_path) == tmp_path / "data" / "datapilot.db"


def test_packaged_run_uses_local_app_data(monkeypatch, tmp_path):
    local_app_data = tmp_path / "local"
    monkeypatch.delenv("DATAPILOT_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local_app_data))
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    expected_root = local_app_data / "DataPilot Lite"
    assert is_packaged_app() is True
    assert get_user_data_directory() == expected_root
    assert get_runtime_root(tmp_path) == expected_root
    assert get_database_path(tmp_path) == expected_root / "data" / "datapilot.db"


def test_explicit_data_directory_overrides_source_and_packaged_paths(
    monkeypatch,
    tmp_path,
):
    override = tmp_path / "custom"
    monkeypatch.setenv("DATAPILOT_DATA_DIR", str(override))
    monkeypatch.setattr(sys, "frozen", True, raising=False)

    assert get_user_data_directory() == override.resolve()
    assert get_database_path(tmp_path) == override.resolve() / "data" / "datapilot.db"
