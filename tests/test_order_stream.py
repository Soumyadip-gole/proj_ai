import httpx
from sqlalchemy import text

from app.identity import issue as mint, resolve
from app.main import app
from test_transport import server, issue


def web_session(server):
    token = issue(server)["Authorization"].split()[1]
    with app.state.db.begin() as conn:
        owner = resolve(conn, token, "eval")
        return owner, mint(conn, owner, "web")


def test_authenticated_order_stream(server, monkeypatch):
    from app.toolclient import invoke
    import json

    db = app.state.db
    monkeypatch.setenv("MCP_BASE_URL", server + "/mcp")
    with httpx.Client(base_url=server, timeout=6, trust_env=False) as http:
        assert http.get("/api/orders/stream").status_code == 401
        owner, session = web_session(server)
        other, _ = web_session(server)
        http.cookies.set("session", session)
        with http.stream("GET", "/api/orders/stream") as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            lines = response.iter_lines()

            def update():
                line = next(line for line in lines if line.startswith("data: "))
                assert all(s not in line for s in ["address", "digest", "confirmation_id", "snapshot"])
                return json.loads(line[6:])["orders"]

            assert update() == []
            for account in [other, owner]:
                invoke(db, account, "add_to_cart", dish_id="D0001")
                preview = invoke(db, account, "preview_order")
                placed = invoke(db, account, "place_order", confirmation_id=preview["confirmation_id"])
            observed, = update()
            assert observed["order_id"] == placed["order_id"]
            assert observed["status"] == "PLACED" and observed["can_edit"]
            invoke(db, owner, "cancel_order", order_id=placed["order_id"])
            cancelled, = update()
            assert cancelled["status"] == "CANCELLED" and not cancelled["can_edit"]


def test_order_event_transaction(client):
    from app import commerce
    from test_commerce import user, invoke

    db = client.app.state.db
    owner = user(client)
    invoke(client, owner, "add_to_cart", dish_id="D0001")
    preview = invoke(client, owner, "preview_order")
    with db.connect() as listen:
        listen = listen.execution_options(isolation_level="AUTOCOMMIT")
        listen.execute(text("LISTEN genie_orders"))
        raw = listen.connection.driver_connection
        with db.connect() as conn:
            commerce.call(conn, owner, "place_order", confirmation_id=preview["confirmation_id"])
            conn.rollback()
        assert list(raw.notifies(timeout=0.05, stop_after=1)) == []
        placed = invoke(client, owner, "place_order", confirmation_id=preview["confirmation_id"])
        notice, = raw.notifies(timeout=1, stop_after=1)
        assert notice.payload == commerce.order_channel(owner)
        assert placed["order_id"] not in notice.payload
        listen.execute(text("UNLISTEN genie_orders"))

def test_stream_recovers_after_offline_deadlines_and_closes_after_logout(client):
    from app.order_events import snapshot
    from test_commerce import user, invoke

    db = client.app.state.db
    owner = user(client)
    with db.begin() as conn:
        token = mint(conn, owner, "web")
    invoke(client, owner, "add_to_cart", dish_id="D0001")
    draft = invoke(client, owner, "preview_order")
    placed = invoke(client, owner, "place_order", confirmation_id=draft["confirmation_id"])
    key = {"id": placed["order_id"]}
    with db.begin() as conn:
        conn.execute(text("UPDATE genie.orders SET placed_at=clock_timestamp()-interval '1 day' WHERE order_id=:id"), key)
    for _ in range(2):
        orders, _ = snapshot(db, token, owner)
        assert orders[0]["status"] == "DELIVERED" and not orders[0]["can_edit"]
    with db.begin() as conn:
        assert conn.scalar(text("SELECT count(*) FROM genie.events WHERE order_id=:id"), key) == 5
        conn.execute(text("DELETE FROM genie.sessions WHERE owner=:owner"), {"owner": owner})
    assert snapshot(db, token, owner) is None
