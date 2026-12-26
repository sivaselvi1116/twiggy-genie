

import json
import uuid
from pathlib import Path
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel

from backend.cart import carts
from backend.auth import get_logged_in_user, get_db

router = APIRouter()

DATA_DIR = Path(__file__).parent.parent / "twiggy_genie_v1"

with open(DATA_DIR / "dishes.json", "r", encoding="utf-8") as file:
    dishes = json.load(file)

with open(DATA_DIR / "restaurants.json", "r", encoding="utf-8") as file:
    restaurants = json.load(file)

# Checkout confirmations remain temporary.
confirmations = {}

ORDER_LIFECYCLE = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED"
)

dish_lookup = {dish["id"]: dish for dish in dishes}
restaurant_lookup = {
    restaurant["id"]: restaurant for restaurant in restaurants
}


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


def get_user_preferences(user_id):
    with get_db() as connection:
        user = connection.execute(
            """
            SELECT diet, allergens, COALESCE(budget, 500) AS budget
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

    if not user:
        raise HTTPException(status_code=404, detail="User profile not found")

    diet = (user["diet"] or "veg").lower()
    allergens = {
        item.strip().lower()
        for item in (user["allergens"] or "").split(",")
        if item.strip()
    }

    return diet, allergens, user["budget"]


def check_food_safety(dish, diet, user_allergens):
    dish_type = dish["veg_type"].lower()
    dish_allergens = {
        item.lower() for item in dish.get("allergens", [])
    }

    if diet == "veg" and dish_type != "veg":
        raise HTTPException(
            status_code=400,
            detail="This dish does not match your vegetarian preference."
        )

    if diet == "jain" and not dish.get("jain_friendly", False):
        raise HTTPException(
            status_code=400,
            detail="This dish is not Jain-friendly."
        )

    if diet == "eggetarian" and dish_type not in ["veg", "egg"]:
        raise HTTPException(
            status_code=400,
            detail="This dish does not match your eggetarian preference."
        )

    matching_allergens = user_allergens.intersection(dish_allergens)

    if matching_allergens:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Dish contains your restricted allergens.",
                "allergens": sorted(matching_allergens)
            }
        )


def get_order_for_user(order_id, user_id):
    with get_db() as connection:
        row = connection.execute(
            """
            SELECT order_id, user_id, total, items, status, created_at
            FROM orders
            WHERE order_id = ? AND user_id = ?
            """,
            (order_id, user_id)
        ).fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="Order not found")

    return {
        "order_id": row["order_id"],
        "user_id": row["user_id"],
        "total": row["total"],
        "items": json.loads(row["items"]),
        "status": row["status"],
        "created_at": row["created_at"]
    }


@router.post("/api/orders/preview")
def preview_order(
    user_id: int = Depends(get_logged_in_user)
):
    user_cart = carts.get(user_id, {})

    if not user_cart:
        raise HTTPException(status_code=400, detail="Cart is empty")

    diet, user_allergens, budget = get_user_preferences(user_id)

    items = []
    total = 0

    for dish_id, quantity in user_cart.items():
        dish = dish_lookup.get(dish_id)

        if not dish:
            raise HTTPException(
                status_code=404,
                detail=f"Dish {dish_id} not found"
            )

        check_food_safety(dish, diet, user_allergens)

        subtotal = dish["price"] * quantity
        total += subtotal

        items.append({
            "dish_id": dish_id,
            "name": dish["name"],
            "quantity": quantity,
            "subtotal": subtotal
        })

    if total > budget:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Order total ₹{total:.2f} exceeds your "
                f"₹{budget} budget."
            )
        )

    confirmation_id = str(uuid.uuid4())

    confirmations[confirmation_id] = {
        "user_id": user_id,
        "expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
        "total": total,
        "items": items
    }

    requires_extra_confirmation = total > 2000

    return {
        "confirmation_id": confirmation_id,
        "items": items,
        "total": total,
        "requires_extra_confirmation": requires_extra_confirmation,
        "message": (
            "Your order exceeds ₹2,000. Please provide additional confirmation."
            if requires_extra_confirmation
            else "Please confirm before placing your order."
        )
    }


@router.post("/api/orders/place")
def place_order(
    request: PlaceOrderRequest,
    user_id: int = Depends(get_logged_in_user)
):
    confirmation = confirmations.get(request.confirmation_id)

    if not confirmation or confirmation["user_id"] != user_id:
        raise HTTPException(
            status_code=400,
            detail="Invalid confirmation"
        )

    if datetime.now(timezone.utc) > confirmation["expires_at"]:
        del confirmations[request.confirmation_id]
        raise HTTPException(
            status_code=400,
            detail="Confirmation expired"
        )

    diet, user_allergens, budget = get_user_preferences(user_id)

    if confirmation["total"] > budget:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Order total ₹{confirmation['total']:.2f} exceeds your "
                f"₹{budget} budget."
            )
        )

    if confirmation["total"] > 2000 and not request.confirm_high_value:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Order exceeds ₹2,000.",
                "requires_extra_confirmation": True,
                "instruction": "Please confirm that you want to place this high-value order."
            }
        )

    for item in confirmation["items"]:
        dish = dish_lookup.get(item["dish_id"])

        if not dish:
            raise HTTPException(
                status_code=404,
                detail=f"Dish {item['dish_id']} not found"
            )

        check_food_safety(dish, diet, user_allergens)

        restaurant = restaurant_lookup.get(dish["restaurant_id"])

        if not restaurant or restaurant.get("is_open") is not True:
            raise HTTPException(
                status_code=400,
                detail="Restaurant is closed and cannot accept orders"
            )

    order_id = str(uuid.uuid4())
    created_at = datetime.now(timezone.utc).isoformat()

    order = {
        "order_id": order_id,
        "user_id": user_id,
        "total": confirmation["total"],
        "items": confirmation["items"],
        "status": "PLACED",
        "created_at": created_at
    }

    # Save the order permanently in SQLite.
    with get_db() as connection:
        connection.execute(
            """
            INSERT INTO orders
            (order_id, user_id, total, items, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                order["order_id"],
                order["user_id"],
                order["total"],
                json.dumps(order["items"]),
                order["status"],
                order["created_at"]
            )
        )

    del confirmations[request.confirmation_id]
    carts[user_id] = {}

    return order


