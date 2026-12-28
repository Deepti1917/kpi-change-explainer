"""Offline tests for Part 5: narrator payload, number/direction checker, retry, and fallback."""

import json
from types import SimpleNamespace
import pandas as pd

from src.decomposer import BridgeResult, Driver
from src.narrator import (
    _build_public_facts,
    _format_result_line,
    _humanize_segment,
    build_narration_payload,
    generate_narration,
    generate_simple_narration,
    verify_narration,
)


def _sample_bridge() -> BridgeResult:
    return BridgeResult(
        kpi="Net Revenue",
        period_a="2026-09",
        period_b="2026-10",
        value_a=5165008.56,
        value_b=5133033.25,
        total_change=-31975.31,
        drivers=[
            Driver(name="Volume", impact=1517559.95, pct_of_change=-4746.04),
            Driver(name="Returns", impact=-835325.77, pct_of_change=2612.41),
            Driver(name="Discount Depth", impact=-755934.54, pct_of_change=2364.12),
        ],
        best_segment="Serums | App",
        worst_segment="Foundations | App",
    )


class _FakeCompletions:
    def __init__(self, replies: list[str]):
        self._replies = list(replies)
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        text = self._replies.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


class _FakeModels:
    def __init__(self, models: list[SimpleNamespace]):
        self._models = models

    def list(self):
        return SimpleNamespace(data=self._models)


class _FakeClient:
    def __init__(self, replies: list[str], models: list[SimpleNamespace] | None = None):
        self.chat = SimpleNamespace(completions=_FakeCompletions(replies))
        default_models = [SimpleNamespace(id="test-chat-70b", active=True, context_window=131072)]
        self.models = _FakeModels(models if models is not None else default_models)


def test_payload_excludes_raw_rows():
    payload = build_narration_payload(_sample_bridge())
    assert set(payload.keys()) >= {"kpi", "period_a", "period_b", "total_change", "ranked_drivers"}
    assert "order_id" not in str(payload)


def test_verify_narration_accepts_lakh_and_commas():
    payload = build_narration_payload(_sample_bridge())
    text = (
        "- Net Revenue fell from ₹51,65,008.56 to ₹51,33,033.25 (-₹31,975.31).\n"
        "- Volume added ₹15.18 lakh.\n"
        "- Returns dragged -₹8.35 lakh and Discount Depth dropped -₹7.56 lakh."
    )
    res = verify_narration(text, payload)
    assert res.passed, f"Unexpected failure: bad={res.bad_numbers}, dir={res.direction_errors}"
    assert res.badge.startswith("Verified:")


def test_verify_narration_catches_hallucinated_number_and_wrong_direction():
    payload = build_narration_payload(_sample_bridge())
    bad_text = (
        "- Net Revenue fell by ₹99,999.\n"
        "- Returns boosted revenue by ₹8.35 lakh."
    )
    res = verify_narration(bad_text, payload)
    assert not res.passed
    assert any("99,999" in n for n in res.bad_numbers)
    assert len(res.direction_errors) == 1


def test_generate_narration_without_api_key_uses_template(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    res = generate_narration(_sample_bridge())
    assert res.source == "template"
    assert res.verification.passed
    assert "no API key" in res.badge
    assert res.text.startswith("Why did net revenue go down?\n")
    assert "How:" in res.text
    assert "Result: ₹51,65,009 → ₹51,33,033 (-₹31,975, -0.62%)" in res.text
    assert "Formula: Change % = (October − September) ÷ September × 100" in res.text
    assert "**" not in res.text
    assert "|" not in res.text


def test_generate_narration_retries_once_then_succeeds():
    good_json = json.dumps({
        "question": "Why did net revenue go down?",
        "how": "We compared September and October. Sales volume helped most, while returns and discount depth pulled it down.",
    })
    fake = _FakeClient(['{"question": "Why did revenue fall 99%?", "how": "It dropped by ₹99,999."}', good_json])
    res = generate_narration(_sample_bridge(), client=fake)
    assert res.source == "groq_retry"
    assert res.verification.passed
    assert res.badge.startswith("Verified:")
    assert fake.chat.completions.calls[0]["temperature"] == 0.2
    assert fake.chat.completions.calls[0]["response_format"] == {"type": "json_object"}
    assert res.text.startswith("Why did net revenue go down?\n")
    assert "Result: ₹51,65,009 → ₹51,33,033 (-₹31,975, -0.62%)" in res.text


def test_generate_narration_falls_back_after_two_bad_replies():
    fake = _FakeClient(["Not valid JSON at all", '{"question": "Why down 10%?", "how": "Fell by 77,777."}'])
    res = generate_narration(_sample_bridge(), client=fake)
    assert res.source == "template"
    assert res.verification.passed
    assert "77,777" not in res.text
    assert "How:" in res.text
    assert "Formula: Change % = (October − September) ÷ September × 100" in res.text


def test_dynamic_model_discovery_filters_non_chat_and_selects_best():
    models = [
        SimpleNamespace(id="whisper-large-v3", active=True, context_window=448),
        SimpleNamespace(id="sample-guard-8b", active=True, context_window=8192),
        SimpleNamespace(id="sample-chat-8b", active=True, context_window=131072),
        SimpleNamespace(id="sample-chat-120b", active=True, context_window=131072),
        SimpleNamespace(id="sample-retired-200b", active=False, context_window=131072),
        SimpleNamespace(id="sample-preview-120b", active=True, context_window=131072),
    ]
    good_json = json.dumps({
        "question": "Why did net revenue go down?",
        "how": "We compared September and October. Sales volume helped most, while returns hurt.",
    })
    fake = _FakeClient([good_json], models=models)
    res = generate_narration(_sample_bridge(), client=fake)
    assert res.source == "groq"
    assert res.model == "sample-chat-120b"
    assert res.verification.passed


def test_formatting_helpers_and_public_facts():
    assert _humanize_segment("Serums | App") == "Serums on the app"
    assert _humanize_segment("Foundations | Website") == "Foundations on the website"
    assert _format_result_line("Net Revenue", 1373932, 1658178, 284246, "₹", False) == (
        "₹13,73,932 → ₹16,58,178 (+₹2,84,246, +20.69%)"
    )
    assert _format_result_line("UPT", 1.8424, 1.9152, 0.0728, "units/order", False) == (
        "1.842 → 1.915 (+0.073, +3.95%)"
    )

    facts = _build_public_facts(build_narration_payload(_sample_bridge()))
    assert "Serums on the app" == facts["best_segment"]
    assert "Foundations on the app" == facts["worst_segment"]
    assert facts["period_a"] == "September"
    assert facts["period_b"] == "October"
    assert not any(ch.isdigit() for ch in json.dumps(facts))


def test_simple_narration_for_upt_uses_three_decimals(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "")
    res = generate_simple_narration(
        kpi="UPT",
        period_a="2026-09",
        period_b="2026-10",
        value_a=1.8424,
        value_b=1.9152,
        unit="units/order",
        is_pct=False,
        formula="Units Sold / Orders",
    )
    assert res.verification.passed
    assert "Result: 1.842 → 1.915 (+0.073, +3.95%)" in res.text
    assert "Formula: Change % = (October − September) ÷ September × 100" in res.text
