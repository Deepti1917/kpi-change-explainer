"""Generate SYNTHETIC e-commerce transaction data with 3 planted business scenarios.

Outputs (all synthetic, fixed seed):
- data/fashion_sale_sample.csv  (full 9-month dataset, Apr-Dec 2026, ~30k rows)
- data/sample_period_a.csv      (September 2026)
- data/sample_period_b.csv      (October 2026)
"""

from pathlib import Path
import numpy as np
import pandas as pd


DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# Product catalog: (vertical, category, sku, list_price, unit_cost, base_weight)
CATALOG = [
    # Fashion (End-of-season return drag in October)
    ("Fashion", "Dresses", "FSH-DRS-001", 2499.0, 950.0, 1.0),
    ("Fashion", "Dresses", "FSH-DRS-002", 2999.0, 1150.0, 0.8),
    ("Fashion", "Tops", "FSH-TOP-001", 1299.0, 480.0, 1.2),
    ("Fashion", "Kurtas", "FSH-KRT-001", 1899.0, 720.0, 1.0),
    # Skincare (Replenishment lift through returning customers & bundles)
    ("Skincare", "Serums", "SKN-SRM-001", 899.0, 260.0, 1.3),
    ("Skincare", "Serums", "SKN-SRM-002", 1199.0, 350.0, 0.9),
    ("Skincare", "Moisturizers", "SKN-MST-001", 749.0, 230.0, 1.0),
    ("Skincare", "Cleansers", "SKN-CLN-001", 499.0, 155.0, 0.9),
    # Makeup (Festive discount trap in October)
    ("Makeup", "Lipsticks", "MKP-LIP-001", 699.0, 210.0, 1.1),
    ("Makeup", "Foundations", "MKP-FND-001", 1299.0, 390.0, 1.0),
    ("Makeup", "Foundations", "MKP-FND-002", 1599.0, 480.0, 0.7),
    ("Makeup", "Eyeshadows", "MKP-EYE-001", 1099.0, 330.0, 0.8),
]

CHANNELS = ["App", "Marketplace", "Store"]
CHANNEL_PROBS = [0.55, 0.30, 0.15]


