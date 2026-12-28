"""Single source of truth for KPI formulas, business presets, and A-vs-B calculations."""

from dataclasses import dataclass
import pandas as pd

from src.decomposer import (
    BridgeResult,
    decompose_ebitda_bridge,
    decompose_gmv_nsv_lmdi,
    decompose_transaction_bridge,
    lmdi_decompose,
)


@dataclass(frozen=True)
class KPIDef:
    """One built-in KPI definition."""

    name: str
    formula: str
    is_pct: bool
    unit: str
    required_cols: tuple[str, ...]
    breakdown_type: str  # "bridge_6a", "bridge_6b", "bridge_6c", "lmdi", or "segment_pp"


# Single definition table for every KPI across transaction and quarterly files.
KPI_REGISTRY: dict[str, KPIDef] = {
    "Net Revenue": KPIDef(
        name="Net Revenue",
        formula="sum((list_price * qty - discount_amt) * (1 - is_returned))",
        is_pct=False,
        unit="₹",
        required_cols=("list_price", "quantity", "discount_amt", "is_returned"),
        breakdown_type="bridge_6a",
    ),
    "Gross Sales": KPIDef(
        name="Gross Sales",
        formula="sum(list_price * quantity)",
        is_pct=False,
        unit="₹",
        required_cols=("list_price", "quantity"),
        breakdown_type="segment_pp",
    ),
    "Orders": KPIDef(
        name="Orders",
        formula="count(distinct order_id)",
        is_pct=False,
        unit="orders",
        required_cols=("order_id",),
        breakdown_type="segment_pp",
    ),
    "Units Sold": KPIDef(
        name="Units Sold",
        formula="sum(quantity)",
        is_pct=False,
        unit="units",
        required_cols=("quantity",),
        breakdown_type="segment_pp",
    ),
    "AOV": KPIDef(
        name="AOV",
        formula="Net Revenue / Orders",
        is_pct=False,
        unit="₹",
        required_cols=("order_id", "list_price", "quantity", "discount_amt", "is_returned"),
        breakdown_type="lmdi",
    ),
    "ASP": KPIDef(
        name="ASP",
        formula="Net Sales before returns / Units Sold",
        is_pct=False,
        unit="₹",
        required_cols=("list_price", "quantity", "discount_amt"),
        breakdown_type="lmdi",
    ),
    "UPT": KPIDef(
        name="UPT",
        formula="Units Sold / Orders",
        is_pct=False,
        unit="units/order",
        required_cols=("order_id", "quantity"),
        breakdown_type="lmdi",
    ),
    "Discount %": KPIDef(
        name="Discount %",
        formula="100 * sum(discount_amt) / sum(list_price * quantity)",
        is_pct=True,
        unit="%",
        required_cols=("list_price", "quantity", "discount_amt"),
        breakdown_type="segment_pp",
    ),
    "Return Rate": KPIDef(
        name="Return Rate",
        formula="100 * sum(is_returned) / count(rows)",
        is_pct=True,
        unit="%",
        required_cols=("is_returned",),
        breakdown_type="segment_pp",
    ),
    "Gross Margin %": KPIDef(
        name="Gross Margin %",
        formula="100 * (Net Revenue - COGS_kept_and_damaged) / Net Revenue",
        is_pct=True,
        unit="%",
        required_cols=("list_price", "unit_cost", "quantity", "discount_amt", "is_returned", "return_reason"),
        breakdown_type="segment_pp",
    ),
    "Returning Customer Share": KPIDef(
        name="Returning Customer Share",
        formula="100 * unique returning customers / all unique customers",
        is_pct=True,
        unit="%",
        required_cols=("customer_id", "customer_type"),
        breakdown_type="segment_pp",
    ),
    "Full-Price Share": KPIDef(
        name="Full-Price Share",
        formula="100 * units with discount_amt = 0 / all units sold",
        is_pct=True,
        unit="%",
        required_cols=("quantity", "discount_amt"),
        breakdown_type="segment_pp",
    ),
    "Hero SKU Share": KPIDef(
        name="Hero SKU Share",
        formula="100 * Net Revenue of top 3 SKUs / total Net Revenue",
        is_pct=True,
        unit="%",
        required_cols=("sku", "list_price", "quantity", "discount_amt", "is_returned"),
        breakdown_type="segment_pp",
    ),
    "Bundle Attachment Rate": KPIDef(
        name="Bundle Attachment Rate",
        formula="100 * sum(is_bundle) / count(rows)",
        is_pct=True,
        unit="%",
        required_cols=("is_bundle",),
        breakdown_type="segment_pp",
    ),
    "Conversion Rate": KPIDef(
        name="Conversion Rate",
        formula="100 * Orders / Visits",
        is_pct=True,
        unit="%",
        required_cols=("orders_mn", "visits_mn"),
        breakdown_type="lmdi",
    ),
    "GMV": KPIDef(
        name="GMV",
        formula="sum(gmv_cr)",
        is_pct=False,
        unit="₹ cr",
        required_cols=("gmv_cr",),
        breakdown_type="bridge_6b",
    ),
    "NSV": KPIDef(
        name="NSV",
        formula="sum(nsv_cr)",
        is_pct=False,
        unit="₹ cr",
        required_cols=("gmv_cr", "nsv_cr"),
        breakdown_type="bridge_6b",
    ),
    "EBITDA": KPIDef(
        name="EBITDA",
        formula="sum(nsv_cr * ebitda_pct / 100)",
        is_pct=False,
        unit="₹ cr",
        required_cols=("nsv_cr", "ebitda_pct", "vertical", "period"),
        breakdown_type="bridge_6c",
    ),
}

