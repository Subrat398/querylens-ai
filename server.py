"""FastAPI production SaaS backend for QueryLens AI."""

from __future__ import annotations

import os
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import pandas as pd
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent import SUPPORTED_MODELS, run_query_agent
from db import (
    execute_read_only_sql,
    get_dataset_summary,
    get_schema_context,
    get_table_preview,
    init_sample_db,
    load_csv_to_db,
)
from guardrails import validate_read_only_sql

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

app = FastAPI(title="QueryLens AI SaaS", version="2.0.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class AppState:
    def __init__(self) -> None:
        self.sample_db_path = init_sample_db()
        self.active_db_path = self.sample_db_path
        self.dataset_mode = "retail"
        self.dataset_label = "Retail Analytics DB"
        self.audit_logs: List[Dict[str, Any]] = []


state = AppState()


class ChatRequest(BaseModel):
    question: str
    model: str = "gemini-3.5-flash-lite"
    max_retries: int = Field(default=2, ge=0, le=3)
    chat_history: List[Dict[str, str]] = Field(default_factory=list)
    api_key: Optional[str] = None


class SqlRequest(BaseModel):
    sql: str


def _resolve_api_key(override: Optional[str] = None) -> str:
    if override and override.strip():
        return override.strip()
    return os.getenv("GEMINI_API_KEY", "").strip()


def _record_audit(
    source: str,
    query_text: str,
    sql: str,
    status: str,
    guardrail_message: str,
    latency_ms: int,
    tokens: int = 0,
    model: str = "manual-sql",
) -> None:
    state.audit_logs.insert(
        0,
        {
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
            "source": source,
            "query": query_text,
            "sql": sql,
            "status": status,
            "guardrail_message": guardrail_message,
            "latency_ms": latency_ms,
            "tokens": tokens,
            "model": model,
        },
    )
    state.audit_logs = state.audit_logs[:50]


def _build_dashboard_charts(db_path: str) -> Dict[str, Any]:
    """Query deterministic aggregate series for the live Overview dashboard."""
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
        }
        if {"orders", "products", "customers"}.issubset(tables):
            monthly_df = pd.read_sql_query(
                """
                SELECT strftime('%Y-%m', order_date) AS month,
                       ROUND(SUM(CASE WHEN status='Completed' THEN revenue ELSE 0 END), 2) AS revenue,
                       ROUND(SUM(profit), 2) AS profit
                FROM orders
                GROUP BY month
                ORDER BY month
                """,
                conn,
            )
            category_df = pd.read_sql_query(
                """
                SELECT p.category AS category,
                       ROUND(SUM(CASE WHEN o.status='Completed' THEN o.revenue ELSE 0 END), 2) AS revenue,
                       ROUND(SUM(o.profit), 2) AS profit,
                       COUNT(o.order_id) AS orders
                FROM orders o
                JOIN products p ON o.product_id = p.product_id
                GROUP BY p.category
                ORDER BY profit DESC
                """,
                conn,
            )
            region_df = pd.read_sql_query(
                """
                SELECT c.region AS region,
                       ROUND(SUM(CASE WHEN o.status='Completed' THEN o.revenue ELSE 0 END), 2) AS revenue,
                       ROUND(SUM(o.profit), 2) AS profit
                FROM orders o
                JOIN customers c ON o.customer_id = c.customer_id
                GROUP BY c.region
                ORDER BY revenue DESC
                """,
                conn,
            )
            top_products_df = pd.read_sql_query(
                """
                SELECT p.product_name,
                       p.category,
                       SUM(o.quantity) AS units_sold,
                       ROUND(SUM(CASE WHEN o.status='Completed' THEN o.revenue ELSE 0 END), 2) AS revenue,
                       ROUND(SUM(o.profit), 2) AS profit
                FROM orders o
                JOIN products p ON o.product_id = p.product_id
                GROUP BY p.product_id
                ORDER BY profit DESC
                LIMIT 6
                """,
                conn,
            )
            return {
                "kind": "retail",
                "monthly": monthly_df.to_dict(orient="records"),
                "categories": category_df.to_dict(orient="records"),
                "regions": region_df.to_dict(orient="records"),
                "top_products": top_products_df.to_dict(orient="records"),
            }

        # Generic CSV fallback charts
        first_table = sorted(tables)[0] if tables else None
        if not first_table:
            return {"kind": "empty"}
        preview_df = pd.read_sql_query(f'SELECT * FROM "{first_table}" LIMIT 25', conn)
        return {
            "kind": "csv",
            "table": first_table,
            "preview": preview_df.fillna("").to_dict(orient="records"),
            "columns": list(preview_df.columns),
        }
    finally:
        conn.close()


