"""Tests for Part 1: Nykaa CSV loading, SQL queries, and validator checks."""

from pathlib import Path
import pandas as pd
import pytest

from src.db import load_quarterly_to_sqlite, run_named_query
from src.validator import validate_quarterly_df


DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "nykaa_quarterly.csv"


def test_nykaa_csv_loads_and_flags_real_gaps():
    df = pd.read_csv(DATA_PATH)
    report = validate_quarterly_df(df)

    # No hard errors on the real file (NSV <= GMV, no duplicates, no negative GMV/NSV).
    assert not report.has_errors
    # Missing visits_mn in Q2 rows triggers the Orders x AOV fallback note.
    assert report.use_orders_aov_fallback is True
    # Orders x AOV mismatch (>5%) is flagged on Q1 Beauty, Q1 Fashion, Q2_FY27 Fashion.
    checks = [i.check for i in report.issues]
    assert "orders_aov_mismatch" in checks


def test_validator_catches_nsv_exceeds_gmv():
    bad = pd.DataFrame(
        [
            {
                "brand": "X",
                "vertical": "Beauty",
                "period": "P1",
                "gmv_cr": 100.0,
                "nsv_cr": 120.0,
                "visits_mn": 10.0,
                "orders_mn": 1.0,
                "aov_inr": 1000.0,
                "ebitda_pct": 5.0,
            }
        ]
    )
    report = validate_quarterly_df(bad)
    assert report.has_errors
    assert any(i.check == "nsv_exceeds_gmv" for i in report.issues)


def test_validator_catches_duplicates_and_negatives():
    row = {
        "brand": "X",
        "vertical": "Beauty",
        "period": "P1",
        "gmv_cr": -50.0,
        "nsv_cr": 10.0,
        "visits_mn": 5.0,
        "orders_mn": 1.0,
        "aov_inr": 500.0,
        "ebitda_pct": -4.0,  # allowed to be negative
    }
    df = pd.DataFrame([row, row])
    report = validate_quarterly_df(df)
    checks = {i.check for i in report.issues if i.level == "ERROR"}
    assert "duplicate_rows" in checks
    assert "negative_amount" in checks


def test_validator_orders_aov_note_between_2_and_5_pct():
    df = pd.DataFrame(
        [
            {
                "brand": "X",
                "vertical": "Beauty",
                "period": "P1",
                "gmv_cr": 100.0,
                "nsv_cr": 60.0,
                "visits_mn": 10.0,
                "orders_mn": 1.0,
                "aov_inr": 970.0,  # implied GMV = 97.0 cr -> 3.0% diff
                "ebitda_pct": 5.0,
            },
            {
                "brand": "X",
                "vertical": "Beauty",
                "period": "P2",
                "gmv_cr": 100.0,
                "nsv_cr": 60.0,
                "visits_mn": 10.0,
                "orders_mn": 1.0,
                "aov_inr": 1000.0,
                "ebitda_pct": 5.0,
            },
        ]
    )
    report = validate_quarterly_df(df)
    assert not report.has_errors
    assert any(i.check == "orders_aov_gap" and i.level == "NOTE" for i in report.issues)


def test_sql_yoy_comparison_returns_expected_changes():
    conn = load_quarterly_to_sqlite(DATA_PATH)
    res = run_named_query(
        conn,
        "quarterly_yoy_comparison",
        params={"period_a": "Q2_FY26", "period_b": "Q2_FY27"},
    )
    assert len(res) == 2

    beauty = res[res["vertical"] == "Beauty"].iloc[0]
    assert beauty["gmv_a"] == 3551
    assert beauty["gmv_b"] == 4454
    assert beauty["gmv_change"] == pytest.approx(903.0)
    assert beauty["gmv_pct_change"] == pytest.approx(25.43, abs=0.01)

    fashion = res[res["vertical"] == "Fashion"].iloc[0]
    assert fashion["nsv_change"] == pytest.approx(163.0)
    assert fashion["nsv_pct_change"] == pytest.approx(47.11, abs=0.01)


def test_sql_totals_and_reconciliation_queries():
    conn = load_quarterly_to_sqlite(DATA_PATH)
    totals = run_named_query(
        conn,
        "quarterly_totals_comparison",
        params={"period_a": "Q2_FY26", "period_b": "Q2_FY27"},
    )
    assert len(totals) == 1
    row = totals.iloc[0]
    assert row["gmv_a"] == pytest.approx(4731.0)
    assert row["gmv_b"] == pytest.approx(6128.0)
    assert row["gmv_change"] == pytest.approx(1397.0)

    recon = run_named_query(conn, "orders_aov_reconciliation")
    assert len(recon) == 3  # Q1 Beauty, Q1 Fashion, Q2_FY27 Fashion
    q1_beauty = recon[
        (recon["vertical"] == "Beauty") & (recon["period"] == "Q1_FY26")
    ].iloc[0]
    assert q1_beauty["implied_gmv_cr"] == pytest.approx(2913.05)
    assert q1_beauty["gap_pct"] == pytest.approx(-9.19, abs=0.01)
