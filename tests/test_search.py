import os

import pytest
from sqlalchemy import text

from app import catalog
from app.db import engine

PROFILE = dict(city="Bengaluru", lat=13.04221, lng=77.61355, diet="veg",
               allergens=["peanut"], budget=None)


@pytest.fixture
def conn(monkeypatch):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("requires seeded test PostgreSQL")
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    db = engine()
    try:
        with db.connect() as connection:
            yield connection
    finally:
        db.dispose()


def test_cart_uses_current_price_and_same_eta_as_menu(conn):
    dish = catalog.menu(conn, PROFILE, "R001", query="mysore", max_eta_minutes=12)["dishes"][0]
    assert dish["dish_id"] == "D0001"
    assert dish["eta_minutes"] == 12
    conn.execute(text("UPDATE genie.dishes SET price=345 WHERE id='D0001'"))
    line, = catalog.eligible_lines(conn, PROFILE, {"D0001": 2}, {})
    assert line["price"] == 345 and line["quantity"] == 2
    assert line["travel_minutes"] == 0 and line["eta_minutes"] == 12
    farther = dict(PROFILE, lat=13.05221)
    assert catalog.eligible_lines(conn, farther, {"D0001": 1}, {})[0]["travel_minutes"] == 4


@pytest.mark.parametrize("dish, constraints, error", [
    ("D0002", {"diet": "nonveg"}, "DIET_CONFLICT"),
    ("D0001", {"diet": "jain"}, "DIET_CONFLICT"),
    ("D0010", {}, "ALLERGEN_CONFLICT"),
    ("D0003", {"allergens": ["tree_nut"]}, "ALLERGEN_CONFLICT"),
    ("D0301", {}, "RESTAURANT_CLOSED"),
    ("D0026", {}, "DISH_UNAVAILABLE"),
    ("D9999", {}, "DISH_UNAVAILABLE"),
    ("D0001", {"max_eta_minutes": 11}, "ETA_CONFLICT"),
    ("D0001", {"max_total": 685}, "TOTAL_CONFLICT"),
])
def test_direct_ids_reapply_restrictions(conn, dish, constraints, error):
    with pytest.raises(ValueError, match=error):
        catalog.eligible_lines(conn, PROFILE, {dish: 2}, constraints)


def test_unknown_metadata_fails_closed(conn):
    conn.execute(text("UPDATE genie.dishes SET allergens=ARRAY['unknown'] WHERE id='D0001'"))
    assert not catalog.menu(conn, PROFILE, "R001", query="D0001")["dishes"]
    with pytest.raises(ValueError, match="INVALID_RESTRICTION"):
        catalog.eligible_lines(conn, PROFILE, {"D0001": 1}, {})


def test_search_ranks_unique_matches_and_paginates_restaurants(conn):
    result = catalog.search(conn, PROFILE, limit=2, sort="price")
    assert len(result["restaurants"]) == 2
    assert len({pick["dish"]["dish_id"] for pick in result["picks"]}) == 3
    page = catalog.search(conn, PROFILE, limit=2, sort="price", cursor=result["next_cursor"])
    first = {r["restaurant_id"] for r in result["restaurants"]}
    assert first.isdisjoint(r["restaurant_id"] for r in page["restaurants"])
    with pytest.raises(ValueError, match="INVALID_CURSOR"):
        catalog.search(conn, PROFILE, cursor=result["next_cursor"], sort="eta")


def test_search_preserves_allergens_and_omits_injections(conn):
    results = catalog.search(conn, PROFILE, query="R007", cuisine="desserts", veg=True)
    restaurant, = results["restaurants"]
    assert restaurant["restaurant_id"] == "R007" and "description" not in restaurant
    assert not catalog.search(conn, PROFILE, query="R007", exclusions=["dairy"])["restaurants"]
    assert not catalog.menu(conn, PROFILE, "R013")["is_open"]
    assert not catalog.search(conn, PROFILE, query="R013")["restaurants"]


def test_menu_filters_and_relaxations(conn):
    page = catalog.menu(conn, PROFILE, "R001", sort="price", limit=1, min_rating=4)
    assert page["dishes"][0]["dish_id"] == "D0007"
    page = catalog.menu(conn, PROFILE, "R001", query="D0001", max_price=330)
    assert page["dishes"] == [] and page["relaxations"] == {"max_price": 13}
    assert not catalog.menu(conn, PROFILE, "R001", query="D0002")["relaxations"]


@pytest.mark.parametrize("quantity", [0, -1, True, 1.5])
def test_direct_lines_reject_invalid_quantities(conn, quantity):
    with pytest.raises(ValueError, match="INVALID_QUANTITY"):
        catalog.eligible_lines(conn, PROFILE, {"D0001": quantity}, {})


def test_egg_is_distinct_from_veg_and_nonveg(conn):
    profile = dict(PROFILE, city="Delhi", diet="eggetarian", lat=None, lng=None)
    line, = catalog.eligible_lines(conn, profile, {"D0056": 1}, {})
    assert line["veg_type"] == "egg" and line["travel_minutes"] > 0
    with pytest.raises(ValueError, match="DIET_CONFLICT"):
        catalog.eligible_lines(conn, dict(profile, diet="veg"), {"D0056": 1}, {})
    allergic = dict(profile, diet="nonveg", allergens=["egg"])
    with pytest.raises(ValueError, match="ALLERGEN_CONFLICT"):
        catalog.eligible_lines(conn, allergic, {"D0056": 1}, {})


def test_rank_and_page_ties(conn):
    result = catalog.search(conn, PROFILE, query="R001")
    assert [p["dish"]["dish_id"] for p in result["picks"]] == ["D0011", "D0009", "D0003"]
    first = catalog.menu(conn, PROFILE, "R001", sort="eta", limit=1)
    second = catalog.menu(conn, PROFILE, "R001", sort="eta", limit=1, cursor=first["next_cursor"])
    assert first["dishes"][0]["dish_id"] == "D0003"
    assert second["dishes"][0]["dish_id"] == "D0001"
