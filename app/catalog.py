"""City-scoped catalog reads and shared dish policy for checkout."""

import hashlib
import json
from math import asin, ceil, cos, radians, sin, sqrt
from typing import get_args

from sqlalchemy import text

from app.identity import Allergen, Diet


def _travel(profile, row):
    lat, lng = profile.get("lat"), profile.get("lng")
    if lat is None or lng is None:
        lat, lng = row["city_lat"], row["city_lng"]
    a = sin(radians(lat - row["lat"]) / 2) ** 2
    a += cos(radians(lat)) * cos(radians(row["lat"])) * sin(radians(lng - row["lng"]) / 2) ** 2
    km = 2 * 6371 * asin(min(1, sqrt(a)))
    return ceil(km * 60 / 20)


def _rows(conn, profile, restaurant_id=None, ids=None):
    # Bound the read to one city (500 dishes), one menu or the exact cart.
    sql = """
        SELECT r.id AS restaurant_id, r.name AS restaurant_name, r.cuisine,
               r.rating::float AS restaurant_rating, r.is_open, r.lat, r.lng,
               c.city_lat, c.city_lng, d.id AS dish_id, d.name, d.price,
               d.prep_minutes, d.rating::float AS rating, d.spice_level, d.veg_type,
               d.jain_friendly, d.allergens
        FROM genie.restaurants r JOIN genie.dishes d ON d.restaurant_id=r.id
        CROSS JOIN (SELECT avg(lat) city_lat, avg(lng) city_lng
                    FROM genie.restaurants WHERE city=:city) c
        WHERE r.city=:city
    """
    params = {"city": profile["city"]}
    if restaurant_id:
        sql += " AND r.id=:rid"
        params["rid"] = restaurant_id
    if ids is not None:
        sql += " AND d.id=ANY(:ids) ORDER BY d.id FOR SHARE OF r,d"
        params["ids"] = ids
    return conn.execute(text(sql), params).mappings().all()


def _restrictions(profile, constraints, exclusions=()):
    diets = {profile["diet"], constraints.get("diet") or profile["diet"]}
    excluded = set(profile["allergens"]) | set(constraints.get("allergens") or []) | set(exclusions)
    if not diets.issubset(get_args(Diet)) or not excluded.issubset(get_args(Allergen)):
        raise ValueError("INVALID_RESTRICTION")
    return diets, excluded


def _conflict(row, diets, excluded, constraints):
    if row["allergens"] is None or not set(row["allergens"]).issubset(get_args(Allergen)):
        return "INVALID_RESTRICTION"
    if row["veg_type"] not in ("veg", "egg", "nonveg"):
        return "INVALID_RESTRICTION"
    if constraints.get("nonveg_only") and row["veg_type"] != "nonveg":
        return "DIET_CONFLICT"
    if ("jain" in diets and not row["jain_friendly"]
            or row["veg_type"] == "egg" and diets & {"veg", "jain"}
            or row["veg_type"] == "nonveg" and diets != {"nonveg"}):
        return "DIET_CONFLICT"
    if excluded.intersection(row["allergens"]) or "egg" in excluded and row["veg_type"] == "egg":
        return "ALLERGEN_CONFLICT"


def _dish(row, profile):
    travel = _travel(profile, row)
    dish = {k: row[k] for k in (
        "dish_id", "restaurant_id", "name", "price", "rating", "spice_level",
        "veg_type", "jain_friendly", "allergens", "prep_minutes",
    )}
    return dict(dish, travel_minutes=travel, eta_minutes=2 + travel + row["prep_minutes"])


def eligible_lines(conn, profile, quantities, constraints):
    diets, excluded = _restrictions(profile, constraints)
    if any(type(q) is not int or q <= 0 for q in quantities.values()):
        raise ValueError("INVALID_QUANTITY")
    rows = _rows(conn, profile, ids=list(quantities))
    if len(rows) != len(quantities):
        raise ValueError("DISH_UNAVAILABLE")
    if len({row["restaurant_id"] for row in rows}) > 1:
        raise ValueError("MULTIPLE_RESTAURANTS")
    lines = []
    for row in rows:
        if not row["is_open"]:
            raise ValueError("RESTAURANT_CLOSED")
        error = _conflict(row, diets, excluded, constraints)
        if error:
            raise ValueError(error)
        dish = _dish(row, profile)
        if constraints.get("max_price") is not None and dish["price"] > constraints["max_price"]:
            raise ValueError("PRICE_CONFLICT")
        if constraints.get("max_eta_minutes") is not None and dish["eta_minutes"] > constraints["max_eta_minutes"]:
            raise ValueError("ETA_CONFLICT")
        lines.append(dict(dish, quantity=quantities[row["dish_id"]]))
    total = sum(line["price"] * line["quantity"] for line in lines)
    if constraints.get("max_total") is not None and total > constraints["max_total"]:
        raise ValueError("TOTAL_CONFLICT")
    return lines


