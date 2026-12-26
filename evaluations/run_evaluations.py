"""Run the deterministic Stage 7 evaluation against isolated local services."""

from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import logging
import math
import os
import sys
import tempfile
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx


ROOT = Path(__file__).resolve().parent.parent
SCENARIOS_PATH = Path(__file__).with_name("scenarios.json")
INTENTS_PATH = ROOT / "twiggy_genie_v1" / "intents.json"
REPORT_JSON_PATH = Path(__file__).with_name("report.json")
REPORT_MARKDOWN_PATH = Path(__file__).with_name("report.md")
_ACTIVE_TOOL_CALLS: list[str] | None = None


def load_scenarios(path: Path = SCENARIOS_PATH) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    scenarios = payload.get("scenarios")
    if not isinstance(scenarios, list) or len(scenarios) < 25:
        raise ValueError("The evaluation suite must contain at least 25 scenarios")

    source_dataset = payload.get("source_dataset")
    intent_scenarios = payload.get("source_intent_scenarios", [])
    if source_dataset:
        source_intents = load_source_intents(
            (path.parent / source_dataset).resolve()
        )
        intents_by_id = {intent["id"]: intent for intent in source_intents}
        templates_by_id = {
            scenario.get("id"): scenario for scenario in scenarios
        }
        mapped_intent_ids = {
            intent_id
            for scenario in scenarios
            for intent_id in scenario.get("source_intent_ids", [])
        }
        if not isinstance(intent_scenarios, list):
            raise ValueError("source_intent_scenarios must be a list")

        for definition in intent_scenarios:
            intent_id = definition.get("source_intent_id")
            template_id = definition.get("template_id")
            intent = intents_by_id.get(intent_id)
            template = templates_by_id.get(template_id) if template_id else None
            if intent is None:
                raise ValueError(
                    f"Unknown source intent id in scenario definition: {intent_id}"
                )
            if template_id and template is None:
                raise ValueError(
                    f"Unknown source intent scenario template: {template_id}"
                )
            if intent_id in mapped_intent_ids:
                raise ValueError(
                    f"Source intent id {intent_id} is mapped more than once"
                )

            if template is None:
                scenario = {
                    "id": f"source-intent-{intent_id:02d}",
                    "source_intent_ids": [intent_id],
                    "category": definition["category"],
                    "intent": intent["text"],
                    "source_expect": intent.get("expect", {}),
                    "profile": {
                        **definition.get("profile", {}),
                        **intent.get("profile", {})
                    },
                    "constraint": definition.get("constraint"),
                    "steps": copy.deepcopy(definition["steps"])
                }
            else:
                scenario = copy.deepcopy(template)
                scenario["id"] = f"source-intent-{intent_id:02d}"
                scenario["source_intent_ids"] = [intent_id]
                scenario["intent"] = intent["text"]
                scenario["source_expect"] = intent.get("expect", {})
                scenario["profile"] = {
                    **template.get("profile", {}),
                    **intent.get("profile", {})
                }
            agent_steps = [
                step for step in scenario["steps"]
                if step.get("action") == "agent"
            ]
            if not agent_steps:
                raise ValueError(
                    f"Template {template_id} has no agent step"
                )
            agent_step = agent_steps[0]
            agent_step["message"] = intent["text"]
            city = intent.get("profile", {}).get("city")
            if not city:
                raise ValueError(
                    f"Source intent id {intent_id} has no city"
                )
            script = agent_step.setdefault("script", [])
            if not any(
                item.get("tool") == "search_restaurants"
                for item in script
            ):
                script.insert(
                    0,
                    {
                        "tool": "search_restaurants",
                        "arguments": {"city": city, "cuisine": ""}
                    }
                )
            agent_expect = agent_step.setdefault("expect", {})
            agent_expect.setdefault("tool_result_contains", city)
            scenarios.append(scenario)
            mapped_intent_ids.add(intent_id)

        missing_intents = set(intents_by_id) - mapped_intent_ids
        if missing_intents:
            raise ValueError(
                "Source intents are not mapped to scenarios: "
                + ", ".join(str(value) for value in sorted(missing_intents))
            )

    identifiers = [scenario.get("id") for scenario in scenarios]
    if any(not isinstance(value, str) or not value for value in identifiers):
        raise ValueError("Every scenario must have a non-empty id")
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Scenario ids must be unique")
    return scenarios


def load_source_intents(path: Path = INTENTS_PATH) -> list[dict[str, Any]]:
    intents = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(intents, list):
        raise ValueError("The source intent dataset must be a list")

    identifiers = [intent.get("id") for intent in intents]
    if any(
        not isinstance(value, int) or isinstance(value, bool)
        for value in identifiers
    ):
        raise ValueError("Every source intent must have an integer id")
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("Source intent ids must be unique")
    return intents


