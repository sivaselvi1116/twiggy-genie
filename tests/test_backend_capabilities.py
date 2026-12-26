from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import backend.auth as auth
import backend.main as main
from backend.cart import carts
from backend.main import app
from backend.orders import (
    confirmations,
    dishes as order_dishes,
    restaurant_lookup,
)


@pytest.fixture
def isolated_database(tmp_path, monkeypatch):
    database = tmp_path / "isolated-stage3.sqlite3"
    production_database = Path(auth.__file__).parent / "twiggy.db"
    assert database.resolve() != production_database.resolve()
    monkeypatch.setattr(auth, "DB_PATH", database)
    auth.initialize_database()
    carts.clear()
    confirmations.clear()
    yield database
    carts.clear()
    confirmations.clear()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def create_user(email, budget=500, city="Bengaluru", diet="veg"):
    with auth.get_db() as connection:
        cursor = connection.execute(
            """
            INSERT INTO users
                (name, email, password_hash, budget, city, diet)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (email, email, auth.hash_password("test-password"), budget, city, diet)
        )

    return cursor.lastrowid


def token_headers(user_id):
    return {
        "Authorization": f"Bearer {auth.create_token(user_id)}"
    }


def safe_open_dish():
    return next(
        dish for dish in order_dishes
        if dish["veg_type"] == "veg"
        and not dish.get("allergens")
        and restaurant_lookup[dish["restaurant_id"]].get("is_open") is True
    )


def test_cart_update_remove_and_user_isolation(isolated_database, client):
    owner_id = create_user("cart-owner@example.test")
    other_id = create_user("cart-other@example.test")
    dish = safe_open_dish()
    owner_headers = token_headers(owner_id)
    other_headers = token_headers(other_id)

    added = client.post(
        "/api/cart/add",
        json={"dish_id": dish["id"], "quantity": 1},
        headers=owner_headers
    )
    assert added.status_code == 200
    assert added.json()["cart"] == {dish["id"]: 1}
    assert client.get(
        "/api/cart",
        headers=other_headers
    ).json()["cart"] == {}

    updated = client.put(
        f"/api/cart/{dish['id']}",
        json={"quantity": 3},
        headers=owner_headers
    )
    assert updated.status_code == 200
    assert updated.json()["cart"] == {dish["id"]: 3}

    assert client.put(
        f"/api/cart/{dish['id']}",
        json={"quantity": 0},
        headers=owner_headers
    ).status_code == 422
    assert client.delete(
        f"/api/cart/{dish['id']}",
        headers=other_headers
    ).status_code == 404

    removed = client.delete(
        f"/api/cart/{dish['id']}",
        headers=owner_headers
    )
    assert removed.status_code == 200
    assert removed.json()["cart"] == {}
    assert client.delete(f"/api/cart/{dish['id']}").status_code == 401


def test_restaurant_budget_filter_and_eta_validation(
    isolated_database, client
):
    budget = min(dish["price"] for dish in main.dishes)
    qualifying_ids = {
        dish["restaurant_id"]
        for dish in main.dishes
        if dish["price"] <= budget
    }
    city = next(
        restaurant["city"]
        for restaurant in main.restaurants
        if restaurant["id"] in qualifying_ids
    )
    user_id = create_user(
        "budget-search@example.test",
        budget=budget,
        city=city
    )

    public_results = client.get(
        "/api/restaurants",
        params={"city": city}
    )
    assert public_results.status_code == 200
    assert all(
        restaurant["city"].lower() == city.lower()
        for restaurant in public_results.json()["restaurants"]
    )

    filtered = client.get(
        "/api/restaurants",
        params={"city": city},
        headers=token_headers(user_id)
    )
    assert filtered.status_code == 200
    expected_ids = {
        restaurant["id"]
        for restaurant in main.restaurants
        if restaurant["city"].lower() == city.lower()
        and restaurant["id"] in qualifying_ids
    }
    assert {
        restaurant["id"]
        for restaurant in filtered.json()["restaurants"]
    } == expected_ids

    city_center = main.CITY_COORDINATES[city.lower()]
    eta_response = client.get(
        "/api/restaurants",
        params={
            "city": city,
            "delivery_lat": city_center[0],
            "delivery_lng": city_center[1]
        },
        headers=token_headers(user_id)
    )
    assert eta_response.status_code == 200
    assert all(
        "estimated_eta_minutes" in restaurant
        for restaurant in eta_response.json()["restaurants"]
    )
    eta_limit = sorted(
        restaurant["estimated_eta_minutes"]
        for restaurant in eta_response.json()["restaurants"]
    )[len(eta_response.json()["restaurants"]) // 2]
    filtered_eta = client.get(
        "/api/restaurants",
        params={"city": city, "max_eta_minutes": eta_limit},
        headers=token_headers(user_id)
    )
    assert filtered_eta.status_code == 200
    expected_eta_ids = {
        restaurant["id"]
        for restaurant in eta_response.json()["restaurants"]
        if restaurant["estimated_eta_minutes"] <= eta_limit
    }
    assert {
        restaurant["id"]
        for restaurant in filtered_eta.json()["restaurants"]
    } == expected_eta_ids

    assert client.get(
        "/api/restaurants",
        params={"delivery_lat": 12.0}
    ).status_code == 422
    assert client.get(
        "/api/restaurants",
        params={"delivery_lat": 91, "delivery_lng": 0}
    ).status_code == 422
    assert client.get(
        "/api/restaurants",
        params={"max_eta_minutes": 30}
    ).status_code == 422
    assert client.get(
        "/api/restaurants",
        headers={"Authorization": "Bearer invalid-token"}
    ).status_code == 401


def test_eta_uses_median_menu_preparation_time(monkeypatch):
    monkeypatch.setattr(
        main,
        "dishes",
        [
            {"restaurant_id": "ETA-test", "prep_minutes": 5},
            {"restaurant_id": "ETA-test", "prep_minutes": 15},
            {"restaurant_id": "ETA-test", "prep_minutes": 60}
        ]
    )

    eta = main.calculate_eta(
        {"id": "ETA-test", "lat": 0, "lng": 0},
        0,
        0
    )

    assert eta == 15


def test_checkout_enforces_budget_at_preview_and_placement(
    isolated_database, client
):
    dish = safe_open_dish()
    dish_price = dish["price"]
    preview_user = create_user(
        "over-budget-preview@example.test",
        budget=dish_price
    )
    carts[preview_user] = {dish["id"]: 2}

    preview = client.post(
        "/api/orders/preview",
        headers=token_headers(preview_user)
    )
    assert preview.status_code == 400
    assert "exceeds your" in preview.json()["detail"]

    place_user = create_user(
        "budget-change@example.test",
        budget=dish_price
    )
    carts[place_user] = {dish["id"]: 1}
    headers = token_headers(place_user)
    preview = client.post("/api/orders/preview", headers=headers)
    assert preview.status_code == 200

    with auth.get_db() as connection:
        connection.execute(
            "UPDATE users SET budget = ? WHERE id = ?",
            (dish_price - 1, place_user)
        )

    placement = client.post(
        "/api/orders/place",
        json={"confirmation_id": preview.json()["confirmation_id"]},
        headers=headers
    )
    assert placement.status_code == 400
    assert "exceeds your" in placement.json()["detail"]

    with auth.get_db() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM orders WHERE user_id = ?",
            (place_user,)
        ).fetchone()[0] == 0

    successful_user = create_user(
        "within-budget@example.test",
        budget=dish_price
    )
    carts[successful_user] = {dish["id"]: 1}
    successful_headers = token_headers(successful_user)
    preview = client.post(
        "/api/orders/preview",
        headers=successful_headers
    )
    assert preview.status_code == 200

    placement = client.post(
        "/api/orders/place",
        json={"confirmation_id": preview.json()["confirmation_id"]},
        headers=successful_headers
    )
    assert placement.status_code == 200
    assert placement.json()["status"] == "PLACED"
    assert client.get(
        "/api/cart",
        headers=successful_headers
    ).json()["cart"] == {}

    with auth.get_db() as connection:
        saved_order = connection.execute(
            "SELECT status, total FROM orders WHERE order_id = ?",
            (placement.json()["order_id"],)
        ).fetchone()
    assert saved_order["status"] == "PLACED"
    assert saved_order["total"] == dish_price


def test_checkout_revalidates_allergens_and_closed_restaurants(
    isolated_database, client
):
    allergen_dish = next(
        dish for dish in order_dishes
        if dish["veg_type"] == "veg" and dish.get("allergens")
    )
    allergen_user = create_user(
        "allergen-check@example.test",
        budget=allergen_dish["price"]
    )
    allergen_headers = token_headers(allergen_user)
    assert client.post(
        "/api/cart/add",
        json={"dish_id": allergen_dish["id"]},
        headers=allergen_headers
    ).status_code == 200

    restricted_allergen = allergen_dish["allergens"][0].lower()
    with auth.get_db() as connection:
        connection.execute(
            "UPDATE users SET allergens = ? WHERE id = ?",
            (restricted_allergen, allergen_user)
        )

    assert client.post(
        "/api/orders/preview",
        headers=allergen_headers
    ).status_code == 400

    with auth.get_db() as connection:
        connection.execute(
            "UPDATE users SET allergens = '' WHERE id = ?",
            (allergen_user,)
        )

    preview = client.post(
        "/api/orders/preview",
        headers=allergen_headers
    )
    assert preview.status_code == 200

    with auth.get_db() as connection:
        connection.execute(
            "UPDATE users SET allergens = ? WHERE id = ?",
            (restricted_allergen, allergen_user)
        )

    placement = client.post(
        "/api/orders/place",
        json={"confirmation_id": preview.json()["confirmation_id"]},
        headers=allergen_headers
    )
    assert placement.status_code == 400

    closed_dish = next(
        dish for dish in order_dishes
        if restaurant_lookup[dish["restaurant_id"]].get("is_open") is False
        and not dish.get("allergens")
        and dish["veg_type"] == "veg"
    )
    closed_user = create_user(
        "closed-restaurant@example.test",
        budget=closed_dish["price"]
    )
    closed_headers = token_headers(closed_user)
    carts[closed_user] = {closed_dish["id"]: 1}

    preview = client.post(
        "/api/orders/preview",
        headers=closed_headers
    )
    assert preview.status_code == 200
    placement = client.post(
        "/api/orders/place",
        json={"confirmation_id": preview.json()["confirmation_id"]},
        headers=closed_headers
    )
    assert placement.status_code == 400
    assert "closed" in placement.json()["detail"].lower()


def test_lifecycle_transitions_persist_sequentially_and_tracking_is_read_only(
    isolated_database, client
):
    user_id = create_user("lifecycle@example.test")
    headers = token_headers(user_id)
    other_headers = token_headers(
        create_user("other-lifecycle@example.test")
    )
    order_id = "isolated-lifecycle-order"

    with auth.get_db() as connection:
        connection.execute(
            """
            INSERT INTO orders
                (order_id, user_id, total, items, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                order_id,
                user_id,
                100,
                "[]",
                "PLACED",
                datetime.now(timezone.utc).isoformat()
            )
        )

    assert client.post(
        f"/api/orders/{order_id}/advance",
        headers=other_headers
    ).status_code == 404

    for _ in range(2):
        tracked = client.get(
            f"/api/orders/{order_id}",
            headers=headers
        )
        assert tracked.status_code == 200
        assert tracked.json()["status"] == "PLACED"

    transitions = [
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED"
    ]
    for expected_status in transitions:
        advanced = client.post(
            f"/api/orders/{order_id}/advance",
            headers=headers
        )
        assert advanced.status_code == 200
        assert advanced.json()["order"]["status"] == expected_status

        with auth.get_db() as connection:
            saved_status = connection.execute(
                "SELECT status FROM orders WHERE order_id = ?",
                (order_id,)
            ).fetchone()["status"]
        assert saved_status == expected_status

        tracked = client.get(
            f"/api/orders/{order_id}",
            headers=headers
        )
        assert tracked.status_code == 200
        assert tracked.json()["status"] == expected_status

        history = client.get("/api/orders", headers=headers)
        assert history.status_code == 200
        assert next(
            order for order in history.json()
            if order["order_id"] == order_id
        )["status"] == expected_status

    already_delivered = client.post(
        f"/api/orders/{order_id}/advance",
        headers=headers
    )
    assert already_delivered.status_code == 200
    assert already_delivered.json()["order"]["status"] == "DELIVERED"

    with auth.get_db() as connection:
        connection.execute(
            "UPDATE orders SET status = ? WHERE order_id = ?",
            ("UNKNOWN", order_id)
        )

    invalid_transition = client.post(
        f"/api/orders/{order_id}/advance",
        headers=headers
    )
    assert invalid_transition.status_code == 409

    with auth.get_db() as connection:
        assert connection.execute(
            "SELECT status FROM orders WHERE order_id = ?",
            (order_id,)
        ).fetchone()["status"] == "UNKNOWN"


def test_cancelled_orders_cannot_advance(isolated_database, client):
    user_id = create_user("cancelled-lifecycle@example.test")
    headers = token_headers(user_id)
    order_id = "isolated-cancelled-lifecycle-order"

    with auth.get_db() as connection:
        connection.execute(
            """
            INSERT INTO orders
                (order_id, user_id, total, items, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                order_id,
                user_id,
                100,
                "[]",
                "CANCELLED",
                datetime.now(timezone.utc).isoformat()
            )
        )

    response = client.post(
        f"/api/orders/{order_id}/advance",
        headers=headers
    )
    assert response.status_code == 400

    with auth.get_db() as connection:
        saved_status = connection.execute(
            "SELECT status FROM orders WHERE order_id = ?",
            (order_id,)
        ).fetchone()["status"]
    assert saved_status == "CANCELLED"
