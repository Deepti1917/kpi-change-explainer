"""Quarterly KPI decomposition bridges (6B GMV/NSV via LMDI, 6C EBITDA) and ranking."""

from dataclasses import dataclass, field
import math
import pandas as pd


@dataclass
class Driver:
    """One ranked driver in a KPI bridge."""

    name: str
    impact: float
    pct_of_change: float | None = None
    segment: str | None = None


@dataclass
class BridgeResult:
    """Output of a decomposition bridge, proving drivers sum to Period B - Period A."""

    kpi: str
    period_a: str
    period_b: str
    value_a: float
    value_b: float
    total_change: float
    drivers: list[Driver] = field(default_factory=list)
    residual: float = 0.0
    note: str | None = None
    best_segment: str | None = None
    worst_segment: str | None = None

    def top_drivers(self, n: int = 5) -> list[Driver]:
        """Return up to top n drivers ranked by absolute impact."""
        return self.drivers[:n]

    def to_dataframe(self) -> pd.DataFrame:
        """Return drivers as a clean DataFrame for tables, charts, or inspection."""
        rows = [
            {
                "driver": d.name,
                "segment": d.segment,
                "impact": round(d.impact, 4),
                "pct_of_change": None if d.pct_of_change is None else round(d.pct_of_change, 2),
            }
            for d in self.drivers
        ]
        return pd.DataFrame(rows)


def _rank_drivers(drivers: list[Driver], total_change: float) -> tuple[list[Driver], float]:
    """Rank drivers by abs(impact), compute % share of change, and calculate rounding residual."""
    ranked = sorted(drivers, key=lambda d: abs(d.impact), reverse=True)
    for d in ranked:
        if math.isclose(total_change, 0.0, abs_tol=1e-12):
            d.pct_of_change = None
        else:
            d.pct_of_change = (d.impact / total_change) * 100.0
    residual = total_change - sum(d.impact for d in ranked)
    return ranked, residual


def _log_mean(a: float, b: float) -> float:
    """Logarithmic mean L = (b - a) / (ln(b) - ln(a)), or a when a == b."""
    if math.isclose(a, b, rel_tol=1e-12, abs_tol=1e-12):
        return a
    return (b - a) / (math.log(b) - math.log(a))


def lmdi_decompose(
    value_a: float,
    value_b: float,
    factors: list[tuple[str, float, float, int]],
) -> tuple[list[Driver] | None, str | None]:
    """Run LMDI on a product/ratio KPI.

    Each tuple in factors is (name, val_a, val_b, exponent), where exponent is +1
    for numerator terms and -1 for denominator terms.
    Returns (None, reason) if any value is zero, negative, or missing.
    """
    if value_a is None or value_b is None or value_a <= 0 or value_b <= 0:
        return None, "LMDI requires strictly positive Period A and Period B totals."

    for name, fa, fb, _ in factors:
        if fa is None or fb is None or pd.isna(fa) or pd.isna(fb):
            return None, f"LMDI cannot run because '{name}' is missing."
        if fa <= 0 or fb <= 0:
            return None, f"LMDI cannot run because '{name}' has a zero or negative value."

    log_mean = _log_mean(value_a, value_b)
    drivers = [
        Driver(name=name, impact=log_mean * exp * math.log(fb / fa))
        for name, fa, fb, exp in factors
    ]
    return drivers, None


