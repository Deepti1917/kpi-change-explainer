"""Streamlit app for 'Why Did the Number Change?' (Section 9 single-screen flow)."""

from pathlib import Path
import pandas as pd
import streamlit as st

from src.charts import build_segment_delta_chart, build_waterfall_chart
from src.db import read_named_query
from src.kpi_engine import (
    BUSINESS_KPIS,
    KPI_REGISTRY,
    available_kpis,
    build_kpi_bridge,
    compute_kpi_summary_table,
    compute_segment_change,
)
from src.narrator import generate_narration


DATA_DIR = Path(__file__).resolve().parent / "data"
SAMPLE_A = DATA_DIR / "sample_period_a.csv"
SAMPLE_B = DATA_DIR / "sample_period_b.csv"

st.set_page_config(page_title="Why Did the Number Change?", layout="wide")
st.title("Why Did the Number Change?")
st.caption("SQL & Python calculate every number. Pick a business, 5–8 KPIs, and two periods.")

# 1. Pick the business
business = st.selectbox("1. Pick the business", options=list(BUSINESS_KPIS.keys()))

# 3. Upload two CSVs (or load synthetic sample pair)
st.markdown("**3. Upload two CSV files (Period A and Period B with the same columns)**")
col_u1, col_u2, col_btn = st.columns([2, 2, 1])
with col_u1:
    file_a = st.file_uploader("Earlier period (A)", type=["csv"], key="file_a")
with col_u2:
    file_b = st.file_uploader("Later period (B)", type=["csv"], key="file_b")
with col_btn:
    st.write("")
    st.write("")
    if st.button("Try sample data", use_container_width=True):
        st.session_state["use_sample"] = True

df_a: pd.DataFrame | None = None
df_b: pd.DataFrame | None = None
data_label = ""
period_a_label = "Period A"
period_b_label = "Period B"

if file_a is not None and file_b is not None:
    st.session_state["use_sample"] = False
    df_a = pd.read_csv(file_a)
    df_b = pd.read_csv(file_b)
    data_label = "Uploaded CSVs"
elif st.session_state.get("use_sample", False) and SAMPLE_A.exists() and SAMPLE_B.exists():
    df_a = pd.read_csv(SAMPLE_A)
    df_b = pd.read_csv(SAMPLE_B)
    period_a_label = "2026-09"
    period_b_label = "2026-10"
    data_label = "SYNTHETIC sample pair (Sep 2026 vs Oct 2026)"

if df_a is None or df_b is None:
    st.info("Upload both CSV files or click **Try sample data** to begin.")
    st.stop()

if list(df_a.columns) != list(df_b.columns):
    st.error("Period A and Period B must have the exact same columns.")
    st.stop()

st.caption(f"Loaded: **{data_label}** — {len(df_a):,} rows (A) vs {len(df_b):,} rows (B).")

# 2. Pick 5-8 KPIs supported by the uploaded columns
supported, missing = available_kpis(business, df_a.columns)
if missing:
    with st.expander("Unavailable KPIs (missing columns)"):
        for k, cols in missing.items():
            st.write(f"- **{k}** needs: `{', '.join(cols)}`")

default_selection = supported[: min(6, len(supported))]
selected_kpis = st.multiselect(
    "2. Pick KPIs (minimum 5, maximum 8)",
    options=supported,
    default=default_selection,
)

if len(selected_kpis) < 5 or len(selected_kpis) > 8:
    st.warning(
        f"Please select between **5 and 8 KPIs** to run the analysis "
        f"(currently selected: {len(selected_kpis)})."
    )
    st.stop()

# Build KPI summary table
summary_df = compute_kpi_summary_table(df_a, df_b, selected_kpis, business)

# Choose one KPI for the chart
chart_kpi = st.selectbox("Choose KPI for detailed driver chart", options=selected_kpis)
bridge = build_kpi_bridge(df_a, df_b, chart_kpi, business, period_a_label, period_b_label)

# 4. Summary (Groq narration + number verification + fallback template)
st.subheader("4. Summary")
if bridge is not None and bridge.drivers:
    narration = generate_narration(bridge, summary_df=summary_df)
    st.info(narration.text)
    st.success(narration.badge)
else:
    row = summary_df[summary_df["KPI"] == chart_kpi].iloc[0]
    st.info(
        f"- **{chart_kpi}** moved from **{row['Period A']}** to **{row['Period B']}** "
        f"({row['Change (% / pp)']:+.2f} {row['Unit']}).\n"
        f"- Showing segment breakdown below (no forced waterfall for percentage/non-additive KPIs)."
    )
    st.caption("Template summary (no waterfall bridge for this KPI)")

# 5. Charts & KPI table
st.subheader("5. KPI Comparison & Chart")
st.dataframe(summary_df, use_container_width=True, hide_index=True)

meta = KPI_REGISTRY[chart_kpi]
if bridge is not None and bridge.drivers:
    st.plotly_chart(build_waterfall_chart(bridge, unit=meta.unit), use_container_width=True)
elif bridge is not None and bridge.note:
    st.warning(bridge.note)
else:
    seg_df = compute_segment_change(df_a, df_b, chart_kpi, business)
    if not seg_df.empty:
        unit = "pp" if meta.is_pct else meta.unit
        st.plotly_chart(build_segment_delta_chart(seg_df, chart_kpi, unit=unit), use_container_width=True)
        st.dataframe(seg_df, use_container_width=True, hide_index=True)

# 6. Collapsible "Inspect SQL & Math"
with st.expander("6. Inspect SQL & Math"):
    if bridge is not None and bridge.drivers:
        st.markdown("**Ranked Drivers & Reconciliation**")
        st.dataframe(bridge.to_dataframe(), use_container_width=True, hide_index=True)
        st.caption(f"Total change: {bridge.total_change:+,.2f} | Residual: {bridge.residual:.2e}")
    st.markdown("**SQL Query (`scenario_vertical_mom` from `sql/kpi_queries.sql`)**")
    try:
        st.code(read_named_query("scenario_vertical_mom"), language="sql")
    except Exception as exc:
        st.write(f"Could not read SQL file: {exc}")