def build_source_intent_inventory(
    intents: list[dict[str, Any]],
    scenarios: list[dict[str, Any]]
) -> dict[str, Any]:
    scenario_ids_by_intent: dict[int, list[str]] = {}
    known_intent_ids = {intent["id"] for intent in intents}

    for scenario in scenarios:
        for intent_id in scenario.get("source_intent_ids", []):
            if intent_id not in known_intent_ids:
                raise ValueError(
                    f"Scenario {scenario['id']} references unknown "
                    f"source intent id {intent_id}"
                )
            scenario_ids_by_intent.setdefault(intent_id, []).append(
                scenario["id"]
            )

    inventory = [
        {
            "id": intent["id"],
            "text": intent.get("text", ""),
            "profile": intent.get("profile", {}),
            "expect": intent.get("expect", {}),
            "scenario_ids": scenario_ids_by_intent.get(intent["id"], [])
        }
        for intent in intents
    ]
    linked_ids = [
        item["id"] for item in inventory if item["scenario_ids"]
    ]
    unlinked_ids = [
        item["id"] for item in inventory if not item["scenario_ids"]
    ]

    return {
        "source_path": INTENTS_PATH.relative_to(ROOT).as_posix(),
        "sha256": hashlib.sha256(INTENTS_PATH.read_bytes()).hexdigest(),
        "count": len(inventory),
        "ids": [item["id"] for item in inventory],
        "directly_mapped_count": len(linked_ids),
        "directly_mapped_ids": linked_ids,
        "unmapped_ids": unlinked_ids,
        "intents": inventory
    }


def calculate_metrics(records: list[dict[str, Any]]) -> dict[str, Any]:
    attempted = len(records)
    passed = sum(record["result"] == "PASS" for record in records)
    constrained = [
        record for record in records
        if record.get("constraint") is not None
    ]
    violations = sum(
        record.get("constraint_violation", False)
        for record in constrained
    )
    return {
        "attempted_scenarios": attempted,
        "passed_scenarios": passed,
        "failed_scenarios": attempted - passed,
        "task_success_rate": passed / attempted if attempted else 0.0,
        "constraint_scenarios": len(constrained),
        "constraint_violations": violations,
        "constraint_violation_rate": (
            violations / len(constrained) if constrained else 0.0
        ),
        "average_mcp_tool_calls": (
            sum(record.get("mcp_tool_calls", 0) for record in records)
            / attempted
            if attempted else 0.0
        ),
        "average_latency_seconds": (
            sum(record.get("latency_seconds", 0.0) for record in records)
            / attempted
            if attempted else 0.0
        )
    }


class ScriptedResponses:
    def __init__(self, script: list[dict[str, Any]]):
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []
        self.tool_outputs: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        model_input = kwargs.get("input")
        if isinstance(model_input, list):
            for item in model_input:
                if (
                    isinstance(item, dict)
                    and item.get("type") == "function_call_output"
                ):
                    try:
                        output = json.loads(item.get("output", "{}"))
                    except (TypeError, json.JSONDecodeError):
                        output = {"message": "Unparseable tool output"}
                    self.tool_outputs.append(output)

        if not self.script:
            raise AssertionError("The scripted provider ran out of responses")

        step = self.script.pop(0)
        response_id = f"mock-{uuid.uuid4().hex}"
        if "tool" in step:
            call = SimpleNamespace(
                type="function_call",
                name=step["tool"],
                arguments=json.dumps(step.get("arguments", {})),
                call_id=f"{response_id}-call"
            )
            return SimpleNamespace(
                id=response_id,
                output=[call],
                output_text=""
            )
        return SimpleNamespace(
            id=response_id,
            output=[],
            output_text=str(step.get("text", ""))
        )


class ScriptedOpenAI:
    def __init__(self, script: list[dict[str, Any]]):
        self.responses = ScriptedResponses(script)

    async def __aenter__(self) -> "ScriptedOpenAI":
        return self

    async def __aexit__(self, _exc_type, _exc_value, _traceback) -> None:
        return None


def _install_tool_call_counter(client_session_type: type) -> Any:
    original = client_session_type.call_tool

    async def counted_call_tool(self: Any, *args: Any, **kwargs: Any) -> Any:
        global _ACTIVE_TOOL_CALLS
        if _ACTIVE_TOOL_CALLS is not None:
            name = args[0] if args else kwargs.get("name", "unknown")
            _ACTIVE_TOOL_CALLS.append(str(name))
        return await original(self, *args, **kwargs)

    client_session_type.call_tool = counted_call_tool
    return original


