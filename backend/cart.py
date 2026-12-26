
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field

from backend.auth import get_logged_in_user, get_db

router = APIRouter()

# Temporary cart storage for each user
carts = {}

# Load dishes
DATA_DIR = Path(__file__).parent.parent / "twiggy_genie_v1"

with open(DATA_DIR / "dishes.json", "r", encoding="utf-8") as file:
    dishes = json.load(file)

dish_lookup = {
    dish["id"]: dish for dish in dishes
}


class CartItem(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, gt=0)


class CartQuantity(BaseModel):
    quantity: int = Field(gt=0)


# Get the user's food preferences
def get_user_preferences(user_id):

    with get_db() as connection:
        user = connection.execute("""
            SELECT diet, allergens
            FROM users
            WHERE id = ?
        """, (user_id,)).fetchone()

    if not user:
        raise HTTPException(
            status_code=404,
            detail="User profile not found"
        )

    diet = (user["diet"] or "veg").lower()

    allergens = {
        item.strip().lower()
        for item in (user["allergens"] or "").split(",")
        if item.strip()
    }

    return diet, allergens


def check_dish_for_user(dish, user_id):
    diet, user_allergens = get_user_preferences(user_id)
    check_food_safety(dish, diet, user_allergens)


# Check diet and allergen restrictions
def check_food_safety(dish, diet, user_allergens):

    dish_type = dish["veg_type"].lower()
    dish_allergens = {
        item.lower() for item in dish.get("allergens", [])
    }

    # Vegetarian restriction
    if diet == "veg" and dish_type != "veg":
        raise HTTPException(
            status_code=400,
            detail="This dish does not match your vegetarian preference."
        )

    # Jain restriction
    if diet == "jain" and not dish.get("jain_friendly", False):
        raise HTTPException(
            status_code=400,
            detail="This dish is not Jain-friendly."
        )

    # Eggetarian restriction
    if diet == "eggetarian" and dish_type not in ["veg", "egg"]:
        raise HTTPException(
            status_code=400,
            detail="This dish does not match your eggetarian preference."
        )

    # Allergen restriction
    matching_allergens = user_allergens.intersection(dish_allergens)

    if matching_allergens:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Dish contains your restricted allergens.",
                "allergens": sorted(matching_allergens)
            }
        )


# Add item to cart
@router.post("/api/cart/add")
def add_to_cart(
    item: CartItem,
    user_id: int = Depends(get_logged_in_user)
):

    dish = dish_lookup.get(item.dish_id)

    if not dish:
        raise HTTPException(
            status_code=404,
            detail="Dish not found"
        )

    check_dish_for_user(dish, user_id)

    user_cart = carts.setdefault(user_id, {})

    user_cart[item.dish_id] = (
        user_cart.get(item.dish_id, 0) + item.quantity
    )

    return {
        "message": "Item added successfully",
        "user_id": user_id,
        "cart": user_cart
    }


# View cart
@router.get("/api/cart")
def view_cart(
    user_id: int = Depends(get_logged_in_user)
):

    return {
        "user_id": user_id,
        "cart": carts.get(user_id, {})
    }


@router.put("/api/cart/{dish_id}")
def update_cart_quantity(
    dish_id: str,
    item: CartQuantity,
    user_id: int = Depends(get_logged_in_user)
):
    user_cart = carts.get(user_id, {})

    if dish_id not in user_cart:
        raise HTTPException(
            status_code=404,
            detail="Cart item not found"
        )

    dish = dish_lookup.get(dish_id)
    if not dish:
        raise HTTPException(
            status_code=404,
            detail="Dish not found"
        )

    check_dish_for_user(dish, user_id)
    user_cart[dish_id] = item.quantity

    return {
        "message": "Cart quantity updated successfully",
        "user_id": user_id,
        "cart": user_cart
    }


@router.delete("/api/cart/{dish_id}")
def remove_from_cart(
    dish_id: str,
    user_id: int = Depends(get_logged_in_user)
):
    user_cart = carts.get(user_id, {})

    if dish_id not in user_cart:
        raise HTTPException(
            status_code=404,
            detail="Cart item not found"
        )

    del user_cart[dish_id]

    return {
        "message": "Item removed successfully",
        "user_id": user_id,
        "cart": user_cart
    }
