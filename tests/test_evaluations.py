import json
from pathlib import Path

import pytest

from evaluations.run_evaluations import (
    _playwright_summary,
    build_source_intent_inventory,
    calculate_metrics,
    load_scenarios,
    load_source_intents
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

    assert len(scenarios) == 55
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


def test_source_intent_inventory_lists_all_ids_and_mapping_gaps():
    intents = load_source_intents()
    inventory = build_source_intent_inventory(intents, load_scenarios())

    assert inventory["count"] == 40
    assert inventory["ids"] == list(range(1, 41))
    assert inventory["directly_mapped_count"] == 40
    assert inventory["directly_mapped_ids"] == list(range(1, 41))
    assert inventory["unmapped_ids"] == []


def test_each_previously_unmapped_source_intent_has_a_city_search_scenario():
    intents = {
        intent["id"]: intent for intent in load_source_intents()
    }
    scenarios = {
        scenario["source_intent_ids"][0]: scenario
        for scenario in load_scenarios()
        if scenario["id"].startswith("source-intent-")
    }

    assert sorted(scenarios) == [
        14, 15, 16, 17, 19, 20, 21, 22, 23, 24, 26, 27,
        28, 29, 30, 31, 33, 34, 35, 36, 37, 38, 40
    ]
    for intent_id, scenario in scenarios.items():
        intent = intents[intent_id]
        agent_step = next(
            step for step in scenario["steps"]
            if step["action"] == "agent"
        )
        assert scenario["intent"] == intent["text"]
        assert scenario["source_expect"] == intent["expect"]
        assert scenario["profile"]["city"] == intent["profile"]["city"]
        assert agent_step["message"] == intent["text"]
        searches = [
            item for item in agent_step["script"]
            if item.get("tool") == "search_restaurants"
        ]
        assert len(searches) == 1
        assert searches[0]["arguments"]["city"] == intent["profile"]["city"]
        if intent_id == 34:
            assert scenario["category"] == "budget-and-availability"
            assert (
                agent_step["expect"]["tool_result_contains"]
                == '"count": 0'
            )
        else:
            assert (
                agent_step["expect"]["tool_result_contains"]
                == intent["profile"]["city"]
            )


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
