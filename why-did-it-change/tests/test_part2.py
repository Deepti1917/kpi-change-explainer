"""Tests for Part 2: Quarterly LMDI (6B), EBITDA bridge (6C), and ranking (6D)."""

from pathlib import Path
import pandas as pd
import pytest

from src.decomposer import (
    decompose_ebitda_bridge,
    decompose_gmv_nsv_lmdi,
    lmdi_decompose,
)


DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "nykaa_quarterly.csv"


def test_gmv_and_nsv_lmdi_reconcile_exactly():
    row_a = {
        "period": "Q1",
        "vertical": "Beauty",
        "gmv_cr": 1000.0,
        "nsv_cr": 600.0,
        "visits_mn": 100.0,
        "orders_mn": 5.0,
    }
    row_b = {
        "period": "Q2",
        "vertical": "Beauty",
        "gmv_cr": 1350.0,
        "nsv_cr": 790.0,
        "visits_mn": 120.0,
        "orders_mn": 6.5,
    }

    gmv_res = decompose_gmv_nsv_lmdi(row_a, row_b, kpi="GMV")
    assert gmv_res.note is None
    assert len(gmv_res.drivers) == 3
    assert abs(gmv_res.residual) < 1e-9
    assert sum(d.impact for d in gmv_res.drivers) == pytest.approx(350.0, abs=1e-9)

    nsv_res = decompose_gmv_nsv_lmdi(row_a, row_b, kpi="NSV")
    assert len(nsv_res.drivers) == 4
    assert abs(nsv_res.residual) < 1e-9
    assert sum(d.impact for d in nsv_res.drivers) == pytest.approx(190.0, abs=1e-9)


def test_gmv_lmdi_fallback_when_visits_missing():
    row_a = {
        "period": "Q1",
        "vertical": "Beauty",
        "gmv_cr": 1000.0,
        "nsv_cr": 600.0,
        "visits_mn": None,
        "orders_mn": 5.0,
    }
    row_b = {
        "period": "Q2",
        "vertical": "Beauty",
        "gmv_cr": 1200.0,
        "nsv_cr": 700.0,
        "visits_mn": None,
        "orders_mn": 5.5,
    }
    res = decompose_gmv_nsv_lmdi(row_a, row_b, kpi="GMV")
    assert res.note is not None and "Fallback" in res.note
    assert {d.name for d in res.drivers} == {"Orders", "Basket Size (GMV/Order)"}
    assert abs(res.residual) < 1e-9


def test_lmdi_handles_zero_and_negative_values_safely():
    drivers, reason = lmdi_decompose(100.0, 0.0, [("Traffic", 10.0, 0.0, 1)])
    assert drivers is None
    assert reason is not None

    # Equal values should return zero impact without division by zero.
    drivers_eq, err = lmdi_decompose(500.0, 500.0, [("Traffic", 50.0, 50.0, 1)])
    assert err is None
    assert drivers_eq[0].impact == pytest.approx(0.0, abs=1e-12)


def test_ebitda_bridge_reconciles_on_real_nykaa_data():
    df = pd.read_csv(DATA_PATH)
    res = decompose_ebitda_bridge(df, period_a="Q2_FY26", period_b="Q2_FY27")

    assert len(res.drivers) == 3
    assert abs(res.residual) < 1e-9
    # Verify exact sum equals Period B - Period A
    assert sum(d.impact for d in res.drivers) == pytest.approx(res.total_change, abs=1e-9)
    # Drivers are ranked by absolute impact descending
    impacts = [abs(d.impact) for d in res.drivers]
    assert impacts == sorted(impacts, reverse=True)
    # Best segment should be Beauty (+87.99 cr vs Fashion +13.13 cr)
    assert res.best_segment == "Beauty"
    assert res.worst_segment == "Fashion"
    # Percentages sum to ~100%
    pct_sum = sum(d.pct_of_change for d in res.drivers)
    assert pct_sum == pytest.approx(100.0, abs=1e-6)


def test_gmv_bridge_on_nykaa_q2_handles_missing_orders_gracefully():
    df = pd.read_csv(DATA_PATH)
    beauty_a = df[(df["vertical"] == "Beauty") & (df["period"] == "Q2_FY26")].iloc[0]
    beauty_b = df[(df["vertical"] == "Beauty") & (df["period"] == "Q2_FY27")].iloc[0]
    res = decompose_gmv_nsv_lmdi(beauty_a, beauty_b, kpi="GMV")

    assert res.total_change == pytest.approx(903.0)
    assert res.drivers == []
    assert res.note is not None
