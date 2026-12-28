"""Data validation checks for quarterly summary CSVs."""

from dataclasses import dataclass, field
import pandas as pd


REQUIRED_QUARTERLY_COLS = [
    "brand",
    "vertical",
    "period",
    "gmv_cr",
    "nsv_cr",
    "visits_mn",
    "orders_mn",
    "aov_inr",
    "ebitda_pct",
]

# Amounts that should never be negative in quarterly summary data.
# ebitda_pct is excluded because segments can operate at a loss.
NON_NEGATIVE_COLS = ["gmv_cr", "nsv_cr", "visits_mn", "orders_mn", "aov_inr"]


@dataclass
class ValidationIssue:
    """One validation finding."""

    level: str  # "ERROR", "WARNING", or "NOTE"
    check: str
    message: str


@dataclass
class ValidationReport:
    """Summary returned by validate_quarterly_df."""

    issues: list[ValidationIssue] = field(default_factory=list)
    use_orders_aov_fallback: bool = False

    @property
    def has_errors(self) -> bool:
        return any(i.level == "ERROR" for i in self.issues)

    def messages(self, level: str | None = None) -> list[str]:
        if level is None:
            return [f"[{i.level}] {i.check}: {i.message}" for i in self.issues]
        return [
            f"[{i.level}] {i.check}: {i.message}"
            for i in self.issues
            if i.level == level
        ]


def validate_quarterly_df(df: pd.DataFrame) -> ValidationReport:
    """Run all Section 7 checks on a quarterly summary DataFrame."""
    report = ValidationReport()

    # 1. Required columns check
    missing_cols = [c for c in REQUIRED_QUARTERLY_COLS if c not in df.columns]
    if missing_cols:
        report.issues.append(
            ValidationIssue(
                "ERROR",
                "missing_columns",
                f"Missing required columns: {', '.join(missing_cols)}",
            )
        )
        return report

    # 2. Duplicate (brand, vertical, period) rows
    dup_mask = df.duplicated(subset=["brand", "vertical", "period"], keep=False)
    if dup_mask.any():
        dups = df.loc[dup_mask, ["brand", "vertical", "period"]].drop_duplicates()
        pairs = ", ".join(
            f"{r.brand}/{r.vertical}/{r.period}" for r in dups.itertuples()
        )
        report.issues.append(
            ValidationIssue(
                "ERROR", "duplicate_rows", f"Duplicate segment-period rows: {pairs}"
            )
        )

    # 3. Missing values
    for col in REQUIRED_QUARTERLY_COLS:
        n_missing = int(df[col].isna().sum())
        if n_missing > 0:
            report.issues.append(
                ValidationIssue(
                    "WARNING",
                    "missing_values",
                    f"Column '{col}' has {n_missing} missing value(s).",
                )
            )

    # 4. Fallback check when visits_mn is missing
    if df["visits_mn"].isna().any():
        report.use_orders_aov_fallback = True
        report.issues.append(
            ValidationIssue(
                "NOTE",
                "visits_fallback",
                "visits_mn is missing for one or more rows. Explain GMV change "
                "using Orders x AOV instead of Visits x Conversion x AOV.",
            )
        )

    # 5. Negative amounts (excluding ebitda_pct)
    for col in NON_NEGATIVE_COLS:
        neg_rows = df[df[col].notna() & (df[col] < 0)]
        for r in neg_rows.itertuples():
            report.issues.append(
                ValidationIssue(
                    "ERROR",
                    "negative_amount",
                    f"{r.vertical} {r.period}: '{col}' is negative ({getattr(r, col)}).",
                )
            )

    # 6. NSV must not exceed GMV
    both_gn = df[df["gmv_cr"].notna() & df["nsv_cr"].notna()]
    for r in both_gn.itertuples():
        if r.nsv_cr > r.gmv_cr:
            report.issues.append(
                ValidationIssue(
                    "ERROR",
                    "nsv_exceeds_gmv",
                    f"{r.vertical} {r.period}: NSV ({r.nsv_cr}) exceeds GMV ({r.gmv_cr}).",
                )
            )

    # 7. Orders x AOV vs GMV reconciliation (units: mn * INR / 10 = INR crore)
    both_oa = df[
        df["gmv_cr"].notna()
        & (df["gmv_cr"] > 0)
        & df["orders_mn"].notna()
        & df["aov_inr"].notna()
    ]
    for r in both_oa.itertuples():
        implied_gmv_cr = (r.orders_mn * r.aov_inr) / 10.0
        pct_diff = abs(implied_gmv_cr - r.gmv_cr) / r.gmv_cr * 100.0
        if pct_diff > 5.0:
            report.issues.append(
                ValidationIssue(
                    "WARNING",
                    "orders_aov_mismatch",
                    f"{r.vertical} {r.period}: Orders x AOV = {implied_gmv_cr:.2f} cr "
                    f"vs GMV {r.gmv_cr:.2f} cr ({pct_diff:.1f}% difference, >5%).",
                )
            )
        elif pct_diff >= 2.0:
            report.issues.append(
                ValidationIssue(
                    "NOTE",
                    "orders_aov_gap",
                    f"{r.vertical} {r.period}: Orders x AOV = {implied_gmv_cr:.2f} cr "
                    f"vs GMV {r.gmv_cr:.2f} cr ({pct_diff:.1f}% difference, 2%-5%).",
                )
            )

    # 8. Check periods are comparable (same set of verticals in each period)
    period_verticals = df.groupby("period")["vertical"].apply(set)
    if len(period_verticals) < 2:
        report.issues.append(
            ValidationIssue(
                "WARNING",
                "single_period",
                "Only one period found. At least two periods are needed for comparison.",
            )
        )
    else:
        all_sets = period_verticals.to_dict()
        reference_period = next(iter(all_sets))
        ref_set = all_sets[reference_period]
        for period, vset in all_sets.items():
            if vset != ref_set:
                report.issues.append(
                    ValidationIssue(
                        "WARNING",
                        "uncomparable_periods",
                        f"Period '{period}' has verticals {sorted(vset)}, which differs "
                        f"from '{reference_period}' ({sorted(ref_set)}).",
                    )
                )

    return report
