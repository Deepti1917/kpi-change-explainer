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


def build_template_summary(payload: dict) -> str:
    """Plain-English stakeholder summary used when no API key exists or checks fail."""
    kpi = payload["kpi"]
    pa, pb = payload["period_a"], payload["period_b"]
    va, vb = payload["value_a"], payload["value_b"]
    chg = payload["total_change"]
    pct = payload.get("total_pct_change")

    if abs(chg) < 1e-6:
        direction = "stayed virtually flat"
    elif chg > 0:
        direction = "increased"
    else:
        direction = "decreased"

    pct_phrase = f" ({abs(pct):.2f}%)" if pct is not None else ""
    lines = [
        f"- Overall story: {kpi} {direction} by {_human_number(abs(chg))}{pct_phrase} "
        f"from {pa} ({_human_number(va)}) to {pb} ({_human_number(vb)})."
    ]

    drivers = payload.get("ranked_drivers", [])
    positive = [d for d in drivers if d["impact"] > 0]
    negative = [d for d in drivers if d["impact"] < 0]

    if positive:
        top_pos = positive[0]
        lines.append(
            f"- What helped: {top_pos['driver']} lifted {kpi} by about {_human_number(top_pos['impact'])}."
        )
    if negative:
        top_neg = negative[:2]
        if len(top_neg) == 1:
            d = top_neg[0]
            lines.append(
                f"- What held it back: {d['driver']} pulled {kpi} down by about {_human_number(abs(d['impact']))}."
            )
        else:
            d1, d2 = top_neg[0], top_neg[1]
            lines.append(
                f"- What held it back: {d1['driver']} reduced {kpi} by {_human_number(abs(d1['impact']))}, "
                f"and {d2['driver']} reduced it by {_human_number(abs(d2['impact']))}."
            )

    if payload.get("best_segment") and payload.get("worst_segment"):
        lines.append(
            f"- Where to look: {payload['best_segment']} led performance, while "
            f"{payload['worst_segment']} saw the biggest drop."
        )

    if payload.get("selected_kpis"):
        extras = [
            k for k in payload["selected_kpis"]
            if k["kpi"] != kpi and k.get("change_pct_or_pp") is not None
        ][:2]
        if extras:
            parts = []
            for k in extras:
                c = k["change_pct_or_pp"]
                verb = "rose" if c >= 0 else "fell"
                parts.append(f"{k['kpi']} {verb} by {abs(c):.2f}{k['unit']}")
            lines.append("- Alongside this: " + " and ".join(parts) + ".")
    return "\n".join(lines)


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


def _call_groq(client: OpenAI, model: str, prompt: str) -> str:
    resp = client.chat.completions.create(
        model=model,
        temperature=0.15,
        messages=[
            {
                "role": "system",
                "content": (
                    "You write clear, warm, plain-English business updates for non-technical stakeholders. "
                    "Write 4-5 short bullet lines that explain WHAT happened and HOW it happened as a simple story:\n"
                    "1. Headline takeaway (did the metric go up, down, or stay nearly flat).\n"
                    "2. What helped push it up (in everyday words).\n"
                    "3. What pulled it down or offset those gains (in everyday words).\n"
                    "4. Which segment stood out positively and which needs attention.\n"
                    "Keep numbers light and easy to read — do NOT dump long decimals or confusing percentages like -4746%. "
                    "Use ONLY numbers present in the JSON (or their exact rounded lakh/cr equivalents). "
                    "Never invent causes, forecasts, or recommendations."
                ),
            },
            {"role": "user", "content": prompt},
        ],
    )
    return (resp.choices[0].message.content or "").strip()


def generate_narration(
    bridge: BridgeResult,
    summary_df: pd.DataFrame | None = None,
    model: str | None = None,
    client: OpenAI | None = None,
) -> NarrationResult:
    """Generate a verified plain-English summary (Groq -> 1 retry -> Python template)."""
    load_dotenv()
    payload = build_narration_payload(bridge, summary_df=summary_df)
    template_text = build_template_summary(payload)
    template_ver = verify_narration(template_text, payload)

    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if client is None and (not api_key or api_key == "your_groq_api_key_here"):
        return NarrationResult(
            text=template_text,
            source="template",
            verification=template_ver,
            badge=f"Template summary (no API key) — {template_ver.badge}",
        )

    llm_client = client or OpenAI(api_key=api_key, base_url=GROQ_BASE_URL)
    use_models = _resolve_models(llm_client, model)
    if not use_models:
        return NarrationResult(
            text=template_text,
            source="template",
            verification=template_ver,
            badge=f"Template fallback (no available models) — {template_ver.badge}",
        )

    base_prompt = (
        "Explain what changed and how in 4-5 short, easy-to-read plain-English bullet lines "
        "for business stakeholders (no jargon, keep numbers simple, avoid dumping pct_of_change ratios). "
        "Use ONLY facts and numbers from this JSON:\n"
        f"{json.dumps(payload, indent=2)}"
    )

    for use_model in use_models:
        try:
            first_text = _call_groq(llm_client, use_model, base_prompt)
            first_ver = verify_narration(first_text, payload)
            if first_ver.passed:
                return NarrationResult(
                    text=first_text,
                    source="groq",
                    verification=first_ver,
                    badge=first_ver.badge,
                    model=use_model,
                )

            # Retry once with a stricter prompt showing what failed verification.
            strict_prompt = (
                f"Your previous draft failed number/direction verification.\n"
                f"Bad numbers: {first_ver.bad_numbers}\n"
                f"Direction issues: {first_ver.direction_errors}\n"
                "Rewrite in 4-5 short lines copying numbers EXACTLY from this JSON "
                "and matching every driver's positive/negative sign:\n"
                f"{json.dumps(payload, indent=2)}"
            )
            second_text = _call_groq(llm_client, use_model, strict_prompt)
            second_ver = verify_narration(second_text, payload)
            if second_ver.passed:
                return NarrationResult(
                    text=second_text,
                    source="groq_retry",
                    verification=second_ver,
                    badge=second_ver.badge,
                    model=use_model,
                )
            # Verification failed twice on this model; stop rather than burning extra calls.
            break
        except Exception:
            # Try the next discovered model if this one is unavailable or rejects the request.
            continue

    return NarrationResult(
        text=template_text,
        source="template",
        verification=template_ver,
        badge=f"Template fallback — {template_ver.badge}",
    )
