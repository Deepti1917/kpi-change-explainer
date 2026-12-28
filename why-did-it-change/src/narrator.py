"""LLM narration using Groq API with dynamic model discovery, number verification, and fallback.

Models are discovered dynamically from Groq's OpenAI-compatible /models endpoint
(https://api.groq.com/openai/v1/models) so no model names are hardcoded.
Optionally set GROQ_MODEL in .env to pin a specific model ID, or leave it unset / "auto".
"""

from dataclasses import dataclass, field
import json
import os
import re
from dotenv import load_dotenv
from openai import OpenAI
import pandas as pd

from src.decomposer import BridgeResult


GROQ_BASE_URL = "https://api.groq.com/openai/v1"

# Substrings that identify non-chat / specialized models to exclude during auto-selection.
NON_CHAT_MODEL_KEYWORDS = (
    "whisper",
    "tts",
    "orpheus",
    "playai",
    "guard",
    "safeguard",
    "moderation",
    "embed",
    "rerank",
)

_PARAM_SIZE_RE = re.compile(r"(?<!\d)(\d{1,4})b(?![a-z0-9])", re.IGNORECASE)
_YYYY_MM_RE = re.compile(r"^\s*(\d{4})-(\d{2})\s*$")
_MONTH_NAMES = {
    "01": "January",
    "02": "February",
    "03": "March",
    "04": "April",
    "05": "May",
    "06": "June",
    "07": "July",
    "08": "August",
    "09": "September",
    "10": "October",
    "11": "November",
    "12": "December",
}

DRIVER_PLAIN_NAMES = {
    "volume": "sales volume",
    "mix": "category and channel mix",
    "price": "list price",
    "list price": "list price",
    "discount depth": "discount depth",
    "discount": "discount depth",
    "returns": "returns",
}

SYSTEM_PROMPT = """You explain retail KPI changes to someone who has never seen the data.
Return a JSON object with exactly two keys:
- "question": one short question in everyday words (for example: "Why did net revenue go up?").
- "how": at most two short sentences saying what was compared and which biggest drivers moved.
Rules:
- Do not write any digits, percentages, or currency amounts. Python adds them.
- Use only the facts given. Say what moved, not why customers behaved that way.
- Plain English for someone who has never seen the CSV files.
- No markdown, no ** symbols, and no jargon.
- Do not use pipe names like Serums|App; write them as given in the input (for example, "Serums on the app")."""

POSITIVE_WORDS = {"rose", "increased", "grew", "boosted", "lifted", "gained", "added", "up"}
NEGATIVE_WORDS = {"fell", "dropped", "decreased", "declined", "dragged", "cut", "reduced", "erased", "down", "lost", "lower"}

# Matches optional sign, optional currency symbol, number with optional commas/decimals,
# and optional scale/unit suffix (cr, crore, lakh, lac, k, %, pp).
NUMBER_PATTERN = re.compile(
    r"(?P<sign>[+\-−])?\s*"
    r"(?:₹|Rs\.?|\$)?\s*"
    r"(?P<num>\d{1,3}(?:,\d{2,3})*(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s*(?P<unit>crores?|cr|lakhs?|lacs?|k|%|pp)?\b",
    re.IGNORECASE,
)

SCALE_MAP = {
    "cr": 1e7,
    "crore": 1e7,
    "crores": 1e7,
    "lakh": 1e5,
    "lakhs": 1e5,
    "lac": 1e5,
    "lacs": 1e5,
    "k": 1e3,
}


@dataclass
class VerificationResult:
    """Result of checking every number and driver direction in a summary."""

    passed: bool
    matched_count: int
    total_count: int
    bad_numbers: list[str] = field(default_factory=list)
    direction_errors: list[str] = field(default_factory=list)

    @property
    def badge(self) -> str:
        if self.passed:
            return f"Verified: {self.matched_count}/{self.total_count} numbers match source data"
        return f"Unverified: {self.matched_count}/{self.total_count} numbers matched"


@dataclass
class NarrationResult:
    """Final narration returned to the UI."""

    text: str
    source: str  # "groq", "groq_retry", or "template"
    verification: VerificationResult
    badge: str
    model: str | None = None