BUSINESS_KPIS: dict[str, list[str]] = {
    "D2C Retail": [
        "Net Revenue",
        "Gross Sales",
        "Orders",
        "AOV",
        "Units Sold",
        "Discount %",
        "Return Rate",
        "Gross Margin %",
        "Returning Customer Share",
    ],
    "Fashion and Apparel": [
        "Net Revenue",
        "Orders",
        "AOV",
        "ASP",
        "UPT",
        "Discount %",
        "Return Rate",
        "Gross Margin %",
        "Full-Price Share",
    ],
    "Makeup": [
        "Net Revenue",
        "Orders",
        "AOV",
        "Units Sold",
        "Discount %",
        "Return Rate",
        "Gross Margin %",
        "Hero SKU Share",
    ],
    "Skincare": [
        "Net Revenue",
        "Orders",
        "AOV",
        "UPT",
        "Return Rate",
        "Gross Margin %",
        "Returning Customer Share",
        "Bundle Attachment Rate",
    ],
}


def available_kpis(business: str, columns: list[str] | set[str]) -> tuple[list[str], dict[str, list[str]]]:
    """Return (supported KPIs, missing_cols_by_kpi) for a business and uploaded CSV columns."""
    col_set = set(columns)
    candidates = list(BUSINESS_KPIS.get(business, []))
    # Add optional KPIs automatically when their columns exist.
    for extra in ("Conversion Rate", "GMV", "NSV", "EBITDA"):
        if extra not in candidates and set(KPI_REGISTRY[extra].required_cols).issubset(col_set):
            candidates.append(extra)

    supported: list[str] = []
    missing: dict[str, list[str]] = {}
    for kpi in candidates:
        req = KPI_REGISTRY[kpi].required_cols
        miss = [c for c in req if c not in col_set]
        if miss:
            missing[kpi] = miss
        else:
            supported.append(kpi)
    return supported, missing


def _filter_business(df: pd.DataFrame, business: str) -> pd.DataFrame:
    """Filter transaction rows to the selected vertical when brand_vertical exists."""
    if "brand_vertical" not in df.columns or business == "D2C Retail":
        return df
    mapping = {
        "Fashion and Apparel": "Fashion",
        "Makeup": "Makeup",
        "Skincare": "Skincare",
    }
    target = mapping.get(business)
    if target is None:
        return df
    filtered = df[df["brand_vertical"] == target]
    return filtered if not filtered.empty else df


