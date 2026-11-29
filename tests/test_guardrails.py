"""Unit tests for SQL safety guardrails and read-only database execution."""

from __future__ import annotations

import os
import sqlite3
import tempfile

import pytest

from db import execute_read_only_sql, get_dataset_summary, get_schema_context, init_sample_db
from guardrails import validate_read_only_sql


@pytest.mark.parametrize(
    "safe_sql",
    [
        "SELECT * FROM orders LIMIT 10;",
        "WITH top_cat AS (SELECT category, SUM(profit) AS p FROM orders JOIN products USING(product_id) GROUP BY 1) SELECT * FROM top_cat ORDER BY p DESC;",
        "SELECT COUNT(*) AS dropped_count FROM orders WHERE status = 'DELETE';",
        "/* report */ SELECT region, SUM(revenue) FROM customers JOIN orders USING(customer_id) GROUP BY region",
    ],
)
def test_allows_safe_select_queries(safe_sql: str) -> None:
    ok, msg = validate_read_only_sql(safe_sql)
    assert ok is True, f"Expected safe query to pass, got: {msg}"


@pytest.mark.parametrize(
    "unsafe_sql",
    [
        "",
        "   -- just a comment",
        "DROP TABLE orders;",
        "DELETE FROM orders WHERE order_id = 1;",
        "UPDATE orders SET revenue = 0;",
        "INSERT INTO products VALUES (99, 'Hack', 'X', 1, 1);",
        "ALTER TABLE orders ADD COLUMN hack TEXT;",
        "PRAGMA table_info(orders);",
        "SELECT * FROM orders; DROP TABLE orders;",
        "ATTACH DATABASE '/tmp/x.db' AS x;",
    ],
)
def test_blocks_destructive_and_stacked_queries(unsafe_sql: str) -> None:
    ok, msg = validate_read_only_sql(unsafe_sql)
    assert ok is False, f"Expected unsafe query to be blocked: {unsafe_sql} ({msg})"


def test_sample_db_read_only_execution() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = os.path.join(tmpdir, "test.db")
        init_sample_db(db_path=db_path, force_recreate=True)

        schema = get_schema_context(db_path)
        assert "CREATE TABLE orders" in schema
        assert "CREATE TABLE products" in schema

        df = execute_read_only_sql(db_path, "SELECT COUNT(*) AS cnt FROM orders;")
        assert int(df["cnt"].iloc[0]) == 450

        summary = get_dataset_summary(db_path)
        assert summary["total_rows"] == 522
        assert len(summary["kpis"]) == 4

        # Defense-in-depth: even bypassing validate_read_only_sql, SQLite URI mode=ro rejects writes
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("DELETE FROM orders;")
        conn.close()