def build_narration_payload(
    bridge: BridgeResult,
    summary_df: pd.DataFrame | None = None,
) -> dict:
    """Create a small JSON summary for the LLM. Never includes raw CSV rows."""
    total_pct = (
        round((bridge.total_change / bridge.value_a) * 100.0, 2)
        if bridge.value_a
        else None
    )
    payload: dict = {
        "kpi": bridge.kpi,
        "period_a": bridge.period_a,
        "period_b": bridge.period_b,
        "value_a": round(bridge.value_a, 2),
        "value_b": round(bridge.value_b, 2),
        "total_change": round(bridge.total_change, 2),
        "total_pct_change": total_pct,
        "best_segment": bridge.best_segment,
        "worst_segment": bridge.worst_segment,
        "ranked_drivers": [
            {
                "driver": d.name,
                "impact": round(d.impact, 2),
                "pct_of_change": round(d.pct_of_change, 2) if d.pct_of_change is not None else None,
            }
            for d in bridge.top_drivers(5)
        ],
    }
    if summary_df is not None and not summary_df.empty:
        payload["selected_kpis"] = [
            {
                "kpi": str(r["KPI"]),
                "period_a": r["Period A"],
                "period_b": r["Period B"],
                "change_pct_or_pp": r["Change (% / pp)"],
                "unit": str(r["Unit"]),
            }
            for _, r in summary_df.iterrows()
        ]
    return payload


def _collect_source_numbers(payload: dict) -> list[float]:
    """Collect all valid reference numbers (raw + abs) from the payload."""
    nums: list[float] = []

    def _add(val: object) -> None:
        if isinstance(val, (int, float)) and not pd.isna(val):
            nums.append(float(val))
            nums.append(abs(float(val)))

    for key in ("value_a", "value_b", "total_change", "total_pct_change"):
        _add(payload.get(key))
    for d in payload.get("ranked_drivers", []):
        _add(d.get("impact"))
        _add(d.get("pct_of_change"))
    for k in payload.get("selected_kpis", []):
        _add(k.get("period_a"))
        _add(k.get("period_b"))
        _add(k.get("change_pct_or_pp"))
    return nums


def _matches_any(value: float, source_nums: list[float], is_pct: bool) -> bool:
    """Return True if value matches any source number within rounding tolerance."""
    for src in source_nums:
        if is_pct:
            if abs(value - src) <= max(0.2, 0.015 * abs(src)):
                return True
        else:
            if abs(value - src) <= max(1.0, 0.015 * abs(src)):
                return True
            # Allow raw 'cr' figures to match crore-scaled values when unit word is omitted.
            if abs(value * 1e7 - src) <= max(1.0, 0.015 * abs(src)):
                return True
    return False


def _check_directions(text: str, payload: dict) -> list[str]:
    """Check that lines mentioning a driver use the matching direction."""
    errors: list[str] = []
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for d in payload.get("ranked_drivers", []):
        driver_name = str(d["driver"])
        impact = float(d["impact"])
        if abs(impact) < 1e-6:
            continue
        keyword = driver_name.split("(")[0].strip().lower()
        for ln in lines:
            lower = ln.lower()
            if keyword not in lower:
                continue
            words = set(re.findall(r"[a-z]+", lower))
            has_pos = bool(words & POSITIVE_WORDS)
            has_neg = bool(words & NEGATIVE_WORDS)
            if impact < 0 and has_pos and not has_neg:
                errors.append(f"Driver '{driver_name}' is negative ({impact:+.2f}) but line sounds positive: {ln}")
            elif impact > 0 and has_neg and not has_pos:
                errors.append(f"Driver '{driver_name}' is positive ({impact:+.2f}) but line sounds negative: {ln}")
    return errors


def verify_narration(text: str, payload: dict) -> VerificationResult:
    """Verify every number (including ₹, cr, lakh, commas, %, pp) and driver direction."""
    source_nums = _collect_source_numbers(payload)
    matched = 0
    total = 0
    bad_numbers: list[str] = []

    for m in NUMBER_PATTERN.finditer(text):
        raw_str = m.group(0).strip()
        num_str = m.group("num").replace(",", "")
        unit = (m.group("unit") or "").lower()
        sign = -1.0 if m.group("sign") in ("-", "−") else 1.0

        try:
            val = float(num_str)
        except ValueError:
            continue

        # Ignore plain year numbers like 2026 or period markers like 09/10 inside ISO dates.
        start, end = m.start(), m.end()
        if start > 0 and text[start - 1] in ("-", "/") and end < len(text) and text[end] in ("-", "/"):
            continue
        if re.fullmatch(r"20\d{2}", num_str) and not unit:
            continue
        if start > 0 and text[start - 1].isdigit():
            continue

        is_pct = unit in ("%", "pp")
        scale = SCALE_MAP.get(unit, 1.0)
        scaled_val = sign * val * scale

        total += 1
        if _matches_any(scaled_val, source_nums, is_pct) or _matches_any(abs(scaled_val), source_nums, is_pct):
            matched += 1
        else:
            bad_numbers.append(raw_str)

    direction_errors = _check_directions(text, payload)
    passed = (len(bad_numbers) == 0) and (len(direction_errors) == 0) and (total > 0)
    return VerificationResult(
        passed=passed,
        matched_count=matched,
        total_count=total,
        bad_numbers=bad_numbers,
        direction_errors=direction_errors,
    )