@router.get("/api/orders/{order_id}")
def track_order(
    order_id: str,
    user_id: int = Depends(get_logged_in_user)
):
    return get_order_for_user(order_id, user_id)


@router.get("/api/orders")
def list_orders(
    user_id: int = Depends(get_logged_in_user)
):
    with get_db() as connection:
        rows = connection.execute(
            """
            SELECT order_id, total, status, created_at
            FROM orders
            WHERE user_id = ?
            ORDER BY created_at DESC
            """,
            (user_id,)
        ).fetchall()

    return [dict(row) for row in rows]


@router.post("/api/orders/{order_id}/advance")
def advance_order_status(
    order_id: str,
    user_id: int = Depends(get_logged_in_user)
):
    order = get_order_for_user(order_id, user_id)

    if order["status"] == "CANCELLED":
        raise HTTPException(
            status_code=400,
            detail="Cancelled orders cannot be advanced"
        )

    try:
        current_index = ORDER_LIFECYCLE.index(order["status"])
    except ValueError:
        raise HTTPException(
            status_code=409,
            detail="Order has an invalid status and cannot be advanced"
        ) from None

    if current_index == len(ORDER_LIFECYCLE) - 1:
        return {
            "message": "Order already delivered",
            "order": order
        }

    new_status = ORDER_LIFECYCLE[current_index + 1]

    with get_db() as connection:
        connection.execute(
            """
            UPDATE orders SET status = ?
            WHERE order_id = ? AND user_id = ? AND status = ?
            """,
            (new_status, order_id, user_id, order["status"])
        )

    updated_order = get_order_for_user(order_id, user_id)

    if updated_order["status"] != new_status:
        raise HTTPException(
            status_code=409,
            detail="Order status changed. Please try again."
        )

    return {
        "message": "Order status updated successfully",
        "order": updated_order
    }


@router.post("/api/orders/{order_id}/cancel")
def cancel_order(
    order_id: str,
    user_id: int = Depends(get_logged_in_user)
):
    order = get_order_for_user(order_id, user_id)

    if order["status"] in ["OUT_FOR_DELIVERY", "DELIVERED"]:
        raise HTTPException(
            status_code=400,
            detail="This order cannot be cancelled"
        )

    if order["status"] == "CANCELLED":
        return {
            "message": "Order is already cancelled",
            "order": order
        }

    with get_db() as connection:
        connection.execute(
            """
            UPDATE orders SET status = ?
            WHERE order_id = ? AND user_id = ? AND status = ?
            """,
            ("CANCELLED", order_id, user_id, order["status"])
        )

    updated_order = get_order_for_user(order_id, user_id)

    if updated_order["status"] != "CANCELLED":
        raise HTTPException(
            status_code=409,
            detail="Order status changed. Please try again."
        )

    return {
        "message": "Order cancelled successfully",
        "order": updated_order
    }
