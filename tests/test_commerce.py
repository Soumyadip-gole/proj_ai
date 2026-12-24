from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import text

from app.identity import resolve


def user(client, **changes):
    body = dict(city="Bengaluru", diet="veg", allergens=[]) | changes
    token = client.post("/api/eval/token", json=body).json()["token"]
    with client.app.state.db.connect() as conn:
        return resolve(conn, token, "eval")


def invoke(client, owner, tool, **params):
    from app.commerce import call
    with client.app.state.db.begin() as conn:
        return call(conn, owner, tool, **params)


def test_order(client):
    owner, foreign = user(client), user(client)
    assert invoke(client, owner, "view_cart")["items"] == []
    added = invoke(client, owner, "add_to_cart", dish_id="D0001", request_id="again")
    assert invoke(client, owner, "add_to_cart", dish_id="D0001", request_id="again") == added
    assert invoke(client, foreign, "view_cart")["items"] == []
    with pytest.raises(ValueError):
        invoke(client, foreign, "add_to_cart", dish_id="D0002")
    quotes = [invoke(client, owner, "preview_order")["confirmation_id"] for _ in range(2)]
    with pytest.raises(ValueError):
        invoke(client, foreign, "place_order", confirmation_id=quotes[0])

    def place(key):
        try:
            return invoke(client, owner, "place_order", confirmation_id=key)
        except ValueError as exc:
            return str(exc)

    with ThreadPoolExecutor(2) as pool:
        answers = list(pool.map(place, quotes))
    assert answers.count("STALE_PREVIEW") == 1
    index = answers.index("STALE_PREVIEW") ^ 1
    receipt = answers[index]
    assert place(quotes[index]) == receipt
    assert invoke(client, owner, "view_cart")["total"] == 0
    ref = {"order_id": receipt["order_id"]}
    with pytest.raises(ValueError):
        invoke(client, foreign, "track_order", **ref)
    assert invoke(client, owner, "track_order", **ref)["can_edit"]
    assert invoke(client, owner, "cancel_order", **ref)["status"] == "CANCELLED"
    assert invoke(client, owner, "cancel_order", **ref)["status"] == "CANCELLED"

def test_budget_double_edit(client):
    owner = user(client, budget=500)
    action = lambda name, **kw: invoke(client, owner, name, **kw)
    added = action("add_to_cart", dish_id="D0001", quantity=6)
    assert added["total"] == 2058
    review = action("preview_order")
    assert review["code"] == "BUDGET_REVIEW"
    quote = action("preview_order", budget_review_id=review["budget_review_id"])
    challenge = action("place_order", confirmation_id=quote["confirmation_id"])
    assert challenge["code"] == "SECOND_CONFIRMATION_REQUIRED"
    with pytest.raises(ValueError):
        action("place_order", confirmation_id=quote["confirmation_id"], extra_confirmation_id="wrong")
    order = action("place_order", confirmation_id=quote["confirmation_id"],
                   extra_confirmation_id=challenge["extra_confirmation_id"])
    edit = action("preview_order_edit", order_id=order["order_id"], order_version=1,
                  lines=[dict(dish_id="D0001", quantity=1)])
    assert edit["difference"] == -1715
    changed = action("confirm_order_edit", confirmation_id=edit["confirmation_id"])
    assert changed["edit_until"] == order["edit_until"]
    assert changed["order_id"] == order["order_id"]
    assert changed["version"] == 2
    assert action("view_cart")["items"] == []


@pytest.mark.parametrize("seconds,allowed", [(119.999, True), (120, False), (120.001, False)])
def test_cutoff(client, seconds, allowed):
    from app.commerce import receipt
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    order = dict(placed_at=now, cancelled_at=None, version=1, order_id="test",
                 quote=dict(travel=8, prep=10, total=343, items=[], restaurant_id="R001"))
    assert receipt(order, now + timedelta(seconds=seconds))["can_edit"] is allowed

@pytest.mark.parametrize("price,second", [(401, False), (2000, False), (2001, True)])
def test_exact_quote_thresholds(client, price, second):
    from app.commerce import call
    owner = user(client, budget=400)
    with client.app.state.db.connect() as conn:
        def action(name, **params):
            return call(conn, owner, name, **params)

        conn.execute(text("UPDATE genie.dishes SET price=:price WHERE id='D0001'"), {"price": price})
        action("add_to_cart", dish_id="D0001")
        review = action("preview_order")
        assert review["budget"] == 400 and review["total"] == price
        preview = action("preview_order", budget_review_id=review["budget_review_id"])
        assert preview["requires_second_confirmation"] is second
        conn.execute(text("UPDATE genie.dishes SET price=price+1 WHERE id='D0001'"))
        with pytest.raises(ValueError, match="STALE_PREVIEW"):
            action("place_order", confirmation_id=preview["confirmation_id"])
        assert conn.scalar(text("SELECT count(*) FROM genie.orders WHERE owner=:owner"), {"owner": owner}) == 0
        assert action("view_cart")["items"]


def test_late_edit_after_lock(client):
    from time import sleep
    owner = user(client)
    action = lambda name, **kw: invoke(client, owner, name, **kw)
    action("add_to_cart", dish_id="D0001")
    order = action("place_order", confirmation_id=action("preview_order")["confirmation_id"])
    key = dict(order_id=order["order_id"])
    preview = action("preview_order_edit", **key, order_version=1, lines=[dict(dish_id="D0001", quantity=2)])
    with ThreadPoolExecutor(1) as pool:
        with client.app.state.db.begin() as conn:
            conn.execute(text("""
                UPDATE genie.orders SET placed_at=clock_timestamp()-interval '119 seconds'
                WHERE order_id=:order_id
            """), key)
            waiting = pool.submit(action, "confirm_order_edit", confirmation_id=preview["confirmation_id"])
            sleep(1.1)
            assert not waiting.done()
        with pytest.raises(ValueError, match="ORDER_LOCKED"):
            waiting.result(timeout=5)
    tracked = action("track_order", **key)
    assert tracked["version"] == 1 and not tracked["can_cancel"]
    assert tracked["total"] == order["total"]

def test_address_change_cannot_redirect_edit(client):
    owner = user(client)
    action = lambda name, **kw: invoke(client, owner, name, **kw)
    action("add_to_cart", dish_id="D0001")
    receipt = action("place_order", confirmation_id=action("preview_order")["confirmation_id"])
    with client.app.state.db.begin() as conn:
        conn.execute(text("UPDATE genie.profiles SET address='Moved', version=version+1 WHERE owner=:owner"),
                     {"owner": owner})
    with pytest.raises(ValueError, match="PROFILE_CHANGED"):
        action("preview_order_edit", order_id=receipt["order_id"], order_version=1,
               lines=[dict(dish_id="D0001", quantity=2)])
    assert action("track_order", order_id=receipt["order_id"])["total"] == 343
