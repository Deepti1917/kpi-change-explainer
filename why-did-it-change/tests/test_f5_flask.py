"""End-to-end tests for F5 Flask API endpoints."""

import json
from server import app


def test_sample_download_returns_zip():
    client = app.test_client()
    resp = client.get("/api/sample-download")
    assert resp.status_code == 200
    assert "zip" in resp.content_type
    assert len(resp.data) > 10_000


def test_validate_rejects_fewer_than_5_kpis():
    client = app.test_client()
    resp = client.post(
        "/api/validate",
        data={
            "business": "d2c",
            "kpis": json.dumps(["Net Revenue", "Orders"]),
            "use_sample": "true",
        },
    )
    assert resp.status_code == 400
    assert resp.get_json()["ok"] is False


def test_full_validate_analyze_narrate_flow_on_sample_data():
    client = app.test_client()
    kpis = ["Net Revenue", "Orders", "AOV", "Discount %", "Return Rate", "Gross Margin %"]

    v = client.post(
        "/api/validate",
        data={"business": "d2c", "kpis": json.dumps(kpis), "use_sample": "true"},
    )
    assert v.status_code == 200
    v_data = v.get_json()
    assert v_data["ok"] is True
    token = v_data["token"]

    # Waterfall chart for Net Revenue
    a = client.post("/api/analyze", json={"token": token, "chart_kpi": "Net Revenue"})
    assert a.status_code == 200
    a_data = a.get_json()
    assert a_data["chart_type"] == "waterfall"
    assert a_data["chart_json"]["data"][0]["type"] == "waterfall"
    assert len(a_data["summary"]) == 6
    assert len(a_data["bridge"]["drivers"]) == 5

    # Narration returns verified badge even without API key
    n = client.post("/api/narrate", json={"token": token})
    assert n.status_code == 200
    n_data = n.get_json()
    assert n_data["ok"] is True
    assert n_data["passed"] is True
    assert "Verified" in n_data["badge"]

    # Switching to a percentage KPI returns segment bar chart (no forced waterfall)
    a_pct = client.post("/api/analyze", json={"token": token, "chart_kpi": "Return Rate"})
    assert a_pct.status_code == 200
    assert a_pct.get_json()["chart_type"] == "segment_bar"