def _format_indian_int(val: float) -> str:
    """Format a rounded whole number using Indian grouping (e.g. 1373932 -> 13,73,932)."""
    n = int(round(abs(val)))
    s = str(n)
    if len(s) <= 3:
        return s
    last3 = s[-3:]
    rest = s[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    return ",".join(groups) + "," + last3


def _kpi_meta_lookup(kpi: str) -> tuple[str, bool, str]:
    """Return (unit, is_pct, formula) for a KPI name without circular import issues."""
    try:
        from src.kpi_engine import KPI_REGISTRY
        meta = KPI_REGISTRY.get(kpi)
        if meta is not None:
            return meta.unit, meta.is_pct, meta.formula
    except Exception:
        pass
    is_pct = "%" in kpi or "rate" in kpi.lower() or "share" in kpi.lower()
    if kpi.lower() == "upt":
        return "units/order", False, "Units Sold / Orders"
    if is_pct:
        return "%", True, f"{kpi} formula"
    return "₹", False, f"{kpi} formula"


def _humanize_period(label: str) -> str:
    """Turn YYYY-MM into a plain month name (no digits so the AI never echoes them)."""
    m = _YYYY_MM_RE.match(str(label))
    if m:
        return _MONTH_NAMES.get(m.group(2), str(label))
    return str(label).strip()


def _humanize_segment(seg: str | None) -> str | None:
    """Convert pipe labels like 'Serums | App' into 'Serums on the app'."""
    if not seg:
        return None
    s = str(seg).strip()
    if "|" not in s:
        return s
    parts = [p.strip() for p in s.split("|") if p.strip()]
    if len(parts) < 2:
        return s.replace("|", " ").strip()
    left, right = parts[0], parts[1]
    rl = right.lower()
    if rl == "app":
        return f"{left} on the app"
    if rl in ("web", "website", "online"):
        return f"{left} on the {rl}"
    if rl in ("store", "retail", "offline"):
        return f"{left} in the {rl}"
    return f"{left} on {right}"


def _clean_ai_text(text: str) -> str:
    """Remove markdown symbols (like **) and pipe segment names from AI text."""
    cleaned = str(text or "").replace("**", "").replace("__", "").strip()
    cleaned = re.sub(r"\s*\|\s*", " on the ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def _driver_plain_name(name: str) -> str:
    base = re.split(r"\(", str(name), maxsplit=1)[0].strip()
    return DRIVER_PLAIN_NAMES.get(base.lower(), base.lower())


def _driver_phrase(name: str, impact: float, rank_idx: int, max_abs: float) -> str:
    plain = _driver_plain_name(name)
    ratio = (abs(impact) / max_abs) if max_abs > 0 else 0.0
    if impact >= 0:
        if rank_idx == 0:
            effect = "helped most"
        elif ratio < 0.15:
            effect = "helped slightly"
        else:
            effect = "helped"
    else:
        if rank_idx == 0:
            effect = "pulled it down most"
        elif ratio < 0.15:
            effect = "hurt slightly"
        else:
            effect = "hurt"
    return f"{plain} ({effect})"


def _format_kpi_value(kpi: str, val: float, unit: str, is_pct: bool) -> str:
    if kpi.lower() == "upt" or unit == "units/order":
        return f"{val:.3f}"
    if unit == "₹":
        sign = "-" if val < 0 else ""
        return f"{sign}₹{_format_indian_int(val)}"
    if unit == "₹ cr":
        sign = "-" if val < 0 else ""
        return f"{sign}₹{abs(val):,.2f} cr"
    if is_pct or unit == "%":
        return f"{val:.2f}%"
    if unit in ("orders", "units"):
        sign = "-" if val < 0 else ""
        return f"{sign}{_format_indian_int(val)}"
    return f"{val:,.2f}"


def _format_result_line(
    kpi: str,
    old_val: float,
    new_val: float,
    change: float,
    unit: str,
    is_pct: bool,
) -> str:
    """Format 'old value → new value (change, pct)' strictly from Python numbers."""
    old_s = _format_kpi_value(kpi, old_val, unit, is_pct)
    new_s = _format_kpi_value(kpi, new_val, unit, is_pct)
    pct = ((change / old_val) * 100.0) if old_val else None

    if kpi.lower() == "upt" or unit == "units/order":
        chg_s = f"{change:+.3f}"
        return f"{old_s} → {new_s} ({chg_s}, {pct:+.2f}%)" if pct is not None else f"{old_s} → {new_s} ({chg_s})"

    if is_pct or unit == "%":
        return f"{old_s} → {new_s} ({change:+.2f} pp)"

    if unit == "₹":
        if abs(round(change)) == 0:
            chg_s = "₹0"
        else:
            sign = "+" if change > 0 else "-"
            chg_s = f"{sign}₹{_format_indian_int(change)}"
        return f"{old_s} → {new_s} ({chg_s}, {pct:+.2f}%)" if pct is not None else f"{old_s} → {new_s} ({chg_s})"

    if unit == "₹ cr":
        sign = "+" if change >= 0 else "-"
        chg_s = f"{sign}₹{abs(change):,.2f} cr"
        return f"{old_s} → {new_s} ({chg_s}, {pct:+.2f}%)" if pct is not None else f"{old_s} → {new_s} ({chg_s})"

    if unit in ("orders", "units"):
        sign = "+" if change >= 0 else "-"
        chg_s = f"{sign}{_format_indian_int(change)}"
        return f"{old_s} → {new_s} ({chg_s}, {pct:+.2f}%)" if pct is not None else f"{old_s} → {new_s} ({chg_s})"

    return f"{old_s} → {new_s} ({change:+.2f}, {pct:+.2f}%)" if pct is not None else f"{old_s} → {new_s} ({change:+.2f})"


def _format_formula_line(period_a: str, period_b: str, is_pct: bool) -> str:
    """Plain-English formula line filled by Python using readable period names."""
    pa = _humanize_period(period_a)
    pb = _humanize_period(period_b)
    if is_pct:
        return f"Change (pp) = {pb} − {pa}"
    return f"Change % = ({pb} − {pa}) ÷ {pa} × 100"


def _format_card(question: str, how: str, result_line: str, formula: str) -> str:
    return (
        f"{question}\n"
        f"How: {how}\n"
        f"Result: {result_line}\n"
        f"Formula: {formula}"
    )


_ACRONYMS = {"upt", "aov", "asp", "gmv", "nsv", "ebitda", "sku"}


def _humanize_kpi_name(kpi: str) -> str:
    """Lowercase ordinary KPI names while keeping acronyms like UPT/AOV uppercase."""
    words = str(kpi).strip().split()
    out = []
    for w in words:
        out.append(w.upper() if w.lower() in _ACRONYMS else w.lower())
    return " ".join(out)


def _build_public_facts(payload: dict) -> dict:
    """Build number-free facts dict sent to Groq (only names, periods, and directions)."""
    kpi = str(payload["kpi"])
    chg = float(payload["total_change"])
    if abs(chg) < 1e-6:
        direction = "stayed flat"
    else:
        direction = "up" if chg > 0 else "down"

    drivers = payload.get("ranked_drivers", [])
    max_abs = max((abs(float(d["impact"])) for d in drivers), default=0.0)
    driver_phrases = [
        _driver_phrase(d["driver"], float(d["impact"]), idx, max_abs)
        for idx, d in enumerate(drivers)
    ]

    facts: dict = {
        "kpi": _humanize_kpi_name(kpi),
        "period_a": _humanize_period(payload["period_a"]),
        "period_b": _humanize_period(payload["period_b"]),
        "direction": direction,
        "drivers": driver_phrases,
    }
    best = _humanize_segment(payload.get("best_segment"))
    worst = _humanize_segment(payload.get("worst_segment"))
    if best:
        facts["best_segment"] = best
    if worst:
        facts["worst_segment"] = worst
    return facts


def _template_words(facts: dict) -> tuple[str, str]:
    """Simple plain-English Question and How fallback with no numbers."""
    kpi = facts["kpi"]
    direction = facts["direction"]
    pa = facts["period_a"]
    pb = facts["period_b"]
    if direction == "stayed flat":
        question = f"Why did {kpi} stay flat?"
    else:
        question = f"Why did {kpi} go {direction}?"

    drivers = facts.get("drivers") or []
    if drivers:
        how = f"We compared {pa} and {pb}. Main drivers: " + ", ".join(drivers) + "."
    else:
        how = f"We compared {pa} and {pb} to see how {kpi} changed."
    return question, how


def _human_number(val: float) -> str:
    """Format large numbers concisely for stakeholders while staying verifier-compatible."""
    abs_val = abs(val)
    if abs_val >= 1e7:
        return f"{val / 1e7:,.2f} cr"
    if abs_val >= 1e5:
        return f"{val / 1e5:,.2f} lakh"
    if abs_val >= 1000:
        return f"{val:,.0f}"
    return f"{val:,.2f}"


def build_template_summary(
    payload: dict,
    unit: str | None = None,
    is_pct: bool | None = None,
    formula: str | None = None,
) -> str:
    """Plain-English 4-line card used when no API key exists or Groq fails."""
    kpi = str(payload["kpi"])
    reg_unit, reg_is_pct, reg_formula = _kpi_meta_lookup(kpi)
    use_unit = unit if unit is not None else reg_unit
    use_is_pct = is_pct if is_pct is not None else reg_is_pct
    use_formula = _format_formula_line(payload["period_a"], payload["period_b"], use_is_pct)

    facts = _build_public_facts(payload)
    question, how = _template_words(facts)
    result_line = _format_result_line(
        kpi,
        float(payload["value_a"]),
        float(payload["value_b"]),
        float(payload["total_change"]),
        use_unit,
        use_is_pct,
    )
    return _format_card(question, how, result_line, use_formula)


def _is_chat_model(model_obj: object) -> bool:
    """Return True if a model entry looks like a general active chat/text model."""
    model_id = str(getattr(model_obj, "id", "") or "").strip()
    if not model_id:
        return False
    lower = model_id.lower()
    if any(kw in lower for kw in NON_CHAT_MODEL_KEYWORDS):
        return False
    # Groq returns active=True/False on model objects when available.
    active = getattr(model_obj, "active", True)
    if active is False:
        return False
    return True


def _model_score(model_obj: object) -> tuple[int, int, int, str]:
    """Score discovered chat models generically (no hardcoded model IDs)."""
    model_id = str(getattr(model_obj, "id", "") or "").strip()
    lower = model_id.lower()
    is_stable = 0 if any(tag in lower for tag in ("preview", "experimental", "beta")) else 1
    ctx = int(getattr(model_obj, "context_window", 0) or 0)
    size_match = _PARAM_SIZE_RE.search(lower)
    param_b = int(size_match.group(1)) if size_match else 0
    # Prefer stable > larger parameter count > larger context window > deterministic name.
    return (is_stable, param_b, ctx, model_id)


def list_available_models(client: OpenAI) -> list[str]:
    """Query Groq's /models endpoint and return active chat models ranked by suitability."""
    models_api = getattr(client, "models", None)
    if models_api is None or not hasattr(models_api, "list"):
        return []
    try:
        resp = models_api.list()
    except Exception:
        return []
    raw_models = list(getattr(resp, "data", resp) or [])
    candidates = [m for m in raw_models if _is_chat_model(m)]
    candidates.sort(key=_model_score, reverse=True)
    return [str(getattr(m, "id")) for m in candidates]


def _resolve_models(client: OpenAI, model: str | None) -> list[str]:
    """Return an ordered list of model IDs to try (explicit override or dynamic discovery)."""
    env_model = os.getenv("GROQ_MODEL", "").strip()
    requested = (model or env_model).strip()
    if requested and requested.lower() != "auto":
        return [requested]
    return list_available_models(client)


def _parse_ai_json(raw: str) -> tuple[str, str] | None:
    """Parse {"question": ..., "how": ...} and reject invalid, empty, or numeric replies."""
    text = (raw or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    question = _clean_ai_text(data.get("question", ""))
    how = _clean_ai_text(data.get("how", ""))
    if not question or not how:
        return None
    if re.search(r"\d", question + " " + how):
        return None
    return question, how


def _call_groq(client: OpenAI, model: str, facts: dict, extra_instruction: str = "") -> str:
    user_content = json.dumps(facts, ensure_ascii=False)
    if extra_instruction:
        user_content = f"{extra_instruction}\n{user_content}"
    resp = client.chat.completions.create(
        model=model,
        temperature=0.2,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
    )
    return (resp.choices[0].message.content or "").strip()


def _narrate_from_payload(
    payload: dict,
    model: str | None = None,
    client: OpenAI | None = None,
    unit: str | None = None,
    is_pct: bool | None = None,
    formula: str | None = None,
) -> NarrationResult:
    """Generate a verified 4-line card: AI writes Question & How (no digits); Python fills Result & Formula."""
    load_dotenv()
    kpi = str(payload["kpi"])
    reg_unit, reg_is_pct, reg_formula = _kpi_meta_lookup(kpi)
    use_unit = unit if unit is not None else reg_unit
    use_is_pct = is_pct if is_pct is not None else reg_is_pct
    use_formula = _format_formula_line(payload["period_a"], payload["period_b"], use_is_pct)

    facts = _build_public_facts(payload)
    tpl_q, tpl_how = _template_words(facts)
    result_line = _format_result_line(
        kpi,
        float(payload["value_a"]),
        float(payload["value_b"]),
        float(payload["total_change"]),
        use_unit,
        use_is_pct,
    )
    result_ver = verify_narration(f"Result: {result_line}", payload)
    template_text = _format_card(tpl_q, tpl_how, result_line, use_formula)

    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if client is None and (not api_key or api_key == "your_groq_api_key_here"):
        return NarrationResult(
            text=template_text,
            source="template",
            verification=result_ver,
            badge=f"Template summary (no API key) — {result_ver.badge}",
        )

    llm_client = client or OpenAI(api_key=api_key, base_url=GROQ_BASE_URL)
    use_models = _resolve_models(llm_client, model)
    if not use_models:
        return NarrationResult(
            text=template_text,
            source="template",
            verification=result_ver,
            badge=f"Template fallback (no available models) — {result_ver.badge}",
        )

    for use_model in use_models:
        try:
            first_raw = _call_groq(llm_client, use_model, facts)
            parsed = _parse_ai_json(first_raw)
            if parsed is not None:
                question, how = parsed
                return NarrationResult(
                    text=_format_card(question, how, result_line, use_formula),
                    source="groq",
                    verification=result_ver,
                    badge=result_ver.badge,
                    model=use_model,
                )

            # Retry once reminding the model to return plain JSON with zero digits.
            second_raw = _call_groq(
                llm_client,
                use_model,
                facts,
                extra_instruction=(
                    'Your previous reply was invalid or contained digits. '
                    'Return ONLY JSON with keys "question" and "how", using NO digits, '
                    'NO %, NO ₹, and NO ** symbols.'
                ),
            )
            parsed_retry = _parse_ai_json(second_raw)
            if parsed_retry is not None:
                question, how = parsed_retry
                return NarrationResult(
                    text=_format_card(question, how, result_line, use_formula),
                    source="groq_retry",
                    verification=result_ver,
                    badge=result_ver.badge,
                    model=use_model,
                )
            # Invalid twice on this model; fall back rather than burning extra calls.
            break
        except Exception:
            # Try the next discovered model if this one is unavailable or rejects the request.
            continue

    return NarrationResult(
        text=template_text,
        source="template",
        verification=result_ver,
        badge=f"Template fallback — {result_ver.badge}",
    )


def generate_narration(
    bridge: BridgeResult,
    summary_df: pd.DataFrame | None = None,
    model: str | None = None,
    client: OpenAI | None = None,
) -> NarrationResult:
    """Generate a verified 4-line summary for a waterfall bridge (Groq -> 1 retry -> Python template)."""
    payload = build_narration_payload(bridge, summary_df=summary_df)
    return _narrate_from_payload(payload, model=model, client=client)


def generate_simple_narration(
    kpi: str,
    period_a: str,
    period_b: str,
    value_a: float,
    value_b: float,
    unit: str | None = None,
    is_pct: bool | None = None,
    formula: str | None = None,
    best_segment: str | None = None,
    worst_segment: str | None = None,
    model: str | None = None,
    client: OpenAI | None = None,
) -> NarrationResult:
    """Generate a verified 4-line summary for non-bridge KPIs (e.g. Return Rate, Discount %, UPT)."""
    total_change = value_b - value_a
    total_pct = round((total_change / value_a) * 100.0, 2) if value_a else None
    payload = {
        "kpi": kpi,
        "period_a": period_a,
        "period_b": period_b,
        "value_a": round(float(value_a), 4),
        "value_b": round(float(value_b), 4),
        "total_change": round(float(total_change), 4),
        "total_pct_change": total_pct,
        "best_segment": best_segment,
        "worst_segment": worst_segment,
        "ranked_drivers": [],
    }
    return _narrate_from_payload(
        payload,
        model=model,
        client=client,
        unit=unit,
        is_pct=is_pct,
        formula=formula,
    )