def decompose_gmv_nsv_lmdi(
    row_a: dict | pd.Series,
    row_b: dict | pd.Series,
    kpi: str = "GMV",
) -> BridgeResult:
    """Bridge 6B: Decompose GMV or NSV change using LMDI.

    Full bridge: GMV = Visits x (Orders / Visits) x (GMV / Orders).
    Fallback when visits_mn is missing: GMV = Orders x (GMV / Orders).
    For NSV: add -(change in (GMV - NSV)).
    """
    period_a = str(row_a["period"])
    period_b = str(row_b["period"])
    vertical = str(row_a.get("vertical", "Total"))

    gmv_a = float(row_a["gmv_cr"])
    gmv_b = float(row_b["gmv_cr"])
    nsv_a = float(row_a["nsv_cr"]) if pd.notna(row_a.get("nsv_cr")) else None
    nsv_b = float(row_b["nsv_cr"]) if pd.notna(row_b.get("nsv_cr")) else None

    if kpi.upper() == "NSV":
        if nsv_a is None or nsv_b is None:
            raise ValueError("NSV values are required for the NSV bridge.")
        target_a, target_b = nsv_a, nsv_b
    else:
        target_a, target_b = gmv_a, gmv_b

    total_change = target_b - target_a

    orders_a = row_a.get("orders_mn")
    orders_b = row_b.get("orders_mn")
    visits_a = row_a.get("visits_mn")
    visits_b = row_b.get("visits_mn")

    has_orders = pd.notna(orders_a) and pd.notna(orders_b) and float(orders_a) > 0 and float(orders_b) > 0
    has_visits = pd.notna(visits_a) and pd.notna(visits_b) and float(visits_a) > 0 and float(visits_b) > 0

    note = None
    if has_visits and has_orders:
        v_a, v_b = float(visits_a), float(visits_b)
        o_a, o_b = float(orders_a), float(orders_b)
        factors = [
            ("Traffic (Visits)", v_a, v_b, 1),
            ("Conversion Rate", o_a / v_a, o_b / v_b, 1),
            ("Basket Size (GMV/Order)", gmv_a / o_a, gmv_b / o_b, 1),
        ]
        drivers, err = lmdi_decompose(gmv_a, gmv_b, factors)
    elif has_orders:
        o_a, o_b = float(orders_a), float(orders_b)
        factors = [
            ("Orders", o_a, o_b, 1),
            ("Basket Size (GMV/Order)", gmv_a / o_a, gmv_b / o_b, 1),
        ]
        drivers, err = lmdi_decompose(gmv_a, gmv_b, factors)
        note = "Fallback used: visits_mn missing, so GMV is split into Orders and Basket Size."
    else:
        drivers, err = None, "Missing visits_mn and/or orders_mn; showing total change only."

    if drivers is None:
        return BridgeResult(
            kpi=f"{kpi.upper()} ({vertical})",
            period_a=period_a,
            period_b=period_b,
            value_a=target_a,
            value_b=target_b,
            total_change=total_change,
            drivers=[],
            residual=total_change,
            note=err,
        )

    # For NSV bridge, subtract the change in the GMV-to-NSV gap.
    if kpi.upper() == "NSV":
        gap_a = gmv_a - nsv_a
        gap_b = gmv_b - nsv_b
        drivers.append(Driver(name="GMV-to-NSV Gap", impact=-(gap_b - gap_a)))

    ranked, residual = _rank_drivers(drivers, total_change)
    return BridgeResult(
        kpi=f"{kpi.upper()} ({vertical})",
        period_a=period_a,
        period_b=period_b,
        value_a=target_a,
        value_b=target_b,
        total_change=total_change,
        drivers=ranked,
        residual=residual,
        note=note,
    )