def compute_kpi_value(df: pd.DataFrame, kpi: str) -> float | None:
    """Calculate a single KPI value on a DataFrame using KPI_REGISTRY formulas."""
    if df.empty:
        return None

    if kpi == "Gross Sales":
        return float((df["list_price"] * df["quantity"]).sum())
    if kpi == "Net Revenue":
        gross = df["list_price"] * df["quantity"]
        return float(((gross - df["discount_amt"]) * (1 - df["is_returned"])).sum())
    if kpi == "Orders":
        return float(df["order_id"].nunique())
    if kpi == "Units Sold":
        return float(df["quantity"].sum())
    if kpi == "AOV":
        orders = df["order_id"].nunique()
        if orders == 0:
            return None
        return float(compute_kpi_value(df, "Net Revenue") / orders)
    if kpi == "ASP":
        units = float(df["quantity"].sum())
        if units == 0:
            return None
        net_before = float((df["list_price"] * df["quantity"] - df["discount_amt"]).sum())
        return net_before / units
    if kpi == "UPT":
        orders = df["order_id"].nunique()
        if orders == 0:
            return None
        return float(df["quantity"].sum()) / orders
    if kpi == "Discount %":
        gross = float((df["list_price"] * df["quantity"]).sum())
        if gross == 0:
            return None
        return 100.0 * float(df["discount_amt"].sum()) / gross
    if kpi == "Return Rate":
        return 100.0 * float(df["is_returned"].sum()) / len(df)
    if kpi == "Gross Margin %":
        net_rev = compute_kpi_value(df, "Net Revenue")
        if not net_rev:
            return None
        reason = df["return_reason"].fillna("")
        keep_cogs = (df["is_returned"] == 0) | (reason == "Damaged")
        cogs = float((df.loc[keep_cogs, "unit_cost"] * df.loc[keep_cogs, "quantity"]).sum())
        return 100.0 * (net_rev - cogs) / net_rev
    if kpi == "Returning Customer Share":
        total_cust = df["customer_id"].nunique()
        if total_cust == 0:
            return None
        ret_cust = df.loc[df["customer_type"] == "Returning", "customer_id"].nunique()
        return 100.0 * ret_cust / total_cust
    if kpi == "Full-Price Share":
        units = float(df["quantity"].sum())
        if units == 0:
            return None
        fp_units = float(df.loc[df["discount_amt"] == 0, "quantity"].sum())
        return 100.0 * fp_units / units
    if kpi == "Hero SKU Share":
        net_rev = compute_kpi_value(df, "Net Revenue")
        if not net_rev:
            return None
        line_net = (df["list_price"] * df["quantity"] - df["discount_amt"]) * (1 - df["is_returned"])
        top3 = line_net.groupby(df["sku"]).sum().nlargest(3).sum()
        return 100.0 * float(top3) / net_rev
    if kpi == "Bundle Attachment Rate":
        return 100.0 * float(df["is_bundle"].sum()) / len(df)
    if kpi == "GMV":
        return float(df["gmv_cr"].sum())
    if kpi == "NSV":
        return float(df["nsv_cr"].sum())
    if kpi == "EBITDA":
        return float((df["nsv_cr"] * df["ebitda_pct"] / 100.0).sum())
    if kpi == "Conversion Rate":
        visits = float(df["visits_mn"].sum())
        if visits == 0:
            return None
        return 100.0 * float(df["orders_mn"].sum()) / visits
    return None


def compute_kpi_summary_table(
    df_a: pd.DataFrame,
    df_b: pd.DataFrame,
    kpis: list[str],
    business: str,
) -> pd.DataFrame:
    """Build Period A vs Period B summary table for the selected KPIs."""
    a = _filter_business(df_a, business)
    b = _filter_business(df_b, business)

    rows = []
    for kpi in kpis:
        meta = KPI_REGISTRY[kpi]
        va = compute_kpi_value(a, kpi)
        vb = compute_kpi_value(b, kpi)
        if va is None or vb is None:
            change, pct_change = None, None
        elif meta.is_pct:
            change = vb - va
            pct_change = vb - va  # Percentage KPIs report percentage-point change.
        else:
            change = vb - va
            pct_change = ((vb - va) / va * 100.0) if va != 0 else None

        rows.append(
            {
                "KPI": kpi,
                "Period A": round(va, 2) if va is not None else None,
                "Period B": round(vb, 2) if vb is not None else None,
                "Change": round(change, 2) if change is not None else None,
                "Change (% / pp)": round(pct_change, 2) if pct_change is not None else None,
                "Unit": "pp" if meta.is_pct else "%",
                "Formula": meta.formula,
            }
        )
    return pd.DataFrame(rows)