@app.get("/")
def serve_home() -> FileResponse:
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/api/overview")
def get_overview() -> Dict[str, Any]:
    summary = get_dataset_summary(state.active_db_path)
    previews = get_table_preview(state.active_db_path)
    preview_json = {
        name: {
            "columns": list(df.columns),
            "rows": df.fillna("").to_dict(orient="records"),
        }
        for name, df in previews.items()
    }
    return {
        "dataset_mode": state.dataset_mode,
        "dataset_label": state.dataset_label,
        "supported_models": SUPPORTED_MODELS,
        "api_key_configured": bool(_resolve_api_key()),
        "kpis": summary["kpis"],
        "tables": summary["tables"],
        "total_rows": summary["total_rows"],
        "previews": preview_json,
        "charts": _build_dashboard_charts(state.active_db_path),
        "schema_context": get_schema_context(state.active_db_path),
        "audit_logs": state.audit_logs,
    }


@app.post("/api/chat")
def chat_query(req: ChatRequest) -> Dict[str, Any]:
    api_key = _resolve_api_key(req.api_key)
    result = run_query_agent(
        question=req.question,
        db_path=state.active_db_path,
        api_key=api_key,
        model=req.model,
        max_retries=req.max_retries,
        chat_history=req.chat_history,
    )

    rows: List[Dict[str, Any]] = []
    columns: List[str] = []
    if result.dataframe is not None:
        df_clean = result.dataframe.fillna("")
        columns = list(df_clean.columns)
        rows = df_clean.to_dict(orient="records")

    _record_audit(
        source="AI Copilot",
        query_text=result.question,
        sql=result.sql_query,
        status=result.guardrail_status,
        guardrail_message=result.guardrail_message or result.error_message or "",
        latency_ms=result.latency_ms,
        tokens=result.total_tokens,
        model=result.model_used or req.model,
    )

    return {
        "ok": result.ok,
        "question": result.question,
        "answer": result.answer,
        "sql_query": result.sql_query,
        "reasoning": result.reasoning,
        "guardrail_status": result.guardrail_status,
        "guardrail_message": result.guardrail_message,
        "chart_type": result.chart_type,
        "x_column": result.x_column,
        "y_column": result.y_column,
        "chart_title": result.chart_title,
        "columns": columns,
        "rows": rows,
        "retries": result.retries,
        "latency_ms": result.latency_ms,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "total_tokens": result.total_tokens,
        "model_used": result.model_used,
        "traces": [
            {
                "attempt": t.attempt,
                "sql": t.sql,
                "guardrail_ok": t.guardrail_ok,
                "guardrail_message": t.guardrail_message,
                "error": t.error,
            }
            for t in result.traces
        ],
        "error_message": result.error_message,
    }


@app.post("/api/sql")
def run_manual_sql(req: SqlRequest) -> Dict[str, Any]:
    started = time.perf_counter()
    is_safe, msg = validate_read_only_sql(req.sql)
    if not is_safe:
        latency_ms = int((time.perf_counter() - started) * 1000)
        _record_audit(
            source="SQL Studio",
            query_text="Manual SQL execution",
            sql=req.sql,
            status="BLOCKED",
            guardrail_message=msg,
            latency_ms=latency_ms,
        )
        return {
            "ok": False,
            "guardrail_status": "BLOCKED",
            "guardrail_message": msg,
            "latency_ms": latency_ms,
            "columns": [],
            "rows": [],
        }

    try:
        df = execute_read_only_sql(state.active_db_path, req.sql)
        latency_ms = int((time.perf_counter() - started) * 1000)
        _record_audit(
            source="SQL Studio",
            query_text="Manual SQL execution",
            sql=req.sql,
            status="PASS",
            guardrail_message=msg,
            latency_ms=latency_ms,
        )
        df_clean = df.fillna("")
        return {
            "ok": True,
            "guardrail_status": "PASS",
            "guardrail_message": msg,
            "latency_ms": latency_ms,
            "columns": list(df_clean.columns),
            "rows": df_clean.to_dict(orient="records"),
        }
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        _record_audit(
            source="SQL Studio",
            query_text="Manual SQL execution",
            sql=req.sql,
            status="ERROR",
            guardrail_message=str(exc),
            latency_ms=latency_ms,
        )
        return {
            "ok": False,
            "guardrail_status": "ERROR",
            "guardrail_message": str(exc),
            "latency_ms": latency_ms,
            "columns": [],
            "rows": [],
        }


@app.post("/api/upload-csv")
async def upload_csv(file: UploadFile = File(...)) -> Dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a valid .csv file.")
    table_guess = os.path.splitext(file.filename)[0]
    csv_db_path, table_name, row_count = load_csv_to_db(file.file, table_guess)
    state.active_db_path = csv_db_path
    state.dataset_mode = "csv"
    state.dataset_label = f"CSV · {table_name} ({row_count:,} rows)"
    return {"ok": True, "table_name": table_name, "row_count": row_count}


@app.post("/api/reset-db")
def reset_db() -> Dict[str, Any]:
    state.active_db_path = state.sample_db_path
    state.dataset_mode = "retail"
    state.dataset_label = "Retail Analytics DB"
    return {"ok": True}
