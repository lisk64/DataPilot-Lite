import hashlib

import pandas as pd
import pytest

from backend.database import Database
from backend.query_executor import (
    QueryExecutionError,
    QueryExecutor,
    QueryRejectedError,
)


@pytest.fixture
def sales_database(tmp_path):
    db_path = tmp_path / "folder with spaces" / "sales.db"
    database = Database(db_path)
    database.import_dataframe(
        pd.DataFrame(
            {
                "id": [1, 2, 3, 4],
                "product": ["Laptop", "Monitor", "Laptop", "Keyboard"],
                "region": ["East", "North", "South", "East"],
                "revenue": [1200.5, 450.0, 1800.75, 180.0],
            }
        ),
        "sales",
    )
    return db_path


def test_executes_select_with_ordering_and_limits(sales_database):
    result = QueryExecutor(sales_database).execute(
        "SELECT id, product, revenue FROM sales ORDER BY revenue DESC LIMIT 2;"
    )

    assert result.dataframe.columns.tolist() == ["id", "product", "revenue"]
    assert result.dataframe["product"].tolist() == ["Laptop", "Laptop"]
    assert result.row_count == 2
    assert result.column_count == 3
    assert result.truncated is False
    assert result.elapsed_ms >= 0


def test_executes_aggregate_query(sales_database):
    result = QueryExecutor(sales_database).execute(
        """
        SELECT product, SUM(revenue) AS total_revenue
        FROM sales
        GROUP BY product
        ORDER BY total_revenue DESC
        """
    )

    assert result.dataframe["product"].tolist() == [
        "Laptop",
        "Monitor",
        "Keyboard",
    ]
    assert result.dataframe.loc[0, "total_revenue"] == pytest.approx(3001.25)


def test_allows_read_only_common_table_expression(sales_database):
    result = QueryExecutor(sales_database).execute(
        """
        WITH selected AS (
            SELECT region, revenue FROM sales WHERE revenue >= 450
        )
        SELECT region, COUNT(*) AS records FROM selected GROUP BY region
        """
    )

    assert set(result.dataframe["region"]) == {"East", "North", "South"}
    assert result.row_count == 3


def test_allows_recursive_read_only_expression(sales_database):
    result = QueryExecutor(sales_database).execute(
        """
        WITH RECURSIVE numbers(n) AS (
            SELECT 1
            UNION ALL
            SELECT n + 1 FROM numbers WHERE n < 3
        )
        SELECT n FROM numbers ORDER BY n
        """
    )

    assert result.dataframe["n"].tolist() == [1, 2, 3]


def test_ignores_keywords_inside_comments_and_string_literals(sales_database):
    result = QueryExecutor(sales_database).execute(
        """
        -- DELETE FROM sales;
        /* DROP TABLE sales; */
        SELECT 'DELETE; DROP TABLE sales' AS note, COUNT(*) AS row_count
        FROM sales
        """
    )

    assert result.dataframe.loc[0, "note"] == "DELETE; DROP TABLE sales"
    assert result.dataframe.loc[0, "row_count"] == 4


def test_returns_named_empty_dataframe(sales_database):
    result = QueryExecutor(sales_database).execute(
        "SELECT id, product FROM sales WHERE id < 0"
    )

    assert result.dataframe.empty
    assert result.dataframe.columns.tolist() == ["id", "product"]
    assert result.row_count == 0
    assert result.column_count == 2


def test_limits_large_results_and_marks_them_truncated(sales_database):
    result = QueryExecutor(sales_database, max_rows=3).execute(
        "SELECT id FROM sales ORDER BY id"
    )

    assert result.dataframe["id"].tolist() == [1, 2, 3]
    assert result.truncated is True


def test_does_not_mark_exact_limit_as_truncated(sales_database):
    result = QueryExecutor(sales_database, max_rows=4).execute(
        "SELECT id FROM sales ORDER BY id"
    )

    assert result.row_count == 4
    assert result.truncated is False