def compute_segment_change(
    df_a: pd.DataFrame,
    df_b: pd.DataFrame,
    kpi: str,
    business: str,
) -> pd.DataFrame:
    """Show KPI change by segment (category or vertical) when no waterfall is used."""
    a = _filter_business(df_a, business)
    b = _filter_business(df_b, business)
    seg_col = "category" if "category" in a.columns else ("vertical" if "vertical" in a.columns else None)
    if seg_col is None:
        return pd.DataFrame(columns=["Segment", "Period A", "Period B", "Change"])

    segs = sorted(set(a[seg_col].dropna().unique()) | set(b[seg_col].dropna().unique()))
    rows = []
    for seg in segs:
        va = compute_kpi_value(a[a[seg_col] == seg], kpi)
        vb = compute_kpi_value(b[b[seg_col] == seg], kpi)
        if va is None or vb is None:
            continue
        rows.append(
            {
                "Segment": str(seg),
                "Period A": round(va, 2),
                "Period B": round(vb, 2),
                "Change": round(vb - va, 2),
            }
        )
    return pd.DataFrame(rows).sort_values("Change", key=lambda s: s.abs(), ascending=False)


def build_kpi_bridge(
    df_a: pd.DataFrame,
    df_b: pd.DataFrame,
    kpi: str,
    business: str,
    period_a: str = "Period A",
    period_b: str = "Period B",
) -> BridgeResult | None:
    """Return an additive BridgeResult for KPIs that support a waterfall, else None."""
    a = _filter_business(df_a, business)
    b = _filter_business(df_b, business)
    meta = KPI_REGISTRY[kpi]

    if meta.breakdown_type == "bridge_6a":
        return decompose_transaction_bridge(a, b, period_a=period_a, period_b=period_b)

    if meta.breakdown_type == "bridge_6b" and "gmv_cr" in a.columns:
        row_a = a.iloc[0].to_dict()
        row_b = b.iloc[0].to_dict()
        return decompose_gmv_nsv_lmdi(row_a, row_b, kpi=kpi)

    if meta.breakdown_type == "bridge_6c" and {"nsv_cr", "ebitda_pct", "vertical", "period"}.issubset(a.columns):
        combined = pd.concat([a, b], ignore_index=True)
        return decompose_ebitda_bridge(combined, period_a=str(a["period"].iloc[0]), period_b=str(b["period"].iloc[0]))

    if meta.breakdown_type == "lmdi" and kpi == "AOV":
        rev_a = compute_kpi_value(a, "Net Revenue")
        rev_b = compute_kpi_value(b, "Net Revenue")
        ord_a = compute_kpi_value(a, "Orders")
        ord_b = compute_kpi_value(b, "Orders")
        val_a = compute_kpi_value(a, "AOV")
        val_b = compute_kpi_value(b, "AOV")
        drivers, err = lmdi_decompose(
            val_a,
            val_b,
            [("Net Revenue", rev_a, rev_b, 1), ("Orders (inverse)", ord_a, ord_b, -1)],
        )
        if drivers is None:
            return BridgeResult(kpi=kpi, period_a=period_a, period_b=period_b, value_a=val_a or 0, value_b=val_b or 0, total_change=(val_b or 0) - (val_a or 0), note=err)
        total = val_b - val_a
        residual = total - sum(d.impact for d in drivers)
        ranked = sorted(drivers, key=lambda d: abs(d.impact), reverse=True)
        for d in ranked:
            d.pct_of_change = (d.impact / total * 100.0) if total else None
        return BridgeResult(kpi=kpi, period_a=period_a, period_b=period_b, value_a=val_a, value_b=val_b, total_change=total, drivers=ranked, residual=residual)

    if meta.breakdown_type == "lmdi" and kpi == "Conversion Rate":
        ord_a, ord_b = float(a["orders_mn"].sum()), float(b["orders_mn"].sum())
        vis_a, vis_b = float(a["visits_mn"].sum()), float(b["visits_mn"].sum())
        val_a, val_b = compute_kpi_value(a, kpi), compute_kpi_value(b, kpi)
        drivers, err = lmdi_decompose(
            val_a,
            val_b,
            [("Orders", ord_a, ord_b, 1), ("Visits (inverse)", vis_a, vis_b, -1)],
        )
        if drivers is None:
            return BridgeResult(kpi=kpi, period_a=period_a, period_b=period_b, value_a=val_a or 0, value_b=val_b or 0, total_change=(val_b or 0) - (val_a or 0), note=err)
        total = val_b - val_a
        residual = total - sum(d.impact for d in drivers)
        ranked = sorted(drivers, key=lambda d: abs(d.impact), reverse=True)
        for d in ranked:
            d.pct_of_change = (d.impact / total * 100.0) if total else None
        return BridgeResult(kpi=kpi, period_a=period_a, period_b=period_b, value_a=val_a, value_b=val_b, total_change=total, drivers=ranked, residual=residual)

    return None
