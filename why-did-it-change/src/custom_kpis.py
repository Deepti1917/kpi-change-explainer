"""Safe YAML loader for custom KPIs (no eval() used).

Supported formula types: sum (A + B), difference (A - B), product (A * B), ratio (A / B).
"""

from dataclasses import dataclass
from pathlib import Path
import pandas as pd
import yaml

from src.decomposer import BridgeResult, Driver, lmdi_decompose, _rank_drivers


VALID_FORMULA_TYPES = {"sum", "difference", "product", "ratio"}


@dataclass(frozen=True)
class CustomKPIDef:
    """One custom KPI loaded from YAML."""

    name: str
    unit: str
    formula_type: str
    col_a: str
    col_b: str


def load_custom_kpis(yaml_path: str | Path) -> list[CustomKPIDef]:
    """Load and validate custom KPI definitions from a YAML file."""
    raw = yaml.safe_load(Path(yaml_path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "kpis" not in raw:
        raise ValueError("YAML must contain a top-level 'kpis' list.")

    parsed: list[CustomKPIDef] = []
    for item in raw["kpis"]:
        ftype = str(item.get("formula_type", "")).lower()
        if ftype not in VALID_FORMULA_TYPES:
            raise ValueError(
                f"Unsupported formula_type '{ftype}'. Allowed: {sorted(VALID_FORMULA_TYPES)}"
            )
        parsed.append(
            CustomKPIDef(
                name=str(item["name"]),
                unit=str(item.get("unit", "")),
                formula_type=ftype,
                col_a=str(item["col_a"]),
                col_b=str(item["col_b"]),
            )
        )
    return parsed


def _eval_kpi(spec: CustomKPIDef, df: pd.DataFrame) -> tuple[float, float, float]:
    """Evaluate sum(col_a), sum(col_b), and KPI value without using eval()."""
    for col in (spec.col_a, spec.col_b):
        if col not in df.columns:
            raise KeyError(f"Column '{col}' required for '{spec.name}' is missing.")
    a = float(df[spec.col_a].sum())
    b = float(df[spec.col_b].sum())
    if spec.formula_type == "sum":
        val = a + b
    elif spec.formula_type == "difference":
        val = a - b
    elif spec.formula_type == "product":
        val = a * b
    else:  # ratio
        val = (a / b) if b != 0 else float("nan")
    return a, b, val


def decompose_custom_kpi(
    spec: CustomKPIDef,
    df_a: pd.DataFrame,
    df_b: pd.DataFrame,
    period_a: str = "Period A",
    period_b: str = "Period B",
) -> BridgeResult:
    """Break down a custom KPI change into ranked drivers."""
    a1, b1, v1 = _eval_kpi(spec, df_a)
    a2, b2, v2 = _eval_kpi(spec, df_b)
    total_change = v2 - v1

    if spec.formula_type == "sum":
        drivers = [
            Driver(name=spec.col_a, impact=a2 - a1),
            Driver(name=spec.col_b, impact=b2 - b1),
        ]
        ranked, residual = _rank_drivers(drivers, total_change)
        return BridgeResult(
            kpi=spec.name,
            period_a=period_a,
            period_b=period_b,
            value_a=v1,
            value_b=v2,
            total_change=total_change,
            drivers=ranked,
            residual=residual,
        )

    if spec.formula_type == "difference":
        drivers = [
            Driver(name=spec.col_a, impact=a2 - a1),
            Driver(name=f"-{spec.col_b}", impact=-(b2 - b1)),
        ]
        ranked, residual = _rank_drivers(drivers, total_change)
        return BridgeResult(
            kpi=spec.name,
            period_a=period_a,
            period_b=period_b,
            value_a=v1,
            value_b=v2,
            total_change=total_change,
            drivers=ranked,
            residual=residual,
        )

    exp_b = 1 if spec.formula_type == "product" else -1
    drivers, err = lmdi_decompose(
        v1,
        v2,
        [(spec.col_a, a1, a2, 1), (spec.col_b, b1, b2, exp_b)],
    )
    if drivers is None:
        return BridgeResult(
            kpi=spec.name,
            period_a=period_a,
            period_b=period_b,
            value_a=v1,
            value_b=v2,
            total_change=total_change,
            drivers=[],
            residual=total_change,
            note=err,
        )
    ranked, residual = _rank_drivers(drivers, total_change)
    return BridgeResult(
        kpi=spec.name,
        period_a=period_a,
        period_b=period_b,
        value_a=v1,
        value_b=v2,
        total_change=total_change,
        drivers=ranked,
        residual=residual,
    )