def decompose_ebitda_bridge(
    df: pd.DataFrame,
    period_a: str,
    period_b: str,
) -> BridgeResult:
    """Bridge 6C: Decompose total EBITDA change across segments.

    EBITDA = sum(NSV_i * margin_i).
    Growth      = (N2 - N1) * sum(s1 * m1)
    Segment Mix = N2 * sum((s2 - s1) * m1)
    Efficiency  = sum(NSV2 * (m2 - m1))
    """
    a = df[df["period"] == period_a].set_index("vertical")
    b = df[df["period"] == period_b].set_index("vertical")
    verticals = sorted(set(a.index) | set(b.index))

    n1 = float(a["nsv_cr"].sum())
    n2 = float(b["nsv_cr"].sum())

    if n1 <= 0 or n2 <= 0:
        eb1 = float((a["nsv_cr"] * a["ebitda_pct"] / 100.0).sum())
        eb2 = float((b["nsv_cr"] * b["ebitda_pct"] / 100.0).sum())
        return BridgeResult(
            kpi="EBITDA (INR cr)",
            period_a=period_a,
            period_b=period_b,
            value_a=eb1,
            value_b=eb2,
            total_change=eb2 - eb1,
            drivers=[],
            residual=eb2 - eb1,
            note="Total NSV must be positive to run the EBITDA bridge.",
        )

    ebitda_a = 0.0
    ebitda_b = 0.0
    weighted_m1 = 0.0
    mix_sum = 0.0
    efficiency_total = 0.0
    segment_deltas: dict[str, float] = {}

    for v in verticals:
        nsv1 = float(a.loc[v, "nsv_cr"]) if v in a.index else 0.0
        nsv2 = float(b.loc[v, "nsv_cr"]) if v in b.index else 0.0
        m1 = float(a.loc[v, "ebitda_pct"]) / 100.0 if v in a.index else 0.0
        m2 = float(b.loc[v, "ebitda_pct"]) / 100.0 if v in b.index else 0.0
        # For a brand-new segment in Period B, treat m1 as m2 so it enters via Mix.
        if v not in a.index:
            m1 = m2

        s1 = nsv1 / n1
        s2 = nsv2 / n2

        seg_eb1 = nsv1 * m1
        seg_eb2 = nsv2 * m2
        ebitda_a += seg_eb1
        ebitda_b += seg_eb2
        segment_deltas[v] = seg_eb2 - seg_eb1

        weighted_m1 += s1 * m1
        mix_sum += (s2 - s1) * m1
        efficiency_total += nsv2 * (m2 - m1)

    growth = (n2 - n1) * weighted_m1
    segment_mix = n2 * mix_sum
    total_change = ebitda_b - ebitda_a

    drivers = [
        Driver(name="Growth (NSV Scale)", impact=growth),
        Driver(name="Segment Mix", impact=segment_mix),
        Driver(name="Efficiency (Margin %)", impact=efficiency_total),
    ]
    ranked, residual = _rank_drivers(drivers, total_change)

    best_seg = max(segment_deltas, key=segment_deltas.get) if segment_deltas else None
    worst_seg = min(segment_deltas, key=segment_deltas.get) if segment_deltas else None

    return BridgeResult(
        kpi="EBITDA (INR cr)",
        period_a=period_a,
        period_b=period_b,
        value_a=ebitda_a,
        value_b=ebitda_b,
        total_change=total_change,
        drivers=ranked,
        residual=residual,
        best_segment=best_seg,
        worst_segment=worst_seg,
    )


