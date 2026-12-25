"""Stateless Streamable HTTP boundary for the judge and Genie."""

import json
import os
import re
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from urllib.parse import urlsplit

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse

from sqlalchemy import text

from app.identity import Allergen, Diet, digest, resolve

Identifier = Annotated[str, Field(min_length=1, max_length=128)]
Amount = Annotated[int, Field(gt=0, le=2_147_483_647)]
Quantity = Annotated[int, Field(ge=1, le=20)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Constraints(Input):
    nonveg_only: Literal[True] | None = None
    diet: Diet | None = None
    allergens: list[Allergen] | None = Field(None, max_length=20)
    max_eta_minutes: Amount | None = None
    max_price: Amount | None = None
    max_total: Amount | None = None


class Search(Input):
    query: str = Field("", max_length=200)
    cuisine: str = Field("", max_length=100)
    veg: bool | None = None
    max_price: Amount | None = None
    min_rating: float | None = Field(None, ge=0, le=5)
    max_eta_minutes: Amount | None = None
    exclusions: list[Allergen] = Field(default_factory=list, max_length=20)
    sort: Literal["best", "price", "eta"] = "best"
    cursor: Identifier | None = None
    limit: int = Field(10, ge=1, le=25)
    constraints: Constraints | None = None


class Menu(Search):
    restaurant_id: Identifier


class Selection(Input):
    dish_id: Identifier
    quantity: Quantity


class Add(Selection):
    quantity: Quantity = 1
    request_id: Identifier | None = None
    constraints: Constraints | None = None


class Update(Input):
    cart_version: int = Field(ge=0)
    items: list[Selection] = Field(max_length=25)
    constraints: Constraints | None = None


class PreviewRequest(Input):
    budget_review_id: Identifier | None = None


class Confirm(Input):
    confirmation_id: Identifier
    extra_confirmation_id: Identifier | None = None


class OrderId(Input):
    order_id: Identifier


class Edit(OrderId, PreviewRequest):
    order_version: int = Field(ge=1)
    lines: list[Selection] = Field(min_length=1, max_length=25)


class Dish(BaseModel):
    dish_id: str
    restaurant_id: str
    name: str
    price: int
    rating: float
    spice_level: int
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    allergens: list[Allergen]
    prep_minutes: int
    travel_minutes: int
    eta_minutes: int


class Restaurant(BaseModel):
    restaurant_id: str
    name: str
    cuisine: str
    rating: float
    is_open: bool
    dishes: list[Dish]


class Pick(BaseModel):
    reason: Literal["best", "cheapest_remaining", "fastest_remaining"]
    dish: Dish


class Page(BaseModel):
    next_cursor: str | None
    relaxations: dict[str, int]


class Results(Page):
    restaurants: list[Restaurant]
    picks: list[Pick]


class MenuPage(Page):
    restaurant_id: str
    is_open: bool
    dishes: list[Dish]


class Line(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int


class Cart(BaseModel):
    blocked: str | None = None
    version: int
    restaurant_id: str | None
    items: list[Line]
    total: int
    eta_minutes: int


class Order(Cart):
    order_id: str
    restaurant_id: str
    placed_at: str
    estimated_delivery_at: str
    status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]
    edit_until: str
    can_edit: bool
    can_cancel: bool


class Preview(BaseModel):
    confirmation_id: str
    total: int
    lines: list[Line]
    eta_minutes: int
    expires_at: str
    requires_second_confirmation: bool
    address: str


class EditPreview(Preview):
    difference: int
    previous_total: int
    previous_lines: list[Line]


class BudgetReview(BaseModel):
    code: Literal["BUDGET_REVIEW"]
    budget_review_id: str
    total: int
    budget: int


class SecondConfirmation(BaseModel):
    code: Literal["SECOND_CONFIRMATION_REQUIRED"]
    extra_confirmation_id: str
    total: int


TOOLS = {
    "search_restaurants": (Search, Results, "Find open restaurants and eligible dishes in your city."),
    "get_menu": (Menu, MenuPage, "Read a restaurant's eligible dishes and open status."),
    "add_to_cart": (Add, Cart, "Add a dish. Reuse request_id only for an identical retry."),
    "view_cart": (Input, Cart, "View the current cart, prices in INR and delivery ETA."),
    "update_cart": (Update, Cart, "Replace all cart quantities atomically. Use [] to clear."),
    "preview_order": (PreviewRequest, Preview | BudgetReview,
                      "Quote the cart. Ask before accepting a budget review. Show the quote for approval."),
    "place_order": (Confirm, Order | SecondConfirmation,
                    "Place only after approval. Ask again on SECOND_CONFIRMATION_REQUIRED."),
    "track_order": (OrderId, Order, "Check status, delivery time and remaining edit options."),
    "cancel_order": (OrderId, Order, "Cancel a placed order at the user's request."),
    "preview_order_edit": (Edit, EditPreview | BudgetReview, "Quote a same-restaurant change for approval."),
    "confirm_order_edit": (Confirm, Order | SecondConfirmation,
                           "Apply an approved edit. Ask again on SECOND_CONFIRMATION_REQUIRED."),
}


def error(code):
    payload = {"code": code, "message": code.replace("_", " ").capitalize()}
    return types.CallToolResult(
        isError=True, structuredContent=payload,
        content=[types.TextContent(type="text", text=json.dumps(payload))],
    )


def execute(db, owner, name, arguments, output):
    from app.commerce import call

    with db.begin() as conn:
        result = call(conn, owner, name, **arguments)
        # Validate before commit. Only fields explicitly published in the schema leave the service.
        return output.dump_python(output.validate_python(result, strict=True), mode="json")


def create_server(db):
    server = Server("Twiggy Genie")
    outputs = {name: TypeAdapter(result) for name, (_, result, _) in TOOLS.items()}
    tools = [
        types.Tool(name=name, description=description, inputSchema=params.model_json_schema(),
                   outputSchema={"type": "object", **outputs[name].json_schema()})
        for name, (params, _, description) in TOOLS.items()
    ]

    @server.list_tools()
    async def list_tools():
        return tools

    @server.call_tool(validate_input=False)
    async def invoke(name, arguments):
        if name not in TOOLS:
            return error("UNKNOWN_TOOL")
        try:
            params = TOOLS[name][0].model_validate(arguments).model_dump(exclude_none=True)
        except ValidationError:
            return error("INVALID_ARGUMENTS")
        owner = server.request_context.request.state.owner
        try:
            return await run_in_threadpool(execute, db, owner, name, params, outputs[name])
        except ValueError as exc:
            if re.fullmatch(r"[A-Z][A-Z_0-9]{1,63}", str(exc)):
                return error(str(exc))
            return error("INTERNAL_ERROR")
        except Exception:
            return error("INTERNAL_ERROR")

    return server


def principal(db, token):
    with db.connect() as conn:
        owner = resolve(conn, token, "eval")
        if owner is not None:
            return owner
        # Internal web credentials expire with their browser session, even before logout.
        return conn.scalar(text("""
            SELECT child.owner FROM genie.sessions child
            LEFT JOIN genie.sessions parent ON child.parent=parent.digest
            WHERE child.digest=:digest AND child.scope='internal'
              AND child.expires_at > clock_timestamp()
              AND (child.parent IS NULL OR (parent.owner=child.owner AND parent.scope='web'
                   AND parent.expires_at > clock_timestamp()))
        """), {"digest": digest(token)})


class Endpoint:
    async def __call__(self, scope, receive, send):
        request = Request(scope)
        auth = request.headers.getlist("authorization")
        scheme, _, token = auth[0].partition(" ") if len(auth) == 1 else ("", "", "")
        owner = None
        if scheme.lower() == "bearer" and 0 < len(token) <= 128:
            owner = await run_in_threadpool(principal, request.app.state.db, token)
        if owner is None:
            response = JSONResponse(
                {"error": {"code": "UNAUTHORIZED", "message": "A valid bearer token is required."}},
                status_code=401, headers={"WWW-Authenticate": "Bearer"},
            )
            return await response(scope, receive, send)
        if len(request.headers.getlist("origin")) > 1 or request.headers.get("origin") == "":
            return await JSONResponse({"error": {"code": "INVALID_ORIGIN"}}, 403)(scope, receive, send)
        if request.method != "POST":
            response = JSONResponse({"error": {"code": "METHOD_NOT_ALLOWED"}}, 405, headers={"Allow": "POST"})
            return await response(scope, receive, send)
        request.state.owner = owner
        await request.app.state.mcp.handle_request(scope, receive, send)


def install(app):
    # A mount redirects /mcp to /mcp/. Route the ASGI callable directly.
    app.add_route("/mcp", Endpoint(), methods=["POST", "GET", "DELETE"], include_in_schema=False)


@asynccontextmanager
async def runtime(app):
    origin = os.getenv("APP_ORIGIN", "").rstrip("/")
    hosts = ["127.0.0.1", "127.0.0.1:*", "localhost", "localhost:*", "[::1]", "[::1]:*"]
    origins = ["http://localhost:*", "http://127.0.0.1:*", "http://[::1]:*"]
    if origin:
        hosts.append(urlsplit(origin).netloc)
        origins.append(origin)
    app.state.mcp = StreamableHTTPSessionManager(
        app=create_server(app.state.db), stateless=True, json_response=True,
        security_settings=TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins),
        max_request_body_size=65536,
    )
    async with app.state.mcp.run():
        yield
