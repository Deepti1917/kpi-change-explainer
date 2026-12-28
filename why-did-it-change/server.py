"""Flask server for the custom HTML/CSS/JS front end of 'Why Did the Number Change?'.

All KPI math, SQLite queries, and Groq API calls remain on the server (API key never leaves).
"""

import io
import json
from pathlib import Path
import uuid
import zipfile

from flask import Flask, jsonify, render_template, request, send_file
import pandas as pd

from src.charts import build_segment_delta_chart, build_waterfall_chart
from src.db import read_named_query
from src.kpi_engine import (
    BUSINESS_KPIS,
    KPI_REGISTRY,
    build_kpi_bridge,
    compute_kpi_summary_table,
    compute_segment_change,
)
from src.narrator import generate_narration, generate_simple_narration


app = Flask(__name__)

DATA_DIR = Path(__file__).resolve().parent / "data"
SAMPLE_A = DATA_DIR / "sample_period_a.csv"
SAMPLE_B = DATA_DIR / "sample_period_b.csv"

UI_BUSINESSES = [
    {"id": "d2c", "label": "D2C Retail", "engine_name": "D2C Retail"},
    {"id": "fashion", "label": "Fashion", "engine_name": "Fashion and Apparel"},
    {"id": "makeup", "label": "Makeup", "engine_name": "Makeup"},
    {"id": "skincare", "label": "Skincare", "engine_name": "Skincare"},
]
BUSINESS_MAP = {b["id"]: b["engine_name"] for b in UI_BUSINESSES}

# Lightweight in-memory session store (keeps CSVs server-side across validate -> analyze -> narrate).
_SESSIONS: dict[str, dict] = {}


@app.route("/")
def index():
    """Serve the single-screen KPI Change Explainer page."""
    kpis_by_business = {
        b["id"]: BUSINESS_KPIS[b["engine_name"]] for b in UI_BUSINESSES
    }
    return render_template(
        "index.html",
        businesses=UI_BUSINESSES,
        kpis_by_business=kpis_by_business,
    )


@app.route("/api/health")
def health():
    return jsonify({"status": "ok"})


