"""Same-origin endpoints. A cookie never authorizes a direct placement."""
import json
from contextlib import contextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from app import genie, order_events, toolclient
from app.identity import Failure, digest, same_origin, web_owner

router = APIRouter(prefix="/api")
write = [Depends(same_origin)]


class Chat(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    conversation_id: str = Field(min_length=1, max_length=128)
    turn_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=600)


class Approval(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    pending_action_id: str = Field(min_length=1, max_length=128)
    event_id: str = Field(min_length=1, max_length=128)
    approved: bool


@contextmanager
def caller(request):
    db = request.app.state.db
    with db.connect() as conn:
        owner = web_owner(conn, request)
    binding = toolclient.session_digest.set(digest(request.cookies["session"]))
    try:
        yield db, owner
    except ValueError as exc:
        code = str(exc)
        status = {"RATE_LIMIT": 429, "MCP_UNAVAILABLE": 503, "UNAUTHORIZED": 401}.get(code, 409)
        raise Failure(status, code, genie.problem(code)["message"]) from None
    finally:
        toolclient.session_digest.reset(binding)


@router.post("/tools/{tool}", dependencies=write)
def proxy(tool: str, arguments: dict, request: Request):
    if tool not in ("search_restaurants", "get_menu", "view_cart", "track_order", "add_to_cart", "update_cart"):
        raise Failure(403, "APPROVAL_REQUIRED", "Use the order review buttons.")
    conversation = arguments.pop("conversation_id", None)
    if conversation is not None and (type(conversation) is not str or not 1 <= len(conversation) <= 128):
        raise Failure(422, "INVALID_CONVERSATION", "Start a new conversation.")
    with caller(request) as (db, owner):
        changes_cart = tool in ("add_to_cart", "update_cart")
        if changes_cart or (conversation and tool in ("search_restaurants", "get_menu")):
            with db.begin() as conn:
                if changes_cart:
                    genie.invalidate(conn, owner)
                if conversation:
                    arguments["constraints"] = genie.conversation_rules(conn, owner, conversation)
        return toolclient.invoke(db, owner, tool, **arguments)


@router.get("/orders/stream")
def order_updates(request: Request):
    with caller(request) as (_, owner):
        source = order_events.stream(request.app.state.order_bus, owner, request.cookies["session"])
    return StreamingResponse(source, media_type="text/event-stream",
                             headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"})


@router.get("/orders")
def history(request: Request):
    with caller(request) as (db, owner):
        with db.connect() as conn:
            keys = conn.scalars(text("""
                SELECT order_id FROM genie.orders WHERE owner=:owner ORDER BY placed_at DESC LIMIT 10
            """), {"owner": owner}).all()
        return {"orders": [toolclient.invoke(db, owner, "track_order", order_id=key) for key in keys]}


@router.post("/chat", dependencies=write)
def chat(data: Chat, request: Request):
    with caller(request) as (db, owner):
        events = genie.turn(db, owner, data.conversation_id, data.turn_id, data.text)
    return StreamingResponse(("data: " + json.dumps(event) + "\n\n" for event in events),
                             media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@router.post("/approvals", dependencies=write)
def approvals(data: Approval, request: Request):
    with caller(request) as (db, owner):
        return genie.approve(db, owner, **data.model_dump())


def install(app):
    app.include_router(router)
    dist = Path(__file__).resolve().parents[1] / "web" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
