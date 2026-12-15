import sqlite3

import pandas as pd
import pytest

from backend.database import (
    Database,
    DatabaseImportError,
    InvalidTableNameError,
    TableExistsError,
    TableNotFoundError,
    suggest_table_name,
    validate_table_name,
)


@pytest.fixture
def database(tmp_path):
    return Database(tmp_path / "data" / "datapilot-test.db")


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("sample_sales.csv", "sample_sales"),
        ("My Sales!.CSV", "my_sales"),
        ("2026sales.csv", "table_2026sales"),
        ("销售数据.csv", "dataset"),
        ("sqlite_master.csv", "dataset_sqlite_master"),
    ],
)
def test_suggests_safe_table_names(filename, expected):
    assert suggest_table_name(filename) == expected


@pytest.mark.parametrize(
    "name",
    ["", "1sales", "sales-data", "sales; DROP TABLE x", "sqlite_master", "é"],
)
def test_rejects_invalid_table_names(name):
    with pytest.raises(InvalidTableNameError):
        validate_table_name(name)


def test_import_list_schema_and_preview(database):
    frame = pd.DataFrame(
        {
            "region": ["华东", "华北"],
            "revenue": [120.5, 80.0],
            "note": ["ok", None],
        }
    )

    imported_rows = database.import_dataframe(frame, "sales")

    assert imported_rows == 2
    assert database.db_path.exists()
    assert database.list_tables() == ["sales"]
    schema = database.get_schema("sales")
    assert [column.name for column in schema] == ["region", "revenue", "note"]
    assert [column.data_type for column in schema] == ["TEXT", "REAL", "TEXT"]
    preview = database.preview_table("sales")
    assert preview.shape == (2, 3)
    assert preview.columns.tolist() == ["region", "revenue", "note"]
    assert pd.isna(preview.loc[1, "note"])


def test_duplicate_import_requires_explicit_overwrite(database):
    database.import_dataframe(pd.DataFrame({"value": [1, 2]}), "sales")

    with pytest.raises(TableExistsError, match="已存在"):
        database.import_dataframe(pd.DataFrame({"value": [99]}), "sales")

    assert database.preview_table("sales")["value"].tolist() == [1, 2]


def test_explicit_overwrite_replaces_old_data_and_schema(database):
    database.import_dataframe(pd.DataFrame({"old_value": [1, 2]}), "sales")

    database.import_dataframe(
        pd.DataFrame({"new_value": ["a"]}),
        "sales",
        overwrite=True,
    )

    assert database.preview_table("sales").to_dict("list") == {"new_value": ["a"]}
    assert [column.name for column in database.get_schema("sales")] == ["new_value"]


def test_quotes_special_but_safe_column_names(database):
    frame = pd.DataFrame({"regional revenue": [10], "select": [20]})

    database.import_dataframe(frame, "orders")

    assert database.preview_table("orders").columns.tolist() == [
        "regional revenue",
        "select",
    ]


def test_missing_table_errors_are_clear(database):
    with pytest.raises(TableNotFoundError):
        database.get_schema("missing")
    with pytest.raises(TableNotFoundError):
        database.preview_table("missing")


def test_rejects_empty_or_duplicate_dataframe_columns(database):
    with pytest.raises(DatabaseImportError):
        database.import_dataframe(pd.DataFrame(), "sales")
    with pytest.raises(DatabaseImportError):
        database.import_dataframe(pd.DataFrame([[1, 2]], columns=["A", "a"]), "sales")


def test_failed_new_import_rolls_back_without_leaving_table(
    database,
    monkeypatch,
):
    original_insert = Database._insert_rows

    def fail_after_write(*args, **kwargs):
        original_insert(*args, **kwargs)
        raise sqlite3.OperationalError("simulated import failure")

    monkeypatch.setattr(Database, "_insert_rows", staticmethod(fail_after_write))

    with pytest.raises(DatabaseImportError):
        database.import_dataframe(pd.DataFrame({"value": [1]}), "sales")

    assert database.list_tables() == []


def test_failed_overwrite_keeps_existing_table(database, monkeypatch):
    database.import_dataframe(pd.DataFrame({"value": [10, 20]}), "sales")
    original_insert = Database._insert_rows

    def fail_after_write(*args, **kwargs):
        original_insert(*args, **kwargs)
        raise sqlite3.OperationalError("simulated import failure")

    monkeypatch.setattr(Database, "_insert_rows", staticmethod(fail_after_write))

    with pytest.raises(DatabaseImportError):
        database.import_dataframe(
            pd.DataFrame({"replacement": ["bad"]}),
            "sales",
            overwrite=True,
        )

    assert database.list_tables() == ["sales"]
    assert database.preview_table("sales")["value"].tolist() == [10, 20]
