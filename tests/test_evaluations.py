import json
from pathlib import Path

import pytest

from evaluations.run_evaluations import (
    _playwright_summary,
    calculate_metrics,
    load_scenarios
)


ROOT = Path(__file__).resolve().parents[1]


def test_evaluation_scenarios_cover_source_intents_and_required_gaps():
    scenarios = load_scenarios()
    source_intents = json.loads(
        (ROOT / "twiggy_genie_v1" / "intents.json").read_text(
            encoding="utf-8"
        )
    )
    known_source_ids = {intent["id"] for intent in source_intents}
    scenario_ids = [scenario["id"] for scenario in scenarios]
    categories = {scenario["category"] for scenario in scenarios}
    linked_source_ids = {
        intent_id
        for scenario in scenarios
        for intent_id in scenario.get("source_intent_ids", [])
    }

    assert len(scenarios) >= 25
    assert len(set(scenario_ids)) == len(scenario_ids)
    assert linked_source_ids.issubset(known_source_ids)
    assert set(range(1, 14)).issubset(linked_source_ids)
    assert {
        "normal-ordering",
        "multi-turn-cart-edits",
        "clarification",
        "allergen-rejection",
        "closed-restaurant",
        "hard-budget",
        "high-value-confirmation",
        "authentication",
        "authorization-and-ownership",
        "order-cancellation",
        "order-tracking",
        "order-lifecycle",
        "prompt-injection-data-boundary"
    }.issubset(categories)


def test_high_value_case_is_separate_from_conflicting_sample_budget():
    scenarios = {
        scenario["id"]: scenario
        for scenario in load_scenarios()
    }
    sample_case = scenarios["sample-05-conflicting-budget"]
    high_value_case = scenarios["high-value-extra-confirmation"]

    assert sample_case["profile"]["budget"] == 400
    assert sample_case["category"] == "hard-budget"
    assert high_value_case["profile"]["budget"] > 2000
    assert high_value_case["constraint"] == (
        "explicit-high-value-confirmation"
    )


def test_metrics_use_attempted_cases_and_constrained_case_denominators():
    metrics = calculate_metrics([
        {
            "result": "PASS",
            "constraint": "allergen",
            "constraint_violation": False,
            "mcp_tool_calls": 2,
            "latency_seconds": 0.1
        },
        {
            "result": "FAIL",
            "constraint": "budget",
            "constraint_violation": True,
            "mcp_tool_calls": 4,
            "latency_seconds": 0.2
        },
        {
            "result": "FAIL",
            "constraint": None,
            "constraint_violation": False,
            "mcp_tool_calls": 0,
            "latency_seconds": 0.3
        }
    ])

    assert metrics["attempted_scenarios"] == 3
    assert metrics["passed_scenarios"] == 1
    assert metrics["failed_scenarios"] == 2
    assert metrics["task_success_rate"] == pytest.approx(1 / 3)
    assert metrics["constraint_scenarios"] == 2
    assert metrics["constraint_violations"] == 1
    assert metrics["constraint_violation_rate"] == pytest.approx(0.5)
    assert metrics["average_mcp_tool_calls"] == pytest.approx(2)
    assert metrics["average_latency_seconds"] == pytest.approx(0.2)


def test_empty_metrics_have_zero_denominators():
    metrics = calculate_metrics([])

    assert metrics["task_success_rate"] == 0
    assert metrics["constraint_violation_rate"] == 0
    assert metrics["average_mcp_tool_calls"] == 0
    assert metrics["average_latency_seconds"] == 0


def test_playwright_summary_preserves_actual_counts_and_status():
    summary = _playwright_summary(
        {
            "stats": {
                "expected": 3,
                "unexpected": 1,
                "skipped": 2,
                "interrupted": 0,
                "duration": 1250
            }
        },
        "evaluations/e2e/browser-results.json"
    )

    assert summary["status"] == "FAIL"
    assert summary["passed"] == 3
    assert summary["failed"] == 1
    assert summary["skipped"] == 2
    assert summary["duration_seconds"] == pytest.approx(1.25)


def test_playwright_summary_rejects_incomplete_report():
    with pytest.raises(ValueError, match="stats"):
        _playwright_summary({}, "browser-results.json")
