"""Tests for Part 3: synthetic data generation, 3 planted scenarios, SQL, and Bridge 6A."""

from pathlib import Path
import pandas as pd
import pytest

from src.db import load_transactions_to_sqlite, run_named_query
from src.decomposer import decompose_transaction_bridge
from src.generate_data import generate_synthetic_data


DATA_DIR = Path(__file__).resolve().parent.parent / "data"
REQUIRED_COLS = [
    "order_id",
    "order_date",
    "customer_id",
    "customer_type",
    "brand_vertical",
    "category",
    "sku",
    "channel",
    "list_price",
    "unit_cost",
    "discount_amt",
    "quantity",
    "is_bundle",
    "is_returned",
    "return_reason",
]


def test_synthetic_data_schema_size_and_seed_reproducibility():
    df1 = generate_synthetic_data(seed=42)
    df2 = generate_synthetic_data(seed=42)

    assert 20_000 <= len(df1) <= 50_000
    assert list(df1.columns) == REQUIRED_COLS
    assert df1.equals(df2)
    assert set(df1["brand_vertical"].unique()) == {"Fashion", "Skincare", "Makeup"}
    assert set(df1["channel"].unique()) == {"App", "Marketplace", "Store"}
    assert set(df1["customer_type"].unique()) == {"New", "Returning"}


def test_sample_pair_files_match_sep_and_oct():
    a = pd.read_csv(DATA_DIR / "sample_period_a.csv")
    b = pd.read_csv(DATA_DIR / "sample_period_b.csv")

    assert list(a.columns) == REQUIRED_COLS
    assert list(b.columns) == REQUIRED_COLS
    assert pd.to_datetime(a["order_date"]).dt.month.eq(9).all()
    assert pd.to_datetime(b["order_date"]).dt.month.eq(10).all()


def test_three_planted_scenarios_visible_in_sql():
    conn = load_transactions_to_sqlite(DATA_DIR / "fashion_sale_sample.csv")
    mom = run_named_query(
        conn, "scenario_vertical_mom", {"month_a": "2026-09", "month_b": "2026-10"}
    ).set_index("brand_vertical")

    # Scenario 1: Makeup orders rise ~30%, discounts jump, return rate jumps, GM% drops.
    makeup = mom.loc["Makeup"]
    assert 22 <= makeup["orders_pct_change"] <= 42
    assert makeup["disc_pct_b"] > makeup["disc_pct_a"] + 15
    assert makeup["return_rate_b"] > makeup["return_rate_a"] + 8
    assert makeup["gm_pct_b"] < makeup["gm_pct_a"]

    # Scenario 3: Fashion gross sales rise, return rate surges.
    fashion = mom.loc["Fashion"]
    assert fashion["gross_b"] > fashion["gross_a"]
    assert fashion["return_rate_b"] > fashion["return_rate_a"] + 6

    # Scenario 2: Skincare Serums returning customer share and bundles trend upward.
    serums = run_named_query(conn, "skincare_serums_replenishment")
    assert len(serums) == 9
    assert serums.iloc[-1]["returning_customer_share_pct"] > serums.iloc[0]["returning_customer_share_pct"]
    assert serums.iloc[-1]["bundle_attachment_pct"] > serums.iloc[0]["bundle_attachment_pct"]


def test_bridge_6a_reconciles_on_sep_vs_oct():
    df_a = pd.read_csv(DATA_DIR / "sample_period_a.csv")
    df_b = pd.read_csv(DATA_DIR / "sample_period_b.csv")
    res = decompose_transaction_bridge(df_a, df_b, "2026-09", "2026-10")

    assert len(res.drivers) == 5
    assert abs(res.residual) < 1e-6
    assert sum(d.impact for d in res.drivers) == pytest.approx(res.total_change, abs=1e-6)
    impacts = [abs(d.impact) for d in res.drivers]
    assert impacts == sorted(impacts, reverse=True)


def test_bridge_6a_handles_new_and_discontinued_segments():
    df_a = pd.DataFrame(
        [
            {
                "category": "OldCat",
                "channel": "App",
                "list_price": 100.0,
                "discount_amt": 10.0,
                "quantity": 2,
                "is_returned": 0,
            },
            {
                "category": "Core",
                "channel": "App",
                "list_price": 200.0,
                "discount_amt": 0.0,
                "quantity": 1,
                "is_returned": 0,
            },
        ]
    )
    df_b = pd.DataFrame(
        [
            {
                "category": "NewCat",
                "channel": "Store",
                "list_price": 150.0,
                "discount_amt": 0.0,
                "quantity": 3,
                "is_returned": 1,
            },
            {
                "category": "Core",
                "channel": "App",
                "list_price": 220.0,
                "discount_amt": 20.0,
                "quantity": 2,
                "is_returned": 0,
            },
        ]
    )
    res = decompose_transaction_bridge(df_a, df_b, "A", "B")
    assert abs(res.residual) < 1e-9
    assert sum(d.impact for d in res.drivers) == pytest.approx(res.total_change, abs=1e-9)