@app.route("/api/sample-download")
def sample_download():
    """Download both synthetic sample CSVs (Sep & Oct 2026) as a single .zip."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(SAMPLE_A, arcname="sample_period_a.csv")
        zf.write(SAMPLE_B, arcname="sample_period_b.csv")
    buf.seek(0)
    return send_file(
        buf,
        mimetype="application/zip",
        as_attachment=True,
        download_name="why_did_it_change_sample_csvs.zip",
    )


@app.route("/api/validate", methods=["POST"])
def api_validate():
    """Stage 1: validate business, 5-8 KPIs, and Period A/B CSVs (or load sample pair)."""
    business_id = (request.form.get("business") or "").strip()
    if business_id not in BUSINESS_MAP:
        return jsonify({"ok": False, "error": "Please pick a valid business segment."}), 400

    try:
        kpis = json.loads(request.form.get("kpis") or "[]")
    except json.JSONDecodeError:
        return jsonify({"ok": False, "error": "Invalid KPI list."}), 400

    if not isinstance(kpis, list) or len(kpis) < 5 or len(kpis) > 8:
        return jsonify({"ok": False, "error": "Please select between 5 and 8 KPIs."}), 400

    use_sample = request.form.get("use_sample") == "true"
    try:
        if use_sample:
            df_a = pd.read_csv(SAMPLE_A)
            df_b = pd.read_csv(SAMPLE_B)
            period_a_label = "2026-09"
            period_b_label = "2026-10"
            data_label = "SYNTHETIC sample pair (Sep 2026 vs Oct 2026)"
        else:
            file_a = request.files.get("file_a")
            file_b = request.files.get("file_b")
            if not file_a or not file_b:
                return jsonify({"ok": False, "error": "Upload both Period A and Period B CSVs (or click Try sample data)."}), 400
            df_a = pd.read_csv(file_a)
            df_b = pd.read_csv(file_b)
            period_a_label = "Period A"
            period_b_label = "Period B"
            data_label = f"Uploaded CSVs ({file_a.filename} vs {file_b.filename})"
    except Exception as exc:
        return jsonify({"ok": False, "error": f"Could not read CSV files: {exc}"}), 400

    if df_a.empty or df_b.empty:
        return jsonify({"ok": False, "error": "Both CSV files must contain at least one row."}), 400

    if list(df_a.columns) != list(df_b.columns):
        return jsonify({"ok": False, "error": "Period A and Period B CSVs must have identical columns."}), 400

    token = uuid.uuid4().hex
    _SESSIONS[token] = {
        "business": BUSINESS_MAP[business_id],
        "kpis": kpis,
        "df_a": df_a,
        "df_b": df_b,
        "period_a": period_a_label,
        "period_b": period_b_label,
        "data_label": data_label,
    }
    return jsonify(
        {
            "ok": True,
            "token": token,
            "data_label": data_label,
            "period_a": period_a_label,
            "period_b": period_b_label,
            "rows_a": len(df_a),
            "rows_b": len(df_b),
        }
    )


@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    """Stage 2: run Python/SQLite KPI calculations and build Plotly JSON for chart_kpi."""
    body = request.get_json(silent=True) or {}
    token = body.get("token", "")
    session = _SESSIONS.get(token)
    if not session:
        return jsonify({"ok": False, "error": "Session expired. Click SEARCH again."}), 400

    kpis = session["kpis"]
    chart_kpi = body.get("chart_kpi") or kpis[0]
    if chart_kpi not in kpis:
        chart_kpi = kpis[0]

    df_a = session["df_a"]
    df_b = session["df_b"]
    business = session["business"]
    pa = session["period_a"]
    pb = session["period_b"]

    summary_df = compute_kpi_summary_table(df_a, df_b, kpis, business)
    bridge = build_kpi_bridge(df_a, df_b, chart_kpi, business, pa, pb)
    meta = KPI_REGISTRY[chart_kpi]

    chart_type = "none"
    chart_json = None
    bridge_payload = None
    segment_rows = []

    if bridge is not None and bridge.drivers:
        fig = build_waterfall_chart(bridge, unit=meta.unit)
        chart_json = json.loads(fig.to_json())
        chart_type = "waterfall"
        bridge_payload = {
            "kpi": bridge.kpi,
            "value_a": round(bridge.value_a, 2),
            "value_b": round(bridge.value_b, 2),
            "total_change": round(bridge.total_change, 2),
            "residual": f"{bridge.residual:.2e}",
            "best_segment": bridge.best_segment,
            "worst_segment": bridge.worst_segment,
            "drivers": bridge.to_dataframe().to_dict(orient="records"),
        }
    else:
        seg_df = compute_segment_change(df_a, df_b, chart_kpi, business)
        if not seg_df.empty:
            unit = "pp" if meta.is_pct else meta.unit
            fig = build_segment_delta_chart(seg_df, chart_kpi, unit=unit)
            chart_json = json.loads(fig.to_json())
            chart_type = "segment_bar"
            segment_rows = seg_df.to_dict(orient="records")

    session["last_summary_df"] = summary_df
    session["last_bridge"] = bridge
    session["last_chart_kpi"] = chart_kpi
    session["last_segments"] = segment_rows

    try:
        sql_query = read_named_query("scenario_vertical_mom")
    except Exception:
        sql_query = "-- SQL query unavailable"

    return jsonify(
        {
            "ok": True,
            "chart_kpi": chart_kpi,
            "kpis": kpis,
            "data_label": session["data_label"],
            "summary": summary_df.to_dict(orient="records"),
            "chart_type": chart_type,
            "chart_json": chart_json,
            "bridge": bridge_payload,
            "segments": segment_rows,
            "sql_query": sql_query,
        }
    )


@app.route("/api/narrate", methods=["POST"])
def api_narrate():
    """Stage 3: generate verified plain-English summary (Groq -> retry -> Python template)."""
    body = request.get_json(silent=True) or {}
    token = body.get("token", "")
    session = _SESSIONS.get(token)
    if not session or "last_summary_df" not in session:
        return jsonify({"ok": False, "error": "Run analysis before generating summary."}), 400

    bridge = session.get("last_bridge")
    summary_df = session["last_summary_df"]
    chart_kpi = session["last_chart_kpi"]

    if bridge is not None and bridge.drivers:
        res = generate_narration(bridge, summary_df=summary_df)
        return jsonify(
            {
                "ok": True,
                "text": res.text,
                "badge": res.badge,
                "source": res.source,
                "passed": res.verification.passed,
            }
        )

    row = summary_df[summary_df["KPI"] == chart_kpi].iloc[0]
    meta = KPI_REGISTRY[chart_kpi]
    pa, pb = session["period_a"], session["period_b"]
    val_a = row["Period A"]
    val_b = row["Period B"]
    if pd.notna(val_a) and pd.notna(val_b):
        segs = session.get("last_segments") or []
        best_seg = None
        worst_seg = None
        if segs and "Change" in segs[0]:
            sorted_segs = sorted(segs, key=lambda s: float(s.get("Change") or 0.0), reverse=True)
            best_seg = str(sorted_segs[0].get("Segment") or "") or None
            worst_seg = str(sorted_segs[-1].get("Segment") or "") or None
        res = generate_simple_narration(
            kpi=chart_kpi,
            period_a=pa,
            period_b=pb,
            value_a=float(val_a),
            value_b=float(val_b),
            unit=meta.unit,
            is_pct=meta.is_pct,
            formula=meta.formula,
            best_segment=best_seg,
            worst_segment=worst_seg,
        )
        return jsonify(
            {
                "ok": True,
                "text": res.text,
                "badge": res.badge,
                "source": res.source,
                "passed": res.verification.passed,
            }
        )

    text = (
        f"Question: Why did {chart_kpi.lower()} change?\n"
        f"How: We compared {pa} and {pb} using the available data.\n"
        f"Result: {val_a} → {val_b}\n"
        f"Formula: {meta.formula}"
    )
    return jsonify(
        {
            "ok": True,
            "text": text,
            "badge": "Template summary — exact Python values",
            "source": "template",
            "passed": True,
        }
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)
