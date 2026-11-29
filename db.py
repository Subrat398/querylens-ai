"""SQLite database initialization, schema extraction, CSV import, and read-only execution."""

from __future__ import annotations

import os
import random
import re
import sqlite3
import tempfile
from datetime import date, timedelta
from typing import Dict, List, Tuple

import pandas as pd

DEFAULT_DB_PATH = os.path.join(tempfile.gettempdir(), "querylens_retail.db")


def init_sample_db(db_path: str = DEFAULT_DB_PATH, force_recreate: bool = False) -> str:
    """Create and seed a realistic retail analytics SQLite database if needed."""
    if force_recreate and os.path.exists(db_path):
        os.remove(db_path)

    if os.path.exists(db_path) and os.path.getsize(db_path) > 0:
        return db_path

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    cur.executescript(
        """
        DROP TABLE IF EXISTS orders;
        DROP TABLE IF EXISTS products;
        DROP TABLE IF EXISTS customers;

        CREATE TABLE customers (
            customer_id INTEGER PRIMARY KEY,
            customer_name TEXT NOT NULL,
            segment TEXT NOT NULL,
            region TEXT NOT NULL,
            country TEXT NOT NULL,
            signup_date TEXT NOT NULL
        );

        CREATE TABLE products (
            product_id INTEGER PRIMARY KEY,
            product_name TEXT NOT NULL,
            category TEXT NOT NULL,
            unit_price REAL NOT NULL,
            unit_cost REAL NOT NULL
        );

        CREATE TABLE orders (
            order_id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            order_date TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            discount_pct REAL NOT NULL,
            revenue REAL NOT NULL,
            cost REAL NOT NULL,
            profit REAL NOT NULL,
            status TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
            FOREIGN KEY (product_id) REFERENCES products(product_id)
        );
        """
    )

    rng = random.Random(42)

    regions = {
        "North America": ["USA", "Canada"],
        "Europe": ["UK", "Germany", "France"],
        "APAC": ["India", "Singapore", "Japan"],
        "LATAM": ["Brazil", "Mexico"],
    }
    segments = ["Enterprise", "SMB", "Consumer"]
    first_names = [
        "Aarav", "Maya", "Liam", "Sophia", "Noah", "Elena", "Lucas", "Priya",
        "Ethan", "Chloe", "Rohan", "Zara", "Mateo", "Hannah", "Arjun", "Claire",
    ]
    last_names = [
        "Sharma", "Patel", "Miller", "Garcia", "Chen", "Kim", "Brown", "Singh",
        "Davis", "Wilson", "Lopez", "Taylor", "Martin", "Kapoor",
    ]

    customers: List[Tuple[int, str, str, str, str, str]] = []
    for cid in range(1, 61):
        region = rng.choice(list(regions.keys()))
        country = rng.choice(regions[region])
        segment = rng.choices(segments, weights=[0.25, 0.35, 0.40])[0]
        name = f"{rng.choice(first_names)} {rng.choice(last_names)}"
        signup = (date(2025, 1, 1) + timedelta(days=rng.randint(0, 360))).isoformat()
        customers.append((cid, name, segment, region, country, signup))

    cur.executemany(
        "INSERT INTO customers VALUES (?, ?, ?, ?, ?, ?)",
        customers,
    )

    products = [
        (1, "ProBook Laptop 15", "Electronics", 1200.0, 820.0),
        (2, "NoiseCancel Headphones", "Electronics", 280.0, 140.0),
        (3, "4K UltraSharp Monitor", "Electronics", 540.0, 330.0),
        (4, "SmartDock USB-C Hub", "Electronics", 110.0, 52.0),
        (5, "CloudCRM Annual Seat", "Software", 480.0, 60.0),
        (6, "AI Analytics Add-on", "Software", 720.0, 95.0),
        (7, "TeamVault Security Suite", "Software", 360.0, 45.0),
        (8, "ErgoMesh Office Chair", "Furniture", 420.0, 230.0),
        (9, "Standing Desk Pro", "Furniture", 650.0, 390.0),
        (10, "Acoustic Desk Divider", "Furniture", 180.0, 95.0),
        (11, "Smart Whiteboard Kit", "Office Supplies", 240.0, 125.0),
        (12, "Eco Notebook Bundle", "Office Supplies", 45.0, 18.0),
    ]
    cur.executemany("INSERT INTO products VALUES (?, ?, ?, ?, ?)", products)

    statuses = ["Completed", "Completed", "Completed", "Completed", "Returned"]
    orders: List[Tuple[int, int, int, str, int, float, float, float, float, str]] = []
    start_dt = date(2026, 1, 1)

    for oid in range(1, 451):
        cid = rng.randint(1, len(customers))
        pid, _, category, unit_price, unit_cost = rng.choice(products)
        day_offset = rng.randint(0, 325)
        order_dt = (start_dt + timedelta(days=day_offset)).isoformat()
        qty = rng.randint(1, 6) if category != "Software" else rng.randint(1, 12)
        discount_pct = rng.choice([0.0, 0.0, 0.05, 0.10, 0.15])
        status = rng.choice(statuses)

        gross = unit_price * qty
        revenue = round(gross * (1.0 - discount_pct), 2)
        cost = round(unit_cost * qty, 2)
        profit = round(revenue - cost, 2)
        if status == "Returned":
            revenue = 0.0
            profit = round(-cost * 0.25, 2)

        orders.append(
            (oid, cid, pid, order_dt, qty, discount_pct, revenue, cost, profit, status)
        )

    cur.executemany(
        "INSERT INTO orders VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        orders,
    )
    conn.commit()
    conn.close()
    return db_path