def test_makes_duplicate_result_column_names_display_safe(sales_database):
    result = QueryExecutor(sales_database).execute(
        "SELECT id, id, product AS id FROM sales LIMIT 1"
    )

    assert result.dataframe.columns.tolist() == ["id", "id_2", "id_3"]


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO sales VALUES (5, 'x', 'x', 1)",
        "UPDATE sales SET revenue = 0",
        "DELETE FROM sales",
        "REPLACE INTO sales VALUES (1, 'x', 'x', 1)",
        "DROP TABLE sales",
        "ALTER TABLE sales RENAME TO changed",
        "CREATE TABLE hacked(value)",
        "CREATE VIEW hacked AS SELECT * FROM sales",
        "CREATE TRIGGER hacked AFTER INSERT ON sales BEGIN SELECT 1; END",
        "REINDEX",
        "ANALYZE",
        "VACUUM",
        "ATTACH DATABASE ':memory:' AS hacked",
        "DETACH DATABASE main",
        "PRAGMA query_only = OFF",
        "EXPLAIN SELECT * FROM sales",
        "VALUES (1)",
        "-- leading comment\nDELETE FROM sales",
    ],
)
def test_rejects_non_select_statements_without_changing_database(
    sales_database,
    sql,
):
    database = Database(sales_database)
    original = database.preview_table("sales")

    with pytest.raises(QueryRejectedError):
        QueryExecutor(sales_database).execute(sql)

    assert database.preview_table("sales").equals(original)


@pytest.mark.parametrize(
    "sql",
    [
        "WITH target AS (SELECT 1) DELETE FROM sales",
        "WITH target AS (SELECT 1) UPDATE sales SET revenue = 0",
        "WITH target AS (SELECT 1) INSERT INTO sales VALUES (5, 'x', 'x', 1)",
        "SELECT load_extension('malicious')",
    ],
)
def test_authorizer_rejects_write_attempts_hidden_behind_read_syntax(
    sales_database,
    sql,
):
    database = Database(sales_database)
    original = database.preview_table("sales")

    with pytest.raises(QueryRejectedError):
        QueryExecutor(sales_database).execute(sql)

    assert database.preview_table("sales").equals(original)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT id FROM sales; DROP TABLE sales",
        "SELECT 1; SELECT 2",
        "SELECT 1; DELETE FROM sales",
    ],
)
def test_rejects_multiple_statements(sales_database, sql):
    with pytest.raises(QueryRejectedError, match="一次只能"):
        QueryExecutor(sales_database).execute(sql)

    assert Database(sales_database).list_tables() == ["sales"]


def test_permits_one_statement_with_trailing_semicolon_and_comment(sales_database):
    result = QueryExecutor(sales_database).execute(
        "SELECT COUNT(*) AS total FROM sales; -- one statement"
    )

    assert result.dataframe.loc[0, "total"] == 4


@pytest.mark.parametrize(
    "sql",
    ["", "   ", "-- comment only", "/* comment only */"],
)
def test_requires_non_empty_query(sales_database, sql):
    with pytest.raises(QueryExecutionError):
        QueryExecutor(sales_database).execute(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT missing_column FROM sales",
        "SELECT * FROM missing_table",
        "SELECT FROM sales",
        "/* unclosed comment",
    ],
)
def test_reports_sql_errors_clearly(sales_database, sql):
    with pytest.raises(QueryExecutionError) as error:
        QueryExecutor(sales_database).execute(sql)

    assert str(error.value)


def test_missing_database_is_reported(tmp_path):
    with pytest.raises(QueryExecutionError, match="不存在"):
        QueryExecutor(tmp_path / "missing.db").execute("SELECT 1")


def test_read_query_does_not_change_database_file(sales_database):
    before = hashlib.sha256(sales_database.read_bytes()).digest()

    QueryExecutor(sales_database).execute("SELECT * FROM sales")

    after = hashlib.sha256(sales_database.read_bytes()).digest()
    assert after == before
