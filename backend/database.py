"""Local SQLite storage and dataset table management."""

from __future__ import annotations

import re
import sqlite3
import uuid
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd
from pandas.api import types as pandas_types


_TABLE_NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


class DatabaseError(Exception):
    """Base exception for database operations shown to the user."""


class InvalidTableNameError(DatabaseError):
    """Raised when a requested table name is not safe."""


class TableExistsError(DatabaseError):
    """Raised when importing would replace an existing table by accident."""


class TableNotFoundError(DatabaseError):
    """Raised when a requested table does not exist."""


class DatabaseImportError(DatabaseError):
    """Raised when data cannot be imported into SQLite."""


@dataclass(frozen=True)
class ColumnInfo:
    """SQLite column metadata displayed in the schema view."""

    name: str
    data_type: str
    not_null: bool
    primary_key: bool


def suggest_table_name(filename: str) -> str:
    """Derive a conservative table name from an uploaded filename."""

    stem = Path(filename).stem.lower()
    normalized = "".join(
        character if (character.isascii() and character.isalnum()) else "_"
        for character in stem
    )
    normalized = re.sub(r"_+", "_", normalized).strip("_")[:63]

    if not normalized:
        normalized = "dataset"
    if normalized[0].isdigit():
        normalized = f"table_{normalized}"[:63]
    if normalized.startswith("sqlite_"):
        normalized = f"dataset_{normalized}"[:63]
    return normalized


def validate_table_name(table_name: str) -> str:
    """Validate a table name and return it unchanged."""

    if not isinstance(table_name, str) or not _TABLE_NAME_PATTERN.fullmatch(table_name):
        raise InvalidTableNameError(
            "表名必须以英文字母或下划线开头，只能包含英文字母、数字和下划线，最长 63 个字符。"
        )
    if table_name.lower().startswith("sqlite_"):
        raise InvalidTableNameError("表名不能以 sqlite_ 开头，这是 SQLite 保留前缀。")
    return table_name


def _quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _sqlite_type_for_series(series: pd.Series) -> str:
    if pandas_types.is_bool_dtype(series.dtype) or pandas_types.is_integer_dtype(
        series.dtype
    ):
        return "INTEGER"
    if pandas_types.is_float_dtype(series.dtype):
        return "REAL"
    if pandas_types.is_datetime64_any_dtype(series.dtype):
        return "TEXT"
    return "TEXT"


def _to_sqlite_value(value: Any) -> Any:
    """Convert Pandas/NumPy scalar values to values supported by sqlite3."""

    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat(sep=" ")
    if isinstance(value, pd.Timedelta):
        return str(value)
    if hasattr(value, "item") and not isinstance(value, (str, bytes, bytearray)):
        converted = value.item()
        if converted is not value:
            return _to_sqlite_value(converted)
    if isinstance(value, float):
        return None if value != value else value
    if isinstance(value, (bool, int, str, bytes)):
        return value

    try:
        if bool(pd.isna(value)):
            return None
    except (TypeError, ValueError):
        pass
    return str(value)