def load_csv_to_db(csv_file, table_name: str = "uploaded_data") -> Tuple[str, str, int]:
    """Load an uploaded CSV file into an isolated SQLite database."""
    df = pd.read_csv(csv_file)
    # Clean column names so SQL generation is clean and unambiguous
    clean_cols: List[str] = []
    for idx, col in enumerate(df.columns):
        sanitized = re.sub(r"[^a-zA-Z0-9_]+", "_", str(col).strip()).strip("_").lower()
        if not sanitized or sanitized[0].isdigit():
            sanitized = f"col_{idx}_{sanitized}" if sanitized else f"col_{idx}"
        clean_cols.append(sanitized)
    df.columns = clean_cols

    safe_table = re.sub(r"[^a-zA-Z0-9_]+", "_", table_name).strip("_").lower() or "uploaded_data"
    csv_db_path = os.path.join(tempfile.gettempdir(), "querylens_uploaded.db")
    if os.path.exists(csv_db_path):
        os.remove(csv_db_path)

    conn = sqlite3.connect(csv_db_path)
    df.to_sql(safe_table, conn, if_exists="replace", index=False)
    conn.close()
    return csv_db_path, safe_table, len(df)


def get_schema_context(db_path: str) -> str:
    """Return DDL statements plus low-cardinality value hints for reliable SQL."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cur = conn.cursor()

    tables = cur.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
    ).fetchall()

    sections: List[str] = []
    for table_name, create_sql in tables:
        row_count = cur.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()[0]
        cols = cur.execute(f'PRAGMA table_info("{table_name}")').fetchall()
        hints: List[str] = []

        for _, col_name, col_type, *_ in cols:
            if "TEXT" in (col_type or "").upper() and "date" not in col_name.lower() and "name" not in col_name.lower():
                vals = cur.execute(
                    f'SELECT DISTINCT "{col_name}" FROM "{table_name}" WHERE "{col_name}" IS NOT NULL LIMIT 10'
                ).fetchall()
                distinct_vals = [str(v[0]) for v in vals]
                if 1 <= len(distinct_vals) <= 8:
                    hints.append(f"  - {col_name} values: {distinct_vals}")
            elif "date" in col_name.lower():
                min_max = cur.execute(
                    f'SELECT MIN("{col_name}"), MAX("{col_name}") FROM "{table_name}"'
                ).fetchone()
                if min_max and min_max[0] is not None:
                    hints.append(f"  - {col_name} range: {min_max[0]} to {min_max[1]}")

        block = f"Table `{table_name}` ({row_count} rows):\n{create_sql}"
        if hints:
            block += "\nColumn hints:\n" + "\n".join(hints)
        sections.append(block)

    conn.close()
    return "\n\n".join(sections)


def execute_read_only_sql(db_path: str, sql: str, max_rows: int = 500) -> pd.DataFrame:
    """Execute a validated SQL query in SQLite read-only URI mode."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        df = pd.read_sql_query(sql, conn)
        if len(df) > max_rows:
            df = df.head(max_rows)
        return df
    finally:
        conn.close()


def get_table_preview(db_path: str) -> Dict[str, pd.DataFrame]:
    """Return a small 5-row preview per table for the UI Schema Inspector."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
        ).fetchall()
        return {
            name: pd.read_sql_query(f'SELECT * FROM "{name}" LIMIT 5', conn)
            for (name,) in tables
        }
    finally:
        conn.close()


def get_dataset_summary(db_path: str) -> Dict[str, object]:
    """Return lightweight metadata and KPI summary for the workspace header."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
        ]
        table_meta = []
        total_rows = 0
        for name in tables:
            cnt = int(conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
            cols = [
                (col[1], col[2] or "TEXT")
                for col in conn.execute(f'PRAGMA table_info("{name}")').fetchall()
            ]
            total_rows += cnt
            table_meta.append({"name": name, "rows": cnt, "columns": cols})

        kpis: List[Dict[str, str]] = []
        if {"orders", "products", "customers"}.issubset(set(tables)):
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS order_count,
                    ROUND(SUM(CASE WHEN status='Completed' THEN revenue ELSE 0 END), 0) AS total_rev,
                    ROUND(SUM(profit), 0) AS total_profit
                FROM orders
                """
            ).fetchone()
            kpis = [
                {"label": "Orders Indexed", "value": f"{int(row[0]):,}", "sub": "450 seeded · 2026 YTD"},
                {"label": "Completed Revenue", "value": f"${int(row[1]):,}", "sub": "Across 4 global regions"},
                {"label": "Net Profit", "value": f"${int(row[2]):,}", "sub": "Real-time SQLite ledger"},
                {"label": "Safety Guardrail", "value": "Read-Only", "sub": "AST check + mode=ro"},
            ]
        elif table_meta:
            t = table_meta[0]
            kpis = [
                {"label": "Active Table", "value": t["name"], "sub": "Uploaded CSV dataset"},
                {"label": "Total Rows", "value": f"{t['rows']:,}", "sub": "Loaded into SQLite"},
                {"label": "Columns", "value": f"{len(t['columns'])}", "sub": "Auto-typed schema"},
                {"label": "Safety Guardrail", "value": "Read-Only", "sub": "AST check + mode=ro"},
            ]

        return {"tables": table_meta, "total_rows": total_rows, "kpis": kpis}
    finally:
        conn.close()