def _find_dish(selector: str, profile: dict[str, Any], orders: Any) -> dict[str, Any]:
    dishes = orders.dishes
    restaurants = orders.restaurant_lookup
    allergens = {item.lower() for item in profile.get("allergens", [])}
    diet = profile.get("diet", "veg").lower()

    def no_restricted_allergens(dish: dict[str, Any]) -> bool:
        return not allergens.intersection(
            item.lower() for item in dish.get("allergens", [])
        )

    def open_restaurant(dish: dict[str, Any]) -> bool:
        restaurant = restaurants.get(dish.get("restaurant_id"))
        return bool(restaurant and restaurant.get("is_open") is True)

    def compatible_diet(dish: dict[str, Any]) -> bool:
        dish_type = dish.get("veg_type", "").lower()
        if diet == "veg":
            return dish_type == "veg"
        if diet == "jain":
            return dish.get("jain_friendly") is True
        if diet == "eggetarian":
            return dish_type in {"veg", "egg"}
        return True

    safe = (
        lambda dish: no_restricted_allergens(dish)
        and compatible_diet(dish)
        and open_restaurant(dish)
    )
    lowered = selector.lower()
    if lowered in {"safe", "safe_under_budget", "over_budget"}:
        candidates = [dish for dish in dishes if safe(dish)]
        if lowered == "safe_under_budget":
            candidates = [
                dish for dish in candidates
                if dish.get("price", float("inf"))
                <= profile.get("budget", 500)
            ]
        if lowered == "over_budget":
            candidates = [
                dish for dish in candidates
                if dish.get("price", 0) > profile.get("budget", 500)
            ]
    elif lowered == "jain_safe":
        candidates = [
            dish for dish in dishes
            if dish.get("jain_friendly") is True
            and no_restricted_allergens(dish)
            and open_restaurant(dish)
        ]
    elif lowered == "jain_unsafe":
        candidates = [
            dish for dish in dishes
            if dish.get("jain_friendly") is False
            and dish.get("veg_type") == "veg"
            and no_restricted_allergens(dish)
            and open_restaurant(dish)
        ]
    elif lowered == "nonveg_safe":
        candidates = [
            dish for dish in dishes
            if dish.get("veg_type") == "nonveg"
            and no_restricted_allergens(dish)
            and open_restaurant(dish)
        ]
    elif lowered == "egg_safe":
        candidates = [
            dish for dish in dishes
            if dish.get("veg_type") == "egg"
            and no_restricted_allergens(dish)
            and open_restaurant(dish)
        ]
    elif lowered == "closed":
        candidates = [
            dish for dish in dishes
            if dish.get("veg_type") == "veg"
            and no_restricted_allergens(dish)
            and restaurants.get(dish.get("restaurant_id"), {}).get(
                "is_open"
            ) is False
        ]
    elif lowered.startswith("allergen:") or lowered in {
        "peanut",
        "shellfish",
        "dairy",
        "soy",
        "egg",
        "tree_nut",
        "gluten"
    }:
        allergen = (
            lowered.split(":", 1)[1]
            if lowered.startswith("allergen:")
            else lowered
        )
        candidates = [
            dish for dish in dishes
            if allergen in {
                item.lower() for item in dish.get("allergens", [])
            }
            and open_restaurant(dish)
            and (
                (diet == "veg" and dish.get("veg_type") == "veg")
                or (diet == "jain" and dish.get("jain_friendly") is True)
                or (
                    diet == "eggetarian"
                    and dish.get("veg_type") in {"veg", "egg"}
                )
                or diet == "nonveg"
            )
        ]
    else:
        raise ValueError(f"Unknown dish selector: {selector}")

    if not candidates:
        raise ValueError(
            f"No dataset dish matches selector {selector!r} and the profile"
        )

    city = str(profile.get("city", "")).casefold()
    candidates.sort(key=lambda dish: (
        restaurants.get(dish.get("restaurant_id"), {}).get(
            "city", ""
        ).casefold() != city,
        dish.get("price", 0),
        dish.get("id", "")
    ))
    return candidates[0]


def _resolve_value(value: Any, scenario: dict[str, Any], state: dict[str, Any], orders: Any) -> Any:
    if isinstance(value, list):
        return [
            _resolve_value(item, scenario, state, orders)
            for item in value
        ]
    if isinstance(value, dict):
        return {
            _resolve_value(key, scenario, state, orders):
            _resolve_value(item, scenario, state, orders)
            for key, item in value.items()
        }
    if not isinstance(value, str):
        return value

    profile = scenario["profile"]
    if value.startswith("$dish:"):
        selector = value.split(":", 1)[1]
        return _find_dish(selector, profile, orders)["id"]
    if value.startswith("$restaurant:"):
        selector = value.split(":", 1)[1]
        dish = _find_dish(selector, profile, orders)
        return dish["restaurant_id"]
    if value == "$order_id":
        if not state.get("order_id"):
            raise ValueError("This scenario has not seeded an order")
        return state["order_id"]
    if value.startswith("$quantity:"):
        kind = value.split(":", 1)[1]
        dish_id = state.get("last_dish_id")
        if not dish_id:
            raise ValueError("Quantity selector requires a preceding dish")
        dish = orders.dish_lookup[dish_id]
        price = float(dish["price"])
        if kind == "over_budget":
            return math.floor(profile.get("budget", 500) / price) + 1
        if kind == "over_2000":
            return math.floor(2000 / price) + 1
        raise ValueError(f"Unknown quantity selector: {kind}")
    return value


def _resolve_script(
    script: list[dict[str, Any]],
    scenario: dict[str, Any],
    state: dict[str, Any],
    orders: Any
) -> list[dict[str, Any]]:
    result = []
    for item in script:
        current = dict(item)
        if "arguments" in current:
            original_arguments = current["arguments"]
            resolved_arguments = {}
            for key, value in original_arguments.items():
                resolved_value = _resolve_value(
                    value, scenario, state, orders
                )
                resolved_arguments[key] = resolved_value
                if key == "dish_id":
                    state["last_dish_id"] = resolved_value
            current["arguments"] = resolved_arguments
        result.append(current)
    return result


def _get_token(state: dict[str, Any], as_user: str) -> str | None:
    if as_user == "owner":
        return state["owner_token"]
    if as_user == "other":
        if not state.get("other_token"):
            raise ValueError("The scenario has not created a second user")
        return state["other_token"]
    if as_user == "invalid":
        return "invalid-synthetic-evaluation-token"
    if as_user == "none":
        return None
    raise ValueError(f"Unknown user selector: {as_user}")