def generate_synthetic_data(seed: int = 42) -> pd.DataFrame:
    """Create 9 months (Apr-Dec 2026) of synthetic D2C retail transactions."""
    rng = np.random.default_rng(seed)
    months = pd.date_range("2026-04-01", "2026-12-01", freq="MS")

    rows: list[dict] = []
    order_num = 100001

    # Split catalog by vertical so we can control scenario volumes clearly.
    by_vertical = {"Fashion": [], "Skincare": [], "Makeup": []}
    for item in CATALOG:
        by_vertical[item[0]].append(item)

    for m_idx, month_start in enumerate(months):
        month_num = month_start.month
        days_in_month = month_start.days_in_month

        # Base monthly line counts per vertical (~3,100-3,900/month -> ~30k total).
        fashion_n = 1100
        skincare_n = 1050 + m_idx * 35  # steady base growth across months
        makeup_n = 1050

        # Scenario 1 (Makeup): Festive discount trap in October (+30% orders)
        if month_num == 10:
            makeup_n = int(round(makeup_n * 1.32))
        elif month_num == 11:
            makeup_n = int(round(makeup_n * 1.15))

        # Scenario 2 (Skincare): Extra replenishment lift peaking in October+
        if month_num >= 10:
            skincare_n = int(round(skincare_n * 1.14))

        # Scenario 3 (Fashion): End-of-season sale pushes gross volume up in October
        if month_num == 10:
            fashion_n = int(round(fashion_n * 1.28))

        vertical_counts = {
            "Fashion": fashion_n,
            "Skincare": skincare_n,
            "Makeup": makeup_n,
        }

        # Returning customer pools grow modestly over time for replenishment realism.
        returning_pool = 3500 + m_idx * 300
        new_pool_start = 50000 + m_idx * 4000

        for vertical, n_lines in vertical_counts.items():
            items = by_vertical[vertical]
            weights = np.array([it[5] for it in items], dtype=float)
            weights /= weights.sum()

            sku_indices = rng.choice(len(items), size=n_lines, p=weights)
            day_offsets = rng.integers(0, days_in_month, size=n_lines)
            channels = rng.choice(CHANNELS, size=n_lines, p=CHANNEL_PROBS)

            # Determine customer_type probability by vertical & month.
            if vertical == "Skincare":
                # Scenario 2: higher returning customer share in later months
                p_returning = min(0.76, 0.50 + m_idx * 0.032)
            elif vertical == "Makeup":
                p_returning = 0.45 if month_num != 10 else 0.42
            else:
                p_returning = 0.40

            is_returning_arr = rng.random(n_lines) < p_returning

            for i in range(n_lines):
                _, category, sku, list_price, unit_cost, _ = items[sku_indices[i]]
                order_date = (month_start + pd.Timedelta(days=int(day_offsets[i]))).strftime("%Y-%m-%d")
                channel = str(channels[i])
                is_ret_cust = bool(is_returning_arr[i])
                customer_type = "Returning" if is_ret_cust else "New"
                customer_id = (
                    f"C{rng.integers(1, returning_pool):05d}"
                    if is_ret_cust
                    else f"C{new_pool_start + i:06d}"
                )

                # Quantities and bundles
                qty = int(rng.choice([1, 2, 3], p=[0.74, 0.21, 0.05]))
                if vertical == "Skincare" and category == "Serums":
                    # Scenario 2: steady bundle growth in Skincare Serums
                    p_bundle = min(0.55, 0.16 + m_idx * 0.045)
                    is_bundle = int(rng.random() < p_bundle)
                    if is_bundle and qty == 1:
                        qty = 2
                else:
                    is_bundle = int(rng.random() < 0.08)

                line_gross = list_price * qty

                # Discount rates (controlled per scenario)
                if vertical == "Makeup" and month_num == 10:
                    # Scenario 1: Heavy festive discounts (28% - 42%)
                    disc_pct = rng.uniform(0.28, 0.42)
                elif vertical == "Makeup":
                    disc_pct = rng.uniform(0.05, 0.14)
                elif vertical == "Fashion" and month_num == 10:
                    # Mild EOSS markdown (10% - 18%)
                    disc_pct = rng.uniform(0.10, 0.18)
                elif vertical == "Fashion":
                    disc_pct = rng.uniform(0.05, 0.12)
                else:
                    # Skincare steady light discount
                    disc_pct = rng.uniform(0.04, 0.10)

                discount_amt = round(line_gross * disc_pct, 2)
                # Ensure some Fashion lines are sold full-price for Full-Price Share KPI
                if vertical == "Fashion" and month_num != 10 and rng.random() < 0.45:
                    discount_amt = 0.0
                elif vertical == "Fashion" and month_num == 10 and rng.random() < 0.22:
                    discount_amt = 0.0

                # Returns & reasons
                if vertical == "Makeup" and month_num == 10:
                    # Scenario 1: Shade-mismatch returns spike in October
                    ret_prob = 0.22 if category == "Foundations" else 0.16
                    is_returned = int(rng.random() < ret_prob)
                    reason = (
                        str(rng.choice(["Shade Mismatch", "Damaged"], p=[0.85, 0.15]))
                        if is_returned
                        else ""
                    )
                elif vertical == "Makeup":
                    is_returned = int(rng.random() < 0.06)
                    reason = (
                        str(rng.choice(["Shade Mismatch", "Damaged"], p=[0.70, 0.30]))
                        if is_returned
                        else ""
                    )
                elif vertical == "Fashion" and month_num == 10:
                    # Scenario 3: Size/Fit returns surge to cancel roughly half the EOSS gain
                    is_returned = int(rng.random() < 0.28)
                    reason = (
                        str(rng.choice(["Size/Fit", "Damaged"], p=[0.90, 0.10]))
                        if is_returned
                        else ""
                    )
                elif vertical == "Fashion":
                    is_returned = int(rng.random() < 0.15)
                    reason = (
                        str(rng.choice(["Size/Fit", "Damaged"], p=[0.85, 0.15]))
                        if is_returned
                        else ""
                    )
                else:
                    # Skincare has low return rate
                    is_returned = int(rng.random() < 0.03)
                    reason = "Damaged" if is_returned else ""

                rows.append(
                    {
                        "order_id": f"ORD-{order_num}",
                        "order_date": order_date,
                        "customer_id": customer_id,
                        "customer_type": customer_type,
                        "brand_vertical": vertical,
                        "category": category,
                        "sku": sku,
                        "channel": channel,
                        "list_price": list_price,
                        "unit_cost": unit_cost,
                        "discount_amt": discount_amt,
                        "quantity": qty,
                        "is_bundle": is_bundle,
                        "is_returned": is_returned,
                        "return_reason": reason,
                    }
                )
                order_num += 1

    return pd.DataFrame(rows)


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    df = generate_synthetic_data(seed=42)

    full_path = DATA_DIR / "fashion_sale_sample.csv"
    df.to_csv(full_path, index=False)

    # Export September (Period A) and October (Period B) sample pair.
    dates = pd.to_datetime(df["order_date"])
    sep = df[(dates.dt.year == 2026) & (dates.dt.month == 9)]
    oct_ = df[(dates.dt.year == 2026) & (dates.dt.month == 10)]

    sep.to_csv(DATA_DIR / "sample_period_a.csv", index=False)
    oct_.to_csv(DATA_DIR / "sample_period_b.csv", index=False)

    print(f"Saved {len(df):,} synthetic rows to {full_path}")
    print(f"Saved Period A (Sep 2026): {len(sep):,} rows -> sample_period_a.csv")
    print(f"Saved Period B (Oct 2026): {len(oct_):,} rows -> sample_period_b.csv")


if __name__ == "__main__":
    main()