class Database:
    """Small SQLite repository used by the Streamlit application."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.db_path, timeout=5)

    def _find_existing_table(
        self,
        connection: sqlite3.Connection,
        table_name: str,
    ) -> str | None:
        row = connection.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table' AND name = ? COLLATE NOCASE
            """,
            (table_name,),
        ).fetchone()
        return None if row is None else row[0]

    def list_tables(self) -> list[str]:
        """Return user-created tables sorted by name."""

        if not self.db_path.exists():
            return []

        with closing(self._connect()) as connection:
            rows = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
            ).fetchall()
        return [name for (name,) in rows if not name.startswith("sqlite_")]

    def import_dataframe(
        self,
        dataframe: pd.DataFrame,
        table_name: str,
        *,
        overwrite: bool = False,
    ) -> int:
        """Import a DataFrame atomically and return the number of imported rows."""

        validated_name = validate_table_name(table_name)
        if not isinstance(dataframe, pd.DataFrame):
            raise DatabaseImportError("导入内容必须是 Pandas DataFrame。")
        if dataframe.empty or len(dataframe.columns) == 0:
            raise DatabaseImportError("没有可导入的数据行。")

        column_names = [str(column) for column in dataframe.columns]
        folded_names = [name.casefold() for name in column_names]
        if (
            any(not name or "\x00" in name for name in column_names)
            or len(folded_names) != len(set(folded_names))
        ):
            raise DatabaseImportError("数据列名不能为空、包含空字符或重复。")

        prepared = dataframe.copy()
        prepared.columns = column_names
        staging_name = f"_datapilot_stage_{uuid.uuid4().hex}"

        with closing(self._connect()) as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                existing_name = self._find_existing_table(connection, validated_name)
                if existing_name is not None and not overwrite:
                    raise TableExistsError(
                        f"表 {existing_name} 已存在。请使用新表名，或明确选择覆盖。"
                    )

                column_definitions = ", ".join(
                    f"{_quote_identifier(column)} {_sqlite_type_for_series(prepared[column])}"
                    for column in column_names
                )
                connection.execute(
                    f"CREATE TABLE {_quote_identifier(staging_name)} "
                    f"({column_definitions})"
                )
                self._insert_rows(connection, staging_name, column_names, prepared)
                if existing_name is not None:
                    connection.execute(
                        f"DROP TABLE {_quote_identifier(existing_name)}"
                    )
                connection.execute(
                    f"ALTER TABLE {_quote_identifier(staging_name)} "
                    f"RENAME TO {_quote_identifier(validated_name)}"
                )
                connection.commit()
            except DatabaseError:
                connection.rollback()
                raise
            except (sqlite3.Error, ValueError, TypeError, OverflowError) as exc:
                connection.rollback()
                raise DatabaseImportError(
                    "数据导入失败，原数据库内容未被修改。"
                ) from exc

        return len(prepared)

    @staticmethod
    def _insert_rows(
        connection: sqlite3.Connection,
        table_name: str,
        columns: list[str],
        dataframe: pd.DataFrame,
    ) -> None:
        column_list = ", ".join(_quote_identifier(column) for column in columns)
        placeholders = ", ".join("?" for _ in columns)
        statement = (
            f"INSERT INTO {_quote_identifier(table_name)} ({column_list}) "
            f"VALUES ({placeholders})"
        )
        rows = (
            tuple(_to_sqlite_value(value) for value in row)
            for row in dataframe.itertuples(index=False, name=None)
        )
        connection.executemany(statement, rows)

    def get_schema(self, table_name: str) -> list[ColumnInfo]:
        """Return column definitions for an existing table."""

        validate_table_name(table_name)
        if not self.db_path.exists():
            raise TableNotFoundError(f"表 {table_name} 不存在。")

        with closing(self._connect()) as connection:
            actual_name = self._find_existing_table(connection, table_name)
            if actual_name is None:
                raise TableNotFoundError(f"表 {table_name} 不存在。")
            rows = connection.execute(
                """
                SELECT name, type, "notnull", pk
                FROM pragma_table_info(?)
                ORDER BY cid
                """,
                (actual_name,),
            ).fetchall()

        return [
            ColumnInfo(
                name=name,
                data_type=data_type or "",
                not_null=bool(not_null),
                primary_key=bool(primary_key),
            )
            for name, data_type, not_null, primary_key in rows
        ]

    def preview_table(self, table_name: str, *, limit: int = 100) -> pd.DataFrame:
        """Return at most ``limit`` rows from an existing table."""

        validate_table_name(table_name)
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 1000:
            raise DatabaseError("预览行数必须是 1 到 1000 之间的整数。")
        if not self.db_path.exists():
            raise TableNotFoundError(f"表 {table_name} 不存在。")

        with closing(self._connect()) as connection:
            actual_name = self._find_existing_table(connection, table_name)
            if actual_name is None:
                raise TableNotFoundError(f"表 {table_name} 不存在。")
            return pd.read_sql_query(
                f"SELECT * FROM {_quote_identifier(actual_name)} LIMIT ?",
                connection,
                params=(limit,),
            )
