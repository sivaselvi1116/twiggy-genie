
import json
import math
import os
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from backend.cart import router as cart_router
from backend.genie import router as genie_agent_router
from backend.orders import router as orders_router
from backend.auth import (
    get_db,
    get_optional_logged_in_user,
    router as auth_router
)

DEFAULT_CORS_ALLOWED_ORIGINS = (
    "http://127.0.0.1:5500",
    "http://localhost:5500"
)


def _get_cors_allowed_origins() -> list[str]:
    configured_origins = os.environ.get("TWIGGY_CORS_ALLOWED_ORIGINS")
    if configured_origins is None:
        return list(DEFAULT_CORS_ALLOWED_ORIGINS)

    allowed_origins = []
    for configured_origin in configured_origins.split(","):
        origin = configured_origin.strip()
        if not origin:
            continue

        try:
            parsed = urlsplit(origin)
            hostname = parsed.hostname
            port = parsed.port
        except ValueError as exc:
            raise RuntimeError(
                "TWIGGY_CORS_ALLOWED_ORIGINS contains an invalid origin"
            ) from exc

        if (
            "*" in origin
            or parsed.scheme.lower() not in {"http", "https"}
            or not hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise RuntimeError(
                "TWIGGY_CORS_ALLOWED_ORIGINS must contain exact HTTP(S) origins"
            )

        scheme = parsed.scheme.lower()
        hostname = hostname.lower()
        if ":" in hostname:
            hostname = f"[{hostname}]"
        if port == (80 if scheme == "http" else 443):
            port = None
        normalized_origin = (
            f"{scheme}://{hostname}"
            if port is None
            else f"{scheme}://{hostname}:{port}"
        )
        if normalized_origin not in allowed_origins:
            allowed_origins.append(normalized_origin)

    return allowed_origins


CORS_ALLOWED_ORIGINS = _get_cors_allowed_origins()

app = FastAPI(
    title="Twiggy Genie API",
    description="AI-powered food ordering platform",
    version="1.0.0"
)

app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(auth_router)
app.include_router(genie_agent_router)


app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"]
)


# Load dataset
DATA_DIR = Path(__file__).parent.parent / "twiggy_genie_v1"


def load_json(filename):
    file_path = DATA_DIR / filename

    with open(file_path, "r", encoding="utf-8") as file:
        return json.load(file)


restaurants = load_json("restaurants.json")
dishes = load_json("dishes.json")


# Approximate city-centre coordinates.
# These are fallback locations, not the user's exact delivery address.
CITY_COORDINATES = {
    "chennai": (13.0827, 80.2707),
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "pune": (18.5204, 73.8567)
}


# Calculate distance using latitude and longitude
def calculate_distance(lat1, lon1, lat2, lon2):
    earth_radius = 6371

    lat1 = math.radians(float(lat1))
    lon1 = math.radians(float(lon1))
    lat2 = math.radians(float(lat2))
    lon2 = math.radians(float(lon2))

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2)
        * math.sin(dlon / 2) ** 2
    )

    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    return earth_radius * c


# Estimate delivery time
def calculate_eta(restaurant, delivery_lat, delivery_lng):
    restaurant_lat = restaurant.get("lat")
    restaurant_lng = restaurant.get("lng")

    if restaurant_lat is None or restaurant_lng is None:
        return None

    distance = calculate_distance(
        restaurant_lat,
        restaurant_lng,
        delivery_lat,
        delivery_lng
    )

    # Estimated road travel time:
    # Straight-line distance is multiplied by 1.3
    # to approximate road distance.
    road_distance = distance * 1.3

    # Assumed average delivery speed: 25 km/hour
    travel_minutes = (road_distance / 25) * 60

    restaurant_dishes = [
        dish for dish in dishes
        if dish.get("restaurant_id") == restaurant["id"]
    ]

    if not restaurant_dishes:
        return None

    # Median menu preparation time is a representative estimate.
    preparation_minutes = median(
        int(dish.get("prep_minutes", 0))
        for dish in restaurant_dishes
    )

    total_eta = preparation_minutes + travel_minutes

    return round(total_eta)


@app.get("/")
def home():
    return {
        "message": "Welcome to Twiggy Genie!",
        "status": "Running"
    }


@app.get("/health")
def health():
    return {
        "status": "healthy",
        "application": "Twiggy Genie"
    }