def _summarize_segments(df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate transaction rows by segment = category x channel for Bridge 6A."""
    work = df.copy()
    work["segment"] = work["category"].astype(str) + " | " + work["channel"].astype(str)
    work["gross_sales"] = work["list_price"] * work["quantity"]
    work["net_before_returns"] = work["gross_sales"] - work["discount_amt"]
    # Value returns at net price after discount so the bridge reconciles exactly.
    work["returned_net_amt"] = work["net_before_returns"] * work["is_returned"].astype(float)

    grouped = (
        work.groupby("segment", as_index=False)
        .agg(
            qty=("quantity", "sum"),
            gross_sales=("gross_sales", "sum"),
            discount_amt=("discount_amt", "sum"),
            net_before_returns=("net_before_returns", "sum"),
            returns_amt=("returned_net_amt", "sum"),
        )
    )
    grouped["list_p"] = grouped["gross_sales"] / grouped["qty"]
    grouped["disc_p"] = grouped["discount_amt"] / grouped["qty"]
    grouped["p"] = grouped["net_before_returns"] / grouped["qty"]
    grouped["net_rev"] = grouped["net_before_returns"] - grouped["returns_amt"]
    return grouped.set_index("segment")


def decompose_transaction_bridge(
    df_a: pd.DataFrame,
    df_b: pd.DataFrame,
    period_a: str = "Period A",
    period_b: str = "Period B",
) -> BridgeResult:
    """Bridge 6A: Decompose transaction Net Revenue into Volume, Mix, List Price, Discount, Returns.

    Segment = category x channel.
    Returns are valued at net price after discount (Decision #5).
    New segment in Period B sets p1 = p2; discontinued segment has q2 = 0.
    """
    seg_a = _summarize_segments(df_a)
    seg_b = _summarize_segments(df_b)
    segments = sorted(set(seg_a.index) | set(seg_b.index))

    q1_total = float(seg_a["qty"].sum())
    q2_total = float(seg_b["qty"].sum())
    rev_a = float(seg_a["net_rev"].sum())
    rev_b = float(seg_b["net_rev"].sum())
    total_change = rev_b - rev_a

    if q1_total <= 0 or q2_total <= 0:
        return BridgeResult(
            kpi="Net Revenue",
            period_a=period_a,
            period_b=period_b,
            value_a=rev_a,
            value_b=rev_b,
            total_change=total_change,
            drivers=[],
            residual=total_change,
            note="Both periods need positive unit volume for Bridge 6A.",
        )

    p1_avg = 0.0
    mix_sum = 0.0
    list_price_effect = 0.0
    discount_effect = 0.0
    returns_a_total = 0.0
    returns_b_total = 0.0
    segment_deltas: dict[str, float] = {}

    for seg in segments:
        in_a = seg in seg_a.index
        in_b = seg in seg_b.index

        q1 = float(seg_a.loc[seg, "qty"]) if in_a else 0.0
        q2 = float(seg_b.loc[seg, "qty"]) if in_b else 0.0
        r1 = float(seg_a.loc[seg, "returns_amt"]) if in_a else 0.0
        r2 = float(seg_b.loc[seg, "returns_amt"]) if in_b else 0.0

        list_p2 = float(seg_b.loc[seg, "list_p"]) if in_b else float(seg_a.loc[seg, "list_p"])
        disc_p2 = float(seg_b.loc[seg, "disc_p"]) if in_b else float(seg_a.loc[seg, "disc_p"])
        p2 = float(seg_b.loc[seg, "p"]) if in_b else float(seg_a.loc[seg, "p"])

        # For a new segment in Period B, set p1 = p2 (and same for list/discount).
        list_p1 = float(seg_a.loc[seg, "list_p"]) if in_a else list_p2
        disc_p1 = float(seg_a.loc[seg, "disc_p"]) if in_a else disc_p2
        p1 = float(seg_a.loc[seg, "p"]) if in_a else p2

        s1 = q1 / q1_total
        s2 = q2 / q2_total

        p1_avg += s1 * p1
        mix_sum += (s2 - s1) * p1
        list_price_effect += q2 * (list_p2 - list_p1)
        discount_effect += -q2 * (disc_p2 - disc_p1)
        returns_a_total += r1
        returns_b_total += r2

        net1 = float(seg_a.loc[seg, "net_rev"]) if in_a else 0.0
        net2 = float(seg_b.loc[seg, "net_rev"]) if in_b else 0.0
        segment_deltas[seg] = net2 - net1

    volume_effect = (q2_total - q1_total) * p1_avg
    mix_effect = q2_total * mix_sum
    returns_effect = -(returns_b_total - returns_a_total)

    drivers = [
        Driver(name="Volume", impact=volume_effect),
        Driver(name="Mix (Category x Channel)", impact=mix_effect),
        Driver(name="List Price", impact=list_price_effect),
        Driver(name="Discount Depth", impact=discount_effect),
        Driver(name="Returns", impact=returns_effect),
    ]
    ranked, residual = _rank_drivers(drivers, total_change)

    best_seg = max(segment_deltas, key=segment_deltas.get) if segment_deltas else None
    worst_seg = min(segment_deltas, key=segment_deltas.get) if segment_deltas else None

    return BridgeResult(
        kpi="Net Revenue",
        period_a=period_a,
        period_b=period_b,
        value_a=rev_a,
        value_b=rev_b,
        total_change=total_change,
        drivers=ranked,
        residual=residual,
        best_segment=best_seg,
        worst_segment=worst_seg,
    )

