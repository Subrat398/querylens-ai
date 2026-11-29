"""Integration tests for the FastAPI SaaS endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient

from server import app

client = TestClient(app)


def test_overview_endpoint() -> None:
    res = client.get("/api/overview")
    assert res.status_code == 200
    body = res.json()
    assert body["dataset_mode"] == "retail"
    assert len(body["kpis"]) == 4
    assert body["charts"]["kind"] == "retail"
    assert len(body["charts"]["monthly"]) >= 10
    assert "CREATE TABLE orders" in body["schema_context"]


def test_sql_studio_allows_select_and_blocks_drop() -> None:
    ok_res = client.post("/api/sql", json={"sql": "SELECT COUNT(*) AS cnt FROM orders;"})
    assert ok_res.status_code == 200
    ok_body = ok_res.json()
    assert ok_body["ok"] is True
    assert ok_body["guardrail_status"] == "PASS"
    assert ok_body["rows"][0]["cnt"] == 450

    blk_res = client.post("/api/sql", json={"sql": "DROP TABLE orders;"})
    assert blk_res.status_code == 200
    blk_body = blk_res.json()
    assert blk_body["ok"] is False
    assert blk_body["guardrail_status"] == "BLOCKED"
