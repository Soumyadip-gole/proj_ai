from contextlib import asynccontextmanager
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from sqlalchemy import text

from app.db import engine

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
Allergen = Literal["dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"]


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = engine()
    app.state.db = db
    try:
        yield
    finally:
        db.dispose()


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)


@app.get("/health")
def health(request: Request):
    with request.app.state.db.connect() as conn:
        counts = conn.execute(text("""
            SELECT (SELECT count(*) FROM genie.restaurants) AS restaurants,
                   (SELECT count(*) FROM genie.dishes) AS dishes
        """))
        return dict(counts.mappings().one())


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(
    request: Request,
    restaurant_id: str,
    diet: Diet = "nonveg",
    allergens: Annotated[list[Allergen] | None, Query()] = None,
):
    """Public browsing filters. Cart operations must additionally enforce the saved profile."""
    with request.app.state.db.connect() as conn:
        restaurant = (conn.execute(text("""
            SELECT id, name, city, cuisine, rating, is_open
            FROM genie.restaurants WHERE id = :rid
        """), {"rid": restaurant_id})).mappings().one_or_none()
        if restaurant is None:
            raise HTTPException(404, "Unknown restaurant")
        dishes = conn.execute(text("""
            SELECT id AS dish_id, name, price, rating, prep_minutes,
                   spice_level, veg_type, jain_friendly, allergens
            FROM genie.dishes
            WHERE restaurant_id = :rid
              AND (veg_type = 'veg' OR :diet = 'nonveg'
                   OR (:diet = 'eggetarian' AND veg_type = 'egg'))
              AND (:diet <> 'jain' OR jain_friendly)
              AND NOT (allergens && CAST(:excluded AS text[]))
            ORDER BY id
        """), {"rid": restaurant_id, "diet": diet, "excluded": allergens or []})
        return {"restaurant": dict(restaurant), "items": [dict(row) for row in dishes.mappings()]}
