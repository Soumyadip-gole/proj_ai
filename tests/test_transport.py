import os
import socket
from contextlib import asynccontextmanager
from threading import Thread
from time import monotonic, sleep

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.main import app


@pytest.fixture
def server(monkeypatch):
    if not os.getenv("TEST_DATABASE_URL"):
        pytest.skip("requires seeded test PostgreSQL")
    monkeypatch.setenv("DATABASE_URL", os.environ["TEST_DATABASE_URL"])
    monkeypatch.setenv("APP_ORIGIN", "https://genie.example")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        instance = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = Thread(target=instance.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = monotonic() + 10
            while thread.is_alive() and not instance.started and monotonic() < deadline:
                sleep(0.01)
            assert instance.started
            yield url
        finally:
            instance.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def issue(url, **changes):
    with httpx.Client(base_url=url, trust_env=False) as client:
        response = client.post("/api/eval/token", json={
            "city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], **changes,
        })
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_http_boundary(server):
    with httpx.Client(base_url=server, trust_env=False) as client:
        for headers in ({}, {"Authorization": "Bearer invalid"}):
            for method in ("GET", "POST"):
                reply = client.request(method, "/mcp", headers=headers)
                assert reply.status_code == 401
                assert reply.headers["www-authenticate"] == "Bearer"
        client.headers.update(issue(server))
        assert client.get("/mcp").status_code == 405
        assert client.post("/mcp", headers={"Origin": "https://invalid.example"}, json={}).status_code == 403
        assert client.post("/mcp", content=b"x" * 70000).status_code == 413
        duplicate = [("Origin", "https://genie.example"), ("Origin", "https://invalid.example")]
        assert client.post("/mcp", headers=duplicate, json={}).status_code == 403
        assert client.post("/mcp", headers={"Host": "other.example"}, json={}).status_code == 421
        assert client.post("/mcp", headers={"Origin": "https://genie.example"}, json={}).status_code == 406


@asynccontextmanager
async def connect(server, credentials):
    async with httpx.AsyncClient(headers=credentials, trust_env=False) as http:
        async with streamable_http_client(server + "/mcp", http_client=http) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                yield session


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_tool_discovery_and_rejected_input(server):
    async with connect(server, issue(server)) as session:
        tools = (await session.list_tools()).tools
        assert {tool.name for tool in tools} == {
            "search_restaurants", "get_menu", "view_cart", "add_to_cart", "update_cart",
            "preview_order", "place_order", "track_order", "cancel_order",
            "preview_order_edit", "confirm_order_edit",
        }
        for tool in tools:
            assert tool.inputSchema["additionalProperties"] is False
            assert tool.outputSchema["type"] == "object"

        for name, arguments in (
            ("add_to_cart", {"dish_id": "D0001", "quantity": "2"}),
            ("add_to_cart", {"dish_id": "D0001", "quantity": True}),
            ("add_to_cart", {"dish_id": "D0001", "unit_price": 1}),
            ("place_order", {"confirmation_id": "fake", "approved": True}),
            ("view_cart", {"owner": "fake"}),
            ("search_restaurants", {"constraints": {"allergens": ["unknown"]}}),
        ):
            result = await session.call_tool(name, arguments)
            assert result.isError and result.structuredContent["code"] == "INVALID_ARGUMENTS"
        assert (await session.call_tool("unknown", {})).isError


async def call(session, tool, **arguments):
    result = await session.call_tool(tool, arguments)
    assert not result.isError, result.content
    return result.structuredContent


@pytest.mark.anyio
async def test_order_over_http_with_retries_and_foreign_token(server):
    async with connect(server, issue(server)) as first, connect(server, issue(server)) as second:
        assert (await call(first, "view_cart"))["items"] == []
        search = await call(first, "search_restaurants", query="D0001")
        assert search["restaurants"][0]["restaurant_id"] == "R001"
        menu = await call(first, "get_menu", restaurant_id="R001", query="D0001")
        assert menu["dishes"][0]["dish_id"] == "D0001"
        cart = await call(first, "add_to_cart", dish_id="D0001", request_id="demo")
        assert cart["total"] == 343
        assert await call(first, "add_to_cart", dish_id="D0001", request_id="demo") == cart
        assert (await call(second, "view_cart"))["items"] == []
        preview = await call(first, "preview_order")
        assert preview["total"] == 343
        confirmation = {"confirmation_id": preview["confirmation_id"]}
        assert (await second.call_tool("place_order", confirmation)).isError
        order = await call(first, "place_order", **confirmation)
        assert await call(first, "place_order", **confirmation) == order
        order_id = order["order_id"]
        assert (await second.call_tool("track_order", {"order_id": order_id})).isError
        assert (await call(first, "track_order", order_id=order_id))["can_cancel"]
        assert (await call(first, "cancel_order", order_id=order_id))["status"] == "CANCELLED"


@pytest.mark.anyio
async def test_approval_challenges_and_edit(server):
    async with connect(server, issue(server, budget=500)) as session:
        cart = await call(session, "view_cart")
        lines = [{"dish_id": "D0001", "quantity": 6}]
        await call(session, "update_cart", cart_version=cart["version"], items=lines)
        review = await call(session, "preview_order")
        assert review["code"] == "BUDGET_REVIEW" and review["total"] == 2058
        preview = await call(session, "preview_order", budget_review_id=review["budget_review_id"])
        assert preview["requires_second_confirmation"]
        confirmation = {"confirmation_id": preview["confirmation_id"]}
        challenge = await call(session, "place_order", **confirmation)
        assert challenge["code"] == "SECOND_CONFIRMATION_REQUIRED"
        assert challenge["total"] == 2058
        order = await call(session, "place_order", **confirmation,
                           extra_confirmation_id=challenge["extra_confirmation_id"])
        edit = await call(session, "preview_order_edit", order_id=order["order_id"],
                          order_version=order["version"], lines=[{"dish_id": "D0001", "quantity": 1}])
        assert edit["difference"] == -1715
        updated = await call(session, "confirm_order_edit", confirmation_id=edit["confirmation_id"])
        assert updated["order_id"] == order["order_id"]
        assert updated["total"] == 343
        assert updated["edit_until"] == order["edit_until"]