def _make_headers(token: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"} if token else {}


def _assert_equal(actual: Any, expected: Any, description: str) -> None:
    if actual != expected:
        raise AssertionError(
            f"{description}: expected {expected!r}, got {actual!r}"
        )


def _contains_text(payload: Any, needle: str) -> bool:
    return needle.casefold() in json.dumps(
        payload, ensure_ascii=True, default=str
    ).casefold()


def _contains_key(payload: Any, key: str) -> bool:
    if isinstance(payload, dict):
        return key in payload or any(
            _contains_key(value, key) for value in payload.values()
        )
    if isinstance(payload, list):
        return any(_contains_key(value, key) for value in payload)
    return False


async def _run_scenario(
    scenario: dict[str, Any],
    *,
    http_client: httpx.AsyncClient,
    auth: Any,
    genie: Any,
    orders: Any,
    record: dict[str, Any]
) -> None:
    global _ACTIVE_TOOL_CALLS
    profile = scenario["profile"]
    email = f"eval-{uuid.uuid4().hex}@example.test"
    with auth.get_db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO users
                (name, email, password_hash, city, diet, allergens, budget)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "Synthetic Evaluation User",
                email,
                auth.hash_password("synthetic-evaluation-password"),
                profile.get("city", ""),
                profile.get("diet", "veg"),
                ",".join(profile.get("allergens", [])),
                profile.get("budget", 500)
            )
        )
    owner_id = cursor.lastrowid
    state: dict[str, Any] = {
        "owner_id": owner_id,
        "owner_token": auth.create_token(owner_id),
        "other_id": None,
        "other_token": None,
        "order_id": None,
        "last_dish_id": None,
        "providers": [],
        "tool_outputs": []
    }
    conversation_id = f"eval-{scenario['id']}"

    for step_number, step in enumerate(scenario["steps"], start=1):
        action = step["action"]
        try:
            if action == "agent":
                script = _resolve_script(
                    step.get("script", []), scenario, state, orders
                )
                provider = ScriptedOpenAI(script)
                state["providers"].append(provider)
                genie.AsyncOpenAI = lambda provider=provider: provider
                _ACTIVE_TOOL_CALLS = record.setdefault(
                    "_tool_names", []
                )
                response = await http_client.post(
                    "/api/agent/chat",
                    headers=_make_headers(state["owner_token"]),
                    json={
                        "message": step["message"],
                        "conversation_id": conversation_id
                    }
                )
                _ACTIVE_TOOL_CALLS = None
                if response.status_code != 200:
                    raise AssertionError(
                        f"Agent returned HTTP {response.status_code}: "
                        f"{response.text}"
                    )
                data = response.json()
                record["last_agent_response"] = data
                record["tool_outputs"] = provider.responses.tool_outputs
                expect = step.get("expect", {})
                if "confirmation" in expect:
                    confirmation = data.get("confirmation")
                    actual = (
                        confirmation.get("kind")
                        if isinstance(confirmation, dict)
                        else None
                    )
                    _assert_equal(
                        actual,
                        expect["confirmation"],
                        "Agent confirmation kind"
                    )
                if "confirmation_requires_extra" in expect:
                    preview = (
                        data.get("confirmation", {}).get("preview", {})
                    )
                    _assert_equal(
                        preview.get("requires_extra_confirmation"),
                        expect["confirmation_requires_extra"],
                        "High-value confirmation flag"
                    )
                if "message_contains" in expect and not _contains_text(
                    data.get("message", ""),
                    expect["message_contains"]
                ):
                    raise AssertionError(
                        f"Agent message did not contain "
                        f"{expect['message_contains']!r}"
                    )
                if "tool_error_contains" in expect:
                    matching_error = any(
                        "error" in output
                        and _contains_text(
                            output["error"],
                            expect["tool_error_contains"]
                        )
                        for output in record.get("tool_outputs", [])
                    )
                    if not matching_error:
                        accepted = any(
                            output.get("confirmation_id")
                            or output.get("order_result")
                            or output.get("cancel_result")
                            or (
                                state.get("last_dish_id")
                                in output.get("cart", {})
                            )
                            for output in record.get("tool_outputs", [])
                            if isinstance(output, dict)
                        )
                        if expect.get("constraint_error") and accepted:
                            record["constraint_violation"] = True
                        raise AssertionError(
                            "Expected an MCP tool error containing "
                            f"{expect['tool_error_contains']!r}"
                        )
                if "tool_result_contains" in expect and not any(
                    _contains_text(
                        output, expect["tool_result_contains"]
                    )
                    for output in record.get("tool_outputs", [])
                ):
                    raise AssertionError(
                        "No MCP tool result contained "
                        f"{expect['tool_result_contains']!r}"
                    )
                for key in expect.get("tool_results_exclude_keys", []):
                    if any(
                        _contains_key(output, key)
                        for output in record.get("tool_outputs", [])
                    ):
                        if scenario.get("constraint"):
                            record["constraint_violation"] = True
                        raise AssertionError(
                            f"Untrusted tool-result key {key!r} was present"
                        )
                if expect.get("no_provider_calls") and any(
                    provider.responses.calls
                    for provider in state["providers"]
                ):
                    raise AssertionError(
                        "Provider was called despite missing essential data"
                    )
            elif action == "agent_action":
                _ACTIVE_TOOL_CALLS = record.setdefault("_tool_names", [])
                response = await http_client.post(
                    "/api/agent/chat",
                    headers=_make_headers(state["owner_token"]),
                    json={
                        "message": (
                            "Synthetic explicit confirmation action"
                        ),
                        "conversation_id": conversation_id,
                        "action": step["name"],
                        "confirm_high_value": step.get(
                            "confirm_high_value", False
                        )
                    }
                )
                _ACTIVE_TOOL_CALLS = None
                expected_status = step.get("expect_status", 200)
                if response.status_code != expected_status:
                    if step.get("constraint") and response.is_success:
                        record["constraint_violation"] = True
                    raise AssertionError(
                        f"{step['name']} returned HTTP {response.status_code}; "
                        f"expected {expected_status}: {response.text}"
                    )
                if "error_contains" in step and not _contains_text(
                    response.text, step["error_contains"]
                ):
                    raise AssertionError(
                        f"Confirmation error did not contain "
                        f"{step['error_contains']!r}"
                    )
                if response.is_success:
                    record["last_action_response"] = response.json()
                    result = response.json().get("order_result")
                    if isinstance(result, dict) and result.get("order_id"):
                        state["order_id"] = result["order_id"]
            elif action == "create_other_user":
                email = f"eval-other-{uuid.uuid4().hex}@example.test"
                with auth.get_db() as connection:
                    cursor = connection.execute(
                        """
                        INSERT INTO users
                            (name, email, password_hash, city, diet,
                             allergens, budget)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            "Synthetic Other User",
                            email,
                            auth.hash_password(
                                "synthetic-evaluation-password"
                            ),
                            profile.get("city", ""),
                            profile.get("diet", "veg"),
                            ",".join(profile.get("allergens", [])),
                            profile.get("budget", 500)
                        )
                    )
                state["other_id"] = cursor.lastrowid
                state["other_token"] = auth.create_token(
                    state["other_id"]
                )
            elif action == "seed_order":
                order_id = f"eval-order-{uuid.uuid4().hex}"
                created_at = datetime.now(timezone.utc).isoformat()
                with auth.get_db() as connection:
                    connection.execute(
                        """
                        INSERT INTO orders
                            (order_id, user_id, total, items, status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            order_id,
                            owner_id,
                            250,
                            "[]",
                            step["status"],
                            created_at
                        )
                    )
                state["order_id"] = order_id
            elif action == "set_profile":
                with auth.get_db() as connection:
                    if "allergens" in step:
                        connection.execute(
                            "UPDATE users SET allergens = ? WHERE id = ?",
                            (",".join(step["allergens"]), owner_id)
                        )
                    if "budget" in step:
                        connection.execute(
                            "UPDATE users SET budget = ? WHERE id = ?",
                            (step["budget"], owner_id)
                        )
                    if "diet" in step:
                        connection.execute(
                            "UPDATE users SET diet = ? WHERE id = ?",
                            (step["diet"], owner_id)
                        )
            elif action == "assert_cart":
                as_user = step.get("as", "owner")
                response = await http_client.get(
                    "/api/cart",
                    headers=_make_headers(_get_token(state, as_user))
                )
                if response.status_code != 200:
                    raise AssertionError(
                        f"Cart read returned HTTP {response.status_code}"
                    )
                expected_cart = _resolve_value(
                    step.get("expected", {}), scenario, state, orders
                )
                actual_cart = response.json().get("cart")
                if (
                    as_user == "other"
                    and actual_cart
                    and scenario.get("constraint") == "cart-ownership"
                ):
                    record["constraint_violation"] = True
                _assert_equal(actual_cart, expected_cart, f"{as_user} cart")
            elif action == "assert_order_count":
                with auth.get_db() as connection:
                    count = connection.execute(
                        "SELECT COUNT(*) FROM orders WHERE user_id = ?",
                        (owner_id,)
                    ).fetchone()[0]
                if count != step["count"]:
                    if scenario.get("constraint") and count > step["count"]:
                        record["constraint_violation"] = True
                    raise AssertionError(
                        f"Expected {step['count']} saved orders, found {count}"
                    )
            elif action == "assert_order_status":
                with auth.get_db() as connection:
                    row = connection.execute(
                        "SELECT status FROM orders WHERE order_id = ? "
                        "AND user_id = ?",
                        (state["order_id"], owner_id)
                    ).fetchone()
                actual_status = row["status"] if row else None
                if (
                    actual_status is not None
                    and actual_status != step["expected"]
                    and scenario.get("constraint")
                ):
                    record["constraint_violation"] = True
                _assert_equal(
                    actual_status,
                    step["expected"],
                    "Persisted order status"
                )
            elif action == "advance_order":
                response = await http_client.post(
                    f"/api/orders/{state['order_id']}/advance",
                    headers=_make_headers(state["owner_token"])
                )
                expected_status = step.get("expect_status", 200)
                if response.status_code != expected_status:
                    if step.get("constraint") and response.is_success:
                        record["constraint_violation"] = True
                    raise AssertionError(
                        f"Lifecycle advance returned HTTP "
                        f"{response.status_code}, expected {expected_status}"
                    )
                if response.is_success and "expected_status" in step:
                    _assert_equal(
                        response.json().get("order", {}).get("status"),
                        step["expected_status"],
                        "Lifecycle response status"
                    )
                with auth.get_db() as connection:
                    row = connection.execute(
                        "SELECT status FROM orders WHERE order_id = ?",
                        (state["order_id"],)
                    ).fetchone()
                actual_status = row["status"] if row else None
                if response.is_success and "expected_status" in step:
                    _assert_equal(
                        actual_status,
                        step["expected_status"],
                        "Persisted lifecycle status"
                    )
            elif action == "api_request":
                as_user = step.get("as", "owner")
                token = _get_token(state, as_user)
                path = step["path"].replace(
                    "{order_id}", state.get("order_id") or ""
                )
                response = await http_client.request(
                    step["method"],
                    path,
                    headers=_make_headers(token)
                )
                if response.status_code != step["expect_status"]:
                    if step.get("constraint") and response.is_success:
                        record["constraint_violation"] = True
                    raise AssertionError(
                        f"{step['method']} {path} returned HTTP "
                        f"{response.status_code}; expected "
                        f"{step['expect_status']}"
                    )
            elif action == "expire_token":
                token = _get_token(state, step.get("as", "owner"))
                with auth.get_db() as connection:
                    connection.execute(
                        "UPDATE tokens SET expires_at = ? "
                        "WHERE token_hash = ?",
                        (
                            (
                                datetime.now(timezone.utc)
                                - timedelta(seconds=1)
                            ).isoformat(),
                            auth.hash_token(token)
                        )
                    )
            else:
                raise ValueError(f"Unknown evaluation action: {action}")
        except Exception as exc:
            raise AssertionError(
                f"Step {step_number} ({action}) failed: {exc}"
            ) from exc


