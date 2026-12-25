from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from sqlalchemy import text

from app.db import engine
from app import order_events, transport

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.identity import Allergen, Diet, Failure, router

@asynccontextmanager
async def lifespan(app: FastAPI):
    db = engine()
    app.state.db = db
    app.state.order_bus = order_events.OrderBus(db)
    try:
        async with transport.runtime(app):
            yield
    finally:
        app.state.order_bus.close()
        db.dispose()


app = FastAPI(title="Twiggy Genie", lifespan=lifespan)


app.include_router(router)
transport.install(app)


@app.exception_handler(Failure)
async def failure(request, exc):
    return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, exc.status)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    if any(error["type"] == "json_invalid" for error in exc.errors()):
        return await failure(request, Failure(400, "INVALID_JSON", "Expected JSON."))
    return await failure(request, Failure(422, "INVALID_PROFILE", "Check the submitted fields."))


@app.exception_handler(SQLAlchemyError)
async def unavailable(request, exc):
    return await failure(request, Failure(503, "UNAVAILABLE", "Database unavailable."))

@app.get("/api/health")
@app.head("/api/health", include_in_schema=False)
async def liveness():
    """Respond without a database, authentication provider or model call."""
    return JSONResponse({"status": "ok"}, headers={"Cache-Control": "no-store"})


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

from app import web

web.install(app)