def _page(items, scope, cursor, limit):
    if limit is None:
        limit = 10
    if type(limit) is not int or not 1 <= limit <= 25:
        raise ValueError("INVALID_LIMIT")
    fingerprint = hashlib.sha256(json.dumps(scope, default=str, sort_keys=True).encode()).hexdigest()[:24]
    start = 0
    if cursor is not None:
        prefix, _, suffix = cursor.partition(".")
        if prefix != fingerprint or not suffix.isascii() or not suffix.isdecimal() or len(suffix) > 6:
            raise ValueError("INVALID_CURSOR")
        start = int(suffix)
    end = start + limit
    return items[start:end], f"{fingerprint}.{end}" if end < len(items) else None


def _rank(dish):
    return -dish["rating"], dish["dish_id"]


def _picks(dishes):
    remaining = dishes.copy()
    picks = []
    for reason, key in (("best", _rank), ("cheapest_remaining", lambda d: (d["price"], _rank(d))),
                        ("fastest_remaining", lambda d: (d["eta_minutes"], _rank(d)))):
        if not remaining:
            break
        winner = min(remaining, key=key)
        remaining.remove(winner)
        picks.append({"reason": reason, "dish": winner})
    return picks


def _browse(conn, profile, restaurant_id, *, query="", cuisine="", veg=None, max_price=None,
            min_rating=None, max_eta_minutes=None, exclusions=None, sort="best",
            cursor=None, limit=10, constraints=None):
    constraints = constraints or {}
    if constraints.get("max_price") is not None:
        max_price = min(constraints["max_price"], max_price or float("inf"))
    diets, excluded = _restrictions(profile, constraints, exclusions or [])
    rows = _rows(conn, profile, restaurant_id)
    if restaurant_id is not None and not rows:
        raise ValueError("RESTAURANT_UNAVAILABLE")
    query = (query or "").strip().casefold()
    cuisine = (cuisine or "").strip().casefold()
    restaurants = {}
    dishes = []
    relaxations = {}
    for row in rows:
        if not restaurant_id and not row["is_open"]:
            continue
        if _conflict(row, diets, excluded, constraints):
            continue
        if veg is not None and veg != (row["veg_type"] == "veg"):
            continue
        if cuisine and cuisine != row["cuisine"].casefold():
            continue
        if query and not any(query in row[k].casefold() for k in (
            "restaurant_name", "restaurant_id", "name", "dish_id", "cuisine"
        )):
            continue
        dish = _dish(row, profile)
        rating = row["rating"] if restaurant_id else row["restaurant_rating"]
        if min_rating is not None and rating < min_rating:
            continue
        limits = {"max_price": max_price, "max_eta_minutes": max_eta_minutes,
                  "max_total": constraints.get("max_total"), "budget": profile.get("budget")}
        if constraints.get("max_eta_minutes") is not None:
            limits["max_eta_minutes"] = min(constraints["max_eta_minutes"], max_eta_minutes or float("inf"))
        gaps = {}
        for key, cap in limits.items():
            value = dish["eta_minutes"] if key == "max_eta_minutes" else dish["price"]
            if cap is not None and value > cap:
                gaps[key] = value - cap
        if len(gaps) == 1:
            key, gap = next(iter(gaps.items()))
            relaxations[key] = min(relaxations.get(key, gap), gap)
        if gaps:
            continue
        dishes.append(dish)
        restaurants[row["restaurant_id"]] = {
            "restaurant_id": row["restaurant_id"], "name": row["restaurant_name"],
            "rating": row["restaurant_rating"], "cuisine": row["cuisine"],
            "is_open": row["is_open"], "dishes": [],
        }
    sort = sort or "best"
    if sort not in ("best", "eta", "price"):
        raise ValueError("INVALID_SORT")
    if sort == "best":
        dishes.sort(key=_rank)
    else:
        field = "eta_minutes" if sort == "eta" else "price"
        dishes.sort(key=lambda d: (d[field], _rank(d)))
    scope = (profile, restaurant_id, query, cuisine, veg, max_price, min_rating,
             max_eta_minutes, exclusions, sort, constraints)
    if dishes:
        relaxations = {}
    if restaurant_id:
        page, token = _page(dishes, scope, cursor, limit)
        return dict(restaurant_id=restaurant_id, is_open=rows[0]["is_open"], dishes=page,
                    next_cursor=token, relaxations=relaxations)
    grouped = {}
    for dish in dishes:
        rid = dish["restaurant_id"]
        grouped.setdefault(rid, restaurants[rid])["dishes"].append(dish)
    page, token = _page(list(grouped.values()), scope, cursor, limit)
    return dict(restaurants=page, next_cursor=token, picks=_picks(dishes) if not cursor else [],
                relaxations=relaxations)


def search(conn, profile, **filters):
    return _browse(conn, profile, None, **filters)


def menu(conn, profile, restaurant_id, **filters):
    if not restaurant_id:
        raise ValueError("RESTAURANT_UNAVAILABLE")
    return _browse(conn, profile, restaurant_id, **filters)