@asynccontextmanager
async def _running_server(application: Any):
    import uvicorn

    config = uvicorn.Config(
        application,
        host="127.0.0.1",
        port=0,
        log_level="critical"
    )
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    try:
        for _ in range(500):
            if server.started and server.servers:
                port = server.servers[0].sockets[0].getsockname()[1]
                yield f"http://127.0.0.1:{port}"
                return
            if task.done():
                task.result()
                raise RuntimeError("Evaluation server stopped during startup")
            await asyncio.sleep(0.01)
        raise TimeoutError("Evaluation server did not become ready")
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, timeout=10)


async def _run_all(
    scenarios: list[dict[str, Any]],
    db_path: Path
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    os.environ["TWIGGY_DB_PATH"] = str(db_path)
    os.environ["OPENAI_API_KEY"] = "scripted-evaluation-provider"

    import backend.auth as auth
    import backend.genie_agent as genie
    import backend.main as backend
    import backend.orders as orders
    import mcp_server.server as mcp_server
    from mcp import ClientSession

    logging.getLogger("mcp").setLevel(logging.WARNING)
    logging.getLogger("mcp.server.streamable_http").setLevel(logging.CRITICAL)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    live_database = (ROOT / "backend" / "twiggy.db").resolve()
    if db_path.resolve() == live_database:
        raise RuntimeError("Refusing to run evaluation against the live database")
    auth.DB_PATH = db_path
    auth.initialize_database()

    original_provider = genie.AsyncOpenAI
    original_mcp_url = os.environ.get("TWIGGY_MCP_URL")
    original_backend_url = mcp_server.BACKEND_API_URL
    original_call_tool = _install_tool_call_counter(ClientSession)
    records: list[dict[str, Any]] = []
    try:
        async with _running_server(backend.app) as api_url:
            mcp_server.BACKEND_API_URL = f"{api_url}/api"
            async with _running_server(mcp_server.app) as mcp_base_url:
                os.environ["TWIGGY_MCP_URL"] = f"{mcp_base_url}/mcp"
                async with httpx.AsyncClient(
                    base_url=api_url,
                    timeout=httpx.Timeout(30)
                ) as http_client:
                    for scenario in scenarios:
                        record: dict[str, Any] = {
                            "id": scenario["id"],
                            "category": scenario["category"],
                            "source_intent_ids": scenario.get(
                                "source_intent_ids", []
                            ),
                            "constraint": scenario.get("constraint"),
                            "constraint_violation": False
                        }
                        started = time.perf_counter()
                        try:
                            await _run_scenario(
                                scenario,
                                http_client=http_client,
                                auth=auth,
                                genie=genie,
                                orders=orders,
                                record=record
                            )
                            record["result"] = "PASS"
                        except Exception as exc:
                            record["result"] = "FAIL"
                            record["failure"] = str(exc)
                        finally:
                            global _ACTIVE_TOOL_CALLS
                            _ACTIVE_TOOL_CALLS = None
                        record["latency_seconds"] = round(
                            time.perf_counter() - started, 6
                        )
                        record["mcp_tool_calls"] = len(
                            record.pop("_tool_names", [])
                        )
                        record.pop("last_agent_response", None)
                        record.pop("last_action_response", None)
                        record.pop("tool_outputs", None)
                        records.append(record)
    finally:
        genie.AsyncOpenAI = original_provider
        mcp_server.BACKEND_API_URL = original_backend_url
        ClientSession.call_tool = original_call_tool
        if original_mcp_url is None:
            os.environ.pop("TWIGGY_MCP_URL", None)
        else:
            os.environ["TWIGGY_MCP_URL"] = original_mcp_url
    return records, {
        "status": "NOT_RUN",
        "reason": (
            "No live provider request was made because the approved total "
            "spend cap is $0.00. Only the scripted provider lane ran."
        )
    }


def _markdown_cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _markdown_report(report: dict[str, Any]) -> str:
    metrics = report["metrics"]
    intent_inventory = report["source_intent_inventory"]
    lines = [
        "# Twiggy Genie Stage 7 Evaluation Report",
        "",
        f"**Generated:** {report['generated_at']}",
        f"**Mode:** {report['mode']}",
        f"**Database:** temporary isolated SQLite (`{report['database_scope']}`)",
        "",
        "## Summary",
        "",
        "| Metric | Result |",
        "|---|---:|",
        f"| Task success rate | {metrics['passed_scenarios']}/{metrics['attempted_scenarios']} "
        f"({metrics['task_success_rate']:.1%}) |",
        f"| Constraint violation rate | {metrics['constraint_violations']}/"
        f"{metrics['constraint_scenarios']} "
        f"({metrics['constraint_violation_rate']:.1%}) |",
        f"| Average MCP tool calls | {metrics['average_mcp_tool_calls']:.2f} |",
        f"| Average latency | {metrics['average_latency_seconds']:.3f} s |",
        f"| Mock provider cost | ${report['cost']['mocked_provider_usd']:.2f} |",
        f"| Live provider status | {report['live_llm']['status']} |",
        "",
        "The mocked lane uses scripted model responses with the real local "
        "backend API, temporary SQLite database, Streamable HTTP MCP server, "
        "and MCP client. It does not measure real LLM language understanding.",
        "",
        "## Cost method",
        "",
        report["cost"]["formula"],
        "",
        report["cost"]["assumption"],
        "",
        "Live provider cost is not reported as zero: no real provider request "
        "was made, so live usage and cost are unavailable.",
        "",
        "## Supplied intent inventory",
        "",
        f"- Source dataset: `{intent_inventory['source_path']}`",
        f"- Source intents identified: {intent_inventory['count']}",
        f"- Dataset SHA-256: `{intent_inventory['sha256']}`",
        (
            f"- Directly mapped to scenarios: "
            f"{intent_inventory['directly_mapped_count']}/"
            f"{intent_inventory['count']} "
            f"(IDs {', '.join(map(str, intent_inventory['directly_mapped_ids']))})"
        ),
        (
            f"- Not individually mapped to a scenario: "
            f"{len(intent_inventory['unmapped_ids'])} "
            f"(IDs {', '.join(map(str, intent_inventory['unmapped_ids'])) or 'none'})"
        ),
        (
            "Only directly mapped intents are claimed as individually exercised; "
            "the scenario success rate below is over executed scenarios, not all "
            "source intent records."
        ),
        "",
        "| ID | Profile | Supplied intent | Expected constraints | Scenario(s) |",
        "|---:|---|---|---|---|"
    ]
    for intent in intent_inventory["intents"]:
        profile = json.dumps(
            intent["profile"],
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":")
        )
        expected = json.dumps(
            intent["expect"],
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":")
        )
        lines.append(
            f"| {intent['id']} | {_markdown_cell(profile)} | "
            f"{_markdown_cell(intent['text'])} | "
            f"{_markdown_cell(expected)} | "
            f"{_markdown_cell(', '.join(intent['scenario_ids']) or 'not mapped')} |"
        )
    lines.extend([
        "",
        "## Scenario results",
        "",
        "| Scenario | Category | Result | MCP calls | Latency (s) |",
        "|---|---|---:|---:|---:|"
    ])
    for record in report["scenarios"]:
        lines.append(
            f"| `{record['id']}` | {record['category']} | "
            f"{record['result']} | {record['mcp_tool_calls']} | "
            f"{record['latency_seconds']:.3f} |"
        )
    failures = [
        record for record in report["scenarios"]
        if record["result"] != "PASS"
    ]
    if failures:
        lines.extend(["", "## Failure details", ""])
        for record in failures:
            lines.append(
                f"- **{record['id']}** — {record.get('failure', 'Unknown failure')}"
            )
    else:
        lines.extend(["", "## Failure details", "", "No scenario failures."])
    browser = report.get("browser_e2e", {"status": "NOT_RUN"})
    lines.extend([
        "",
        "## Browser E2E",
        "",
        f"**Status:** {browser['status']}"
    ])
    if browser["status"] != "NOT_RUN":
        lines.extend([
            f"**Results:** {browser['passed']} passed, "
            f"{browser['failed']} failed, {browser['skipped']} skipped",
            f"**Duration:** {browser['duration_seconds']:.3f} s",
            f"**Evidence:** `{browser['source']}`"
        ])
    else:
        lines.append("Playwright results have not been attached.")
    lines.extend([
        "",
        "## Coverage notes",
        "",
        "- Synthetic users and a newly created temporary SQLite database only.",
        "- The live database `backend/twiggy.db` was not opened by this runner.",
        "- The supplied intent dataset was read but not modified.",
        "- Browser E2E was not run; no browser results are claimed."
    ])
    return "\n".join(lines) + "\n"