# Search restaurants with filters and ETA
@app.get("/api/restaurants")
def get_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    open_only: bool = False,
    veg_only: bool = False,
    max_price_band: int | None = None,
    max_eta_minutes: int | None = None,
    delivery_lat: float | None = None,
    delivery_lng: float | None = None,
    user_id: int | None = Depends(get_optional_logged_in_user)
):
    if max_eta_minutes is not None and max_eta_minutes <= 0:
        raise HTTPException(
            status_code=422,
            detail="max_eta_minutes must be greater than zero"
        )

    has_latitude = delivery_lat is not None
    has_longitude = delivery_lng is not None
    if has_latitude != has_longitude:
        raise HTTPException(
            status_code=422,
            detail="Provide both delivery_lat and delivery_lng"
        )

    if has_latitude and (
        not math.isfinite(delivery_lat)
        or not math.isfinite(delivery_lng)
        or not -90 <= delivery_lat <= 90
        or not -180 <= delivery_lng <= 180
    ):
        raise HTTPException(
            status_code=422,
            detail="Delivery coordinates are outside valid ranges"
        )

    user_budget = None
    user_city = None
    if user_id is not None:
        with get_db() as connection:
            profile = connection.execute(
                """
                SELECT city, COALESCE(budget, 500) AS budget
                FROM users
                WHERE id = ?
                """,
                (user_id,)
            ).fetchone()

        if not profile:
            raise HTTPException(status_code=404, detail="User profile not found")

        user_budget = profile["budget"]
        user_city = profile["city"]

    results = restaurants

    if user_budget is not None:
        affordable_restaurants = {
            dish["restaurant_id"]
            for dish in dishes
            if dish.get("price") is not None and dish["price"] <= user_budget
        }
        results = [
            restaurant for restaurant in results
            if restaurant["id"] in affordable_restaurants
        ]

    # Filter by city
    if city:
        results = [
            r for r in results
            if r.get("city", "").lower() == city.lower()
        ]

    # Filter by cuisine
    if cuisine:
        results = [
            r for r in results
            if cuisine.lower() in r.get("cuisine", "").lower()
        ]

    # Filter by minimum rating
    if min_rating is not None:
        results = [
            r for r in results
            if float(r.get("rating", 0)) >= min_rating
        ]

    # Filter open restaurants
    if open_only:
        results = [
            r for r in results
            if r.get("is_open") is True
        ]

    # Filter restaurants having vegetarian dishes
    if veg_only:
        veg_restaurant_ids = {
            dish["restaurant_id"]
            for dish in dishes
            if dish.get("veg_type", "").lower() == "veg"
        }

        results = [
            r for r in results
            if r["id"] in veg_restaurant_ids
        ]

    # Filter by maximum price band
    if max_price_band is not None:
        results = [
            r for r in results
            if int(r.get("price_band", 0)) <= max_price_band
        ]

    eta_requested = (
        max_eta_minutes is not None
        or has_latitude
    )
    target_coordinates = None
    if eta_requested:
        if has_latitude:
            target_coordinates = (delivery_lat, delivery_lng)
        else:
            target_city = city.strip() if city else user_city
            target_coordinates = (
                CITY_COORDINATES.get(target_city.strip().lower())
                if target_city
                else None
            )

        if target_coordinates is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    "Provide delivery coordinates, a supported city, "
                    "or a profile city to calculate ETA"
                )
            )

    eta_results = []

    for restaurant in results:
        restaurant_copy = {
            key: value
            for key, value in restaurant.items()
            if key != "description"
        }

        if eta_requested:
            target_lat, target_lng = target_coordinates
            eta = calculate_eta(
                restaurant,
                target_lat,
                target_lng
            )

            if eta is None:
                continue

            restaurant_copy["estimated_eta_minutes"] = eta

            if max_eta_minutes is not None and eta > max_eta_minutes:
                continue

        eta_results.append(restaurant_copy)

    return {
        "count": len(eta_results),
        "restaurants": eta_results
    }


# Get restaurant details
@app.get("/api/restaurants/{restaurant_id}")
def get_restaurant(restaurant_id: str):
    for restaurant in restaurants:
        if restaurant["id"] == restaurant_id:
            return {
                key: value
                for key, value in restaurant.items()
                if key != "description"
            }

    raise HTTPException(
        status_code=404,
        detail="Restaurant not found"
    )


# Get restaurant menu
@app.get("/api/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str):
    for restaurant in restaurants:
        if restaurant["id"] == restaurant_id:
            return [
                dish for dish in dishes
                if dish["restaurant_id"] == restaurant_id
            ]

    raise HTTPException(
        status_code=404,
        detail="Restaurant not found"
    )
