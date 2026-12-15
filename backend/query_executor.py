"""Safe execution of user-authored, read-only SQLite queries."""

from __future__ import annotations

import re
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import pandas as pd


DEFAULT_MAX_ROWS = 1000

_ALLOWED_KEYWORDS = frozenset({"SELECT", "WITH"})
_ALLOWED_AUTHORIZER_ACTIONS = frozenset(
    {
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        sqlite3.SQLITE_RECURSIVE,
    }
)
_DENIED_FUNCTIONS = frozenset({"load_extension", "writefile", "readfile", "edit"})


class QueryError(Exception):
    """Base exception for errors that can be shown in the SQL editor."""


class QueryRejectedError(QueryError):
    """Raised when SQL violates the read-only query policy."""


class QueryExecutionError(QueryError):
    """Raised when valid-looking read-only SQL cannot be executed."""


@dataclass(frozen=True)
class QueryResult:
    """A bounded query result and the status needed to display it."""

    dataframe: pd.DataFrame
    truncated: bool
    elapsed_ms: float

    @property
    def row_count(self) -> int:
        return len(self.dataframe)

    @property
    def column_count(self) -> int:
        return len(self.dataframe.columns)


def _leading_keyword(sql: str) -> str:
    """Return the first SQL keyword after leading whitespace and comments."""

    position = 0
    length = len(sql)
    while position < length:
        while position < length and sql[position].isspace():
            position += 1

        if sql.startswith("--", position):
            newline = sql.find("\n", position + 2)
            if newline == -1:
                return ""
            position = newline + 1
            continue

        if sql.startswith("/*", position):
            comment_end = sql.find("*/", position + 2)
            if comment_end == -1:
                raise QueryExecutionError("SQL 格式错误：块注释没有闭合。")
            position = comment_end + 2
            continue

        break

    match = re.match(r"[A-Za-z]+", sql[position:])
    return "" if match is None else match.group(0).upper()


def _unique_column_names(raw_names: tuple[str, ...]) -> list[str]:
    names: list[str] = []
    used: set[str] = set()
    for position, raw_name in enumerate(raw_names, start=1):
        base = raw_name or f"column_{position}"
        candidate = base
        suffix = 2
        while candidate.casefold() in used:
            candidate = f"{base}_{suffix}"
            suffix += 1
        used.add(candidate.casefold())
        names.append(candidate)
    return names


class QueryExecutor:
    """Execute one read-only SQL statement against a local SQLite database."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        max_rows: int = DEFAULT_MAX_ROWS,
    ) -> None:
        if not isinstance(max_rows, int) or isinstance(max_rows, bool) or max_rows < 1:
            raise ValueError("max_rows must be a positive integer")
        self.db_path = Path(db_path)
        self.max_rows = max_rows

    def _authorizer(
        self,
        action: int,
        arg1: str | None,
        arg2: str | None,
        db_name: str | None,
        trigger_or_view: str | None,
    ) -> int:
        del arg1, db_name, trigger_or_view
        if action not in _ALLOWED_AUTHORIZER_ACTIONS:
            return sqlite3.SQLITE_DENY
        if (
            action == sqlite3.SQLITE_FUNCTION
            and arg2 is not None
            and arg2.casefold() in _DENIED_FUNCTIONS
        ):
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def execute(self, sql: str) -> QueryResult:
        """Validate, execute, and fetch a bounded read-only result."""

        if not isinstance(sql, str) or not sql.strip():
            raise QueryExecutionError("请输入 SQL 查询。")

        keyword = _leading_keyword(sql)
        if not keyword:
            raise QueryExecutionError("请输入 SQL 查询。")
        if keyword not in _ALLOWED_KEYWORDS:
            raise QueryRejectedError(
                "仅允许以 SELECT 或只读 WITH 开头的查询；写操作和其他语句已被拒绝。"
            )
        if not self.db_path.is_file():
            raise QueryExecutionError("本地数据库不存在，请先导入 CSV 数据。")

        started_at = time.perf_counter()
        uri = f"{self.db_path.resolve().as_uri()}?mode=ro"
        try:
            with closing(sqlite3.connect(uri, uri=True)) as connection:
                # query_only is connection-local; the authorizer is the final gate.
                connection.execute("PRAGMA query_only = ON")
                connection.set_authorizer(self._authorizer)
                try:
                    cursor = connection.execute(sql)
                    description = cursor.description
                    if description is None:
                        raise QueryRejectedError("该语句没有返回查询结果。")
                    names = _unique_column_names(
                        tuple(str(column[0]) for column in description)
                    )
                    rows = cursor.fetchmany(self.max_rows + 1)
                    cursor.close()
                except sqlite3.ProgrammingError as exc:
                    message = str(exc).casefold()
                    if "one statement at a time" in message:
                        raise QueryRejectedError("一次只能执行一条 SQL 查询。") from exc
                    raise QueryExecutionError(f"SQL 执行失败：{exc}") from exc
                except sqlite3.DatabaseError as exc:
                    message = str(exc).casefold()
                    if "not authorized" in message or "not authorised" in message:
                        raise QueryRejectedError(
                            "该 SQL 包含不允许的操作或函数，仅支持只读查询。"
                        ) from exc
                    raise QueryExecutionError(f"SQL 执行失败：{exc}") from exc
        except QueryError:
            raise
        except sqlite3.Error as exc:
            raise QueryExecutionError(f"无法打开只读数据库：{exc}") from exc

        truncated = len(rows) > self.max_rows
        visible_rows = rows[: self.max_rows]
        dataframe = pd.DataFrame(visible_rows, columns=names)
        elapsed_ms = (time.perf_counter() - started_at) * 1000
        return QueryResult(
            dataframe=dataframe,
            truncated=truncated,
            elapsed_ms=elapsed_ms,
        )