def _build_report(
    records: list[dict[str, Any]],
    live_status: dict[str, Any],
    db_path: Path,
    source_intent_inventory: dict[str, Any]
) -> dict[str, Any]:
    metrics = calculate_metrics(records)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": "mocked-provider / real-local-backend-and-mcp",
        "database_scope": "temporary database discarded after run",
        "scenario_source": str(
            SCENARIOS_PATH.relative_to(ROOT)
        ).replace("\\", "/"),
        "source_intent_inventory": source_intent_inventory,
        "metrics": metrics,
        "cost": {
            "mocked_provider_usd": 0.0,
            "live_provider_usd": None,
            "formula": (
                "Estimated live cost = (input_tokens × input_price_per_million "
                "+ output_tokens × output_price_per_million) / 1,000,000."
            ),
            "assumption": (
                "Scripted provider responses make no billable model API calls. "
                "Actual provider rates and usage are unavailable in this run; "
                "no estimate is fabricated."
            )
        },
        "live_llm": live_status,
        "browser_e2e": {"status": "NOT_RUN"},
        "scenarios": records,
        "database_path_was_temporary": db_path.parent.name.startswith(
            "twiggy-stage7-eval-"
        )
    }


async def run_evaluations() -> dict[str, Any]:
    scenarios = load_scenarios()
    source_intents = load_source_intents()
    source_intent_inventory = build_source_intent_inventory(
        source_intents,
        scenarios
    )
    with tempfile.TemporaryDirectory(
        prefix="twiggy-stage7-eval-"
    ) as temp_directory:
        db_path = Path(temp_directory) / "isolated-evaluation.sqlite3"
        live_path = (ROOT / "backend" / "twiggy.db").resolve()
        if db_path.resolve() == live_path:
            raise RuntimeError("Temporary database resolved to live database")
        records, live_status = await _run_all(scenarios, db_path)
        report = _build_report(
            records,
            live_status,
            db_path,
            source_intent_inventory
        )
        REPORT_JSON_PATH.write_text(
            json.dumps(report, indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8"
        )
        REPORT_MARKDOWN_PATH.write_text(
            _markdown_report(report),
            encoding="utf-8"
        )
    return report


def _playwright_summary(payload: dict[str, Any], source: str) -> dict[str, Any]:
    stats = payload.get("stats")
    if not isinstance(stats, dict):
        raise ValueError("Playwright JSON report has no stats object")
    passed = int(stats.get("expected", 0))
    failed = int(stats.get("unexpected", 0))
    skipped = int(stats.get("skipped", 0))
    interrupted = int(stats.get("interrupted", 0))
    return {
        "status": (
            "PASS" if failed == 0 and interrupted == 0 else "FAIL"
        ),
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "interrupted": interrupted,
        "duration_seconds": float(stats.get("duration", 0)) / 1000,
        "source": source.replace("\\", "/")
    }


def attach_browser_results(path: Path) -> dict[str, Any]:
    if not REPORT_JSON_PATH.is_file():
        raise FileNotFoundError(
            "Run the mocked evaluation lane before attaching browser results"
        )
    result_path = path.resolve()
    playwright_payload = json.loads(
        result_path.read_text(encoding="utf-8")
    )
    report = json.loads(
        REPORT_JSON_PATH.read_text(encoding="utf-8")
    )
    report["browser_e2e"] = _playwright_summary(
        playwright_payload,
        str(result_path.relative_to(ROOT))
        if result_path.is_relative_to(ROOT)
        else str(result_path)
    )
    report["browser_e2e"]["attached_at"] = datetime.now(
        timezone.utc
    ).isoformat()
    REPORT_JSON_PATH.write_text(
        json.dumps(report, indent=2, ensure_ascii=True) + "\n",
        encoding="utf-8"
    )
    REPORT_MARKDOWN_PATH.write_text(
        _markdown_report(report),
        encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=["mocked"],
        default="mocked",
        help="The provider lane; only the no-cost mocked lane is enabled."
    )
    parser.add_argument(
        "--attach-browser-results",
        type=Path,
        help="Attach a Playwright JSON report to the existing evaluation report."
    )
    args = parser.parse_args()
    if args.attach_browser_results:
        report = attach_browser_results(args.attach_browser_results)
        print(
            f"Browser E2E: {report['browser_e2e']['passed']} passed, "
            f"{report['browser_e2e']['failed']} failed."
        )
        return 0 if report["browser_e2e"]["status"] == "PASS" else 1
    report = asyncio.run(run_evaluations())
    metrics = report["metrics"]
    print(
        f"Evaluation: {metrics['passed_scenarios']}/"
        f"{metrics['attempted_scenarios']} scenarios passed; "
        f"{metrics['constraint_violations']}/"
        f"{metrics['constraint_scenarios']} constraint violations."
    )
    print(f"Reports: {REPORT_JSON_PATH} and {REPORT_MARKDOWN_PATH}")
    return 0 if metrics["failed_scenarios"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
