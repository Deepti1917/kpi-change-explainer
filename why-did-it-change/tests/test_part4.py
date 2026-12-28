"""Tests for Part 4: KPI engine, custom YAML KPI loader (no eval), and Plotly charts."""

from pathlib import Path
import pandas as pd
import plotly.graph_objects as go
import pytest

from src.charts import build_segment_delta_chart, build_waterfall_chart
from src.custom_kpis import decompose_custom_kpi, load_custom_kpis
from src.kpi_engine import (
    available_kpis,
    build_kpi_bridge,
    compute_kpi_summary_table,
    compute_segment_change,
)


DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_available_kpis_filters_by_columns():
    df_a = pd.read_csv(DATA_DIR / "sample_period_a.csv")
    supported, missing = available_kpis("D2C Retail", df_a.columns)
    assert "Net Revenue" in supported
    assert "Returning Customer Share" in supported
    # Synthetic data has no visits column -> Conversion Rate must NOT appear.
    assert "Conversion Rate" not in supported
    assert missing == {}


def test_kpi_summary_table_and_bridges_work_on_sample_pair():
    df_a = pd.read_csv(DATA_DIR / "sample_period_a.csv")
    df_b = pd.read_csv(DATA_DIR / "sample_period_b.csv")

    chosen = ["Net Revenue", "Orders", "AOV", "Discount %", "Return Rate", "Gross Margin %"]
    table = compute_kpi_summary_table(df_a, df_b, chosen, "D2C Retail")
    assert len(table) == 6
    assert set(table["KPI"]) == set(chosen)

    # Net Revenue returns Bridge 6A waterfall
    bridge = build_kpi_bridge(df_a, df_b, "Net Revenue", "D2C Retail", "2026-09", "2026-10")
    assert bridge is not None
    assert len(bridge.drivers) == 5
    assert abs(bridge.residual) < 1e-6

    fig = build_waterfall_chart(bridge, unit="₹")
    assert isinstance(fig, go.Figure)
    assert len(fig.data) == 1
    assert isinstance(fig.data[0], go.Waterfall)

    # Percentage KPI returns segment delta chart (no forced waterfall)
    assert build_kpi_bridge(df_a, df_b, "Return Rate", "D2C Retail") is None
    seg = compute_segment_change(df_a, df_b, "Return Rate", "D2C Retail")
    assert not seg.empty
    seg_fig = build_segment_delta_chart(seg, "Return Rate", unit="pp")
    assert isinstance(seg_fig, go.Figure)


def test_custom_yaml_kpi_loader_and_decompositions(tmp_path):
    yaml_file = tmp_path / "custom.yaml"
    yaml_file.write_text(
        """
kpis:
  - name: Gross Profit Proxy
    unit: "₹"
    formula_type: difference
    col_a: rev
    col_b: cost
  - name: Return Ratio
    unit: "x"
    formula_type: ratio
    col_a: rev
    col_b: orders
""",
        encoding="utf-8",
    )
    specs = load_custom_kpis(yaml_file)
    assert len(specs) == 2

    df_a = pd.DataFrame([{"rev": 100.0, "cost": 60.0, "orders": 10.0}])
    df_b = pd.DataFrame([{"rev": 140.0, "cost": 75.0, "orders": 12.0}])

    diff_res = decompose_custom_kpi(specs[0], df_a, df_b)
    assert abs(diff_res.residual) < 1e-9
    assert diff_res.total_change == pytest.approx(25.0)

    ratio_res = decompose_custom_kpi(specs[1], df_a, df_b)
    assert abs(ratio_res.residual) < 1e-9
    assert sum(d.impact for d in ratio_res.drivers) == pytest.approx(ratio_res.total_change, abs=1e-9)


def test_custom_yaml_rejects_bad_formula_type(tmp_path):
    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text(
        """
kpis:
  - name: Unsafe
    formula_type: eval
    col_a: a
    col_b: b
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Unsupported formula_type"):
        load_custom_kpis(bad_yaml)
