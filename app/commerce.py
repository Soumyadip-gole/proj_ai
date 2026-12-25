"""Commerce transactions. Callers open a transaction and supply the authenticated owner."""
from datetime import timedelta
from math import ceil
from secrets import token_urlsafe

from sqlalchemy import text
from psycopg.types.json import Jsonb

from app import catalog
from app.order_events import order_channel
from app.identity import profile_for


def now(conn):
    return conn.scalar(text("SELECT clock_timestamp()"))


def require(condition, code):
    if not condition:
        raise ValueError(code)


def selections(lines):
    quantities = {row["dish_id"]: row["quantity"] for row in lines}
    require(len(quantities) == len(lines), "DUPLICATE_DISH")
    return quantities


def restrictions(existing, incoming):
    rules = existing.copy()
    for key, value in (incoming or {}).items():
        if key == "allergens":
            rules[key] = sorted(set(rules.get(key, [])) | set(value))
        elif key == "nonveg_only":
            rules[key] = True
        elif key == "diet":
            priority = ["jain", "veg", "eggetarian", "nonveg"]
            rules[key] = min((rules.get(key, value), value), key=priority.index)
        else:
            rules[key] = min(value, rules.get(key, value))
    return rules


def quote(conn, profile, quantities, rules):
    require(len(quantities) <= 25 and all(type(q) is int and 1 <= q <= 20
                                          for q in quantities.values()), "INVALID_QUANTITY")
    dishes = catalog.eligible_lines(conn, profile, quantities, rules) if quantities else []
    items = [dict(dish_id=d["dish_id"], name=d["name"], unit_price=d["price"],
                  quantity=d["quantity"], line_total=d["price"] * d["quantity"]) for d in dishes]
    return dict(items=items, restaurant_id=dishes[0]["restaurant_id"] if dishes else None,
                total=sum(item["line_total"] for item in items),
                prep=max((d["prep_minutes"] for d in dishes), default=0),
                travel=max((d["travel_minutes"] for d in dishes), default=0),
                profile_version=profile["version"], address=profile["address"], restrictions=rules)


def cart_result(snapshot, version):
    return dict(version=version, restaurant_id=snapshot["restaurant_id"], items=snapshot["items"],
                total=snapshot["total"], eta_minutes=snapshot["prep"] + snapshot["travel"]
                + (2 if snapshot["items"] else 0))


def save_cart(conn, owner, quantities, rules):
    return conn.scalar(text("""
        UPDATE genie.carts SET quantities=:items, restrictions=:rules, version=version+1
        WHERE owner=:owner RETURNING version
    """), dict(owner=owner, items=Jsonb(quantities), rules=Jsonb(rules)))


def change(conn, owner, profile, cart, args):
    key = args.get("request_id")
    if key:
        old = conn.execute(text("""
            SELECT payload, result FROM genie.requests WHERE owner=:owner AND key=:key
        """), dict(owner=owner, key=key)).mappings().first()
        if old:
            require(old["payload"] == args, "REQUEST_CONFLICT")
            return old["result"]
    quantities = cart["quantities"].copy()
    if "items" in args:
        require(cart["version"] == args["cart_version"], "STALE_CART")
        quantities = selections(args["items"])
    else:
        dish = args["dish_id"]
        quantities[dish] = quantities.get(dish, 0) + args.get("quantity", 1)
    rules = restrictions(cart["restrictions"], args.get("constraints")) if quantities else {}
    snapshot = quote(conn, profile, quantities, rules)
    version = save_cart(conn, owner, quantities, rules)
    result = cart_result(snapshot, version)
    if key:
        conn.execute(text("INSERT INTO genie.requests VALUES (:owner,:key,:args,:result)"),
                     dict(owner=owner, key=key, args=Jsonb(args), result=Jsonb(result)))
    return result


def timeline(order):
    placed = order["placed_at"]
    accepted = placed + timedelta(seconds=120)
    ready = accepted + timedelta(minutes=order["quote"]["prep"])
    delivery = ready + timedelta(minutes=order["quote"]["travel"])
    return [("PLACED", placed), ("ACCEPTED", accepted),
            ("PREPARING", min(accepted + timedelta(seconds=15), ready)),
            ("OUT_FOR_DELIVERY", ready), ("DELIVERED", delivery)]


def receipt(order, at):
    steps = timeline(order)
    deadline, delivery = steps[1][1], steps[-1][1]
    status = next(name for name, due in reversed(steps) if due <= at)
    if order["cancelled_at"]:
        status = "CANCELLED"
    eta = max(0, ceil((delivery - at).total_seconds() / 60)) if status != "CANCELLED" else 0
    return cart_result(order["quote"], order["version"]) | dict(
        order_id=order["order_id"], status=status, placed_at=order["placed_at"].isoformat(),
        edit_until=deadline.isoformat(), estimated_delivery_at=delivery.isoformat(),
        eta_minutes=eta, can_edit=status == "PLACED", can_cancel=status == "PLACED")


def event(conn, order, name, at):
    inserted = conn.execute(text("""
        INSERT INTO genie.events (order_id,event,happened_at,snapshot)
        VALUES (:id,:event,:at,:snapshot) ON CONFLICT DO NOTHING
    """), dict(id=order["order_id"], event=name, at=at, snapshot=Jsonb(order["quote"])))
    if inserted.rowcount:
        # PostgreSQL dispatches one wake-up per owner only after commit.
        conn.execute(text("SELECT pg_notify('genie_orders', :key)"),
                     {"key": order_channel(order["owner"])})


def find_order(conn, owner, order_id):
    order = conn.execute(text("""
        SELECT * FROM genie.orders WHERE owner=:owner AND order_id=:id FOR UPDATE
    """), dict(owner=owner, id=order_id)).mappings().first()
    require(order, "ORDER_UNAVAILABLE")
    return dict(order)


def track(conn, owner, order_id, cancel=False):
    order = find_order(conn, owner, order_id)
    at = now(conn)
    if order["cancelled_at"] is None:
        if cancel:
            require(receipt(order, at)["can_cancel"], "ORDER_LOCKED")
            conn.execute(text("""
                UPDATE genie.orders SET cancelled_at=:at, version=version+1
                WHERE owner=:owner AND order_id=:id
            """), dict(owner=owner, id=order_id, at=at))
            order["cancelled_at"] = at
            order["version"] += 1
            event(conn, order, "CANCELLED", at)
        else:
            for name, due in timeline(order)[1:]:
                if due <= at:
                    event(conn, order, name, due)
    return receipt(order, at)


def review(conn, owner, key, purpose):
    row = conn.execute(text("""
        SELECT * FROM genie.reviews WHERE id=:key AND owner=:owner AND purpose=:purpose FOR UPDATE
    """), dict(owner=owner, key=key, purpose=purpose)).mappings().first()
    require(row, "REVIEW_UNAVAILABLE")
    return row


def preview(conn, owner, profile, cart, args, editing):
    purpose = "edit" if editing else "place"
    order = None
    if editing:
        order = find_order(conn, owner, args["order_id"])
        require(order["version"] == args["order_version"], "STALE_ORDER")
        require(profile["version"] == order["quote"]["profile_version"], "PROFILE_CHANGED")
        quantities = selections(args["lines"])
        rules = order["quote"]["restrictions"]
        version = order["version"]
    else:
        quantities, rules, version = cart["quantities"], cart["restrictions"], cart["version"]
    require(quantities, "EMPTY_CART")
    data = quote(conn, profile, quantities, rules)
    previous = order["quote"]["total"] if editing else 0
    if editing:
        require(data["restaurant_id"] == order["quote"]["restaurant_id"], "RESTAURANT_CHANGE")
    snapshot = dict(quote=data, version=version, order_id=args.get("order_id"))
    at = now(conn)
    expiry = at + timedelta(minutes=5)
    eta = data["prep"] + data["travel"] + 2
    if editing:
        require(receipt(order, at)["can_edit"], "ORDER_LOCKED")
        expiry = min(expiry, timeline(order)[1][1])
        eta -= int((at - order["placed_at"]).total_seconds() // 60)
    over = profile["budget"] is not None and data["total"] > profile["budget"]
    key = args.get("budget_review_id")
    if key:
        consent = review(conn, owner, key, "budget_" + purpose)
        require(consent["expires_at"] > at and consent["snapshot"] == snapshot, "STALE_BUDGET")
        require(consent["receipt"] is None, "USED_BUDGET")
        conn.execute(text("UPDATE genie.reviews SET receipt='{}' WHERE id=:id"), {"id": key})
    elif over:
        purpose = "budget_" + purpose
    token = token_urlsafe()
    conn.execute(text("""
        INSERT INTO genie.reviews (id, owner, purpose, snapshot, expires_at)
        VALUES (:token,:owner,:purpose,:snapshot,:expiry)
    """), dict(token=token, owner=owner, purpose=purpose, snapshot=Jsonb(snapshot), expiry=expiry))
    if over and not key:
        return dict(code="BUDGET_REVIEW", budget_review_id=token, budget=profile["budget"], total=data["total"])
    result = dict(confirmation_id=token, total=data["total"], lines=data["items"],
                  address=profile["address"], eta_minutes=eta, expires_at=expiry.isoformat(),
                  requires_second_confirmation=data["total"] > 2000)
    if editing:
        result.update(previous_total=previous, previous_lines=order["quote"]["items"],
                      difference=data["total"] - previous)
    return result


def confirm(conn, owner, profile, cart, args, editing):
    purpose = "edit" if editing else "place"
    key = args["confirmation_id"]
    row = review(conn, owner, key, purpose)
    extra = args.get("extra_confirmation_id")
    if row["receipt"]:
        require(extra == row["challenge"], "INVALID_CONFIRMATION")
        return track(conn, owner, row["receipt"]["order_id"])
    snapshot = row["snapshot"]
    data = snapshot["quote"]
    order = find_order(conn, owner, snapshot["order_id"]) if editing else None
    require((order or cart)["version"] == snapshot["version"], "STALE_PREVIEW")
    fresh = quote(conn, profile, selections(data["items"]), data["restrictions"])
    require(fresh == data, "STALE_PREVIEW")
    at = now(conn)
    if editing:
        require(receipt(order, at)["can_edit"], "ORDER_LOCKED")
    require(row["expires_at"] > at, "EXPIRED_PREVIEW")
    if data["total"] > 2000 and not extra:
        challenge = row["challenge"] or token_urlsafe()
        conn.execute(text("UPDATE genie.reviews SET challenge=:extra WHERE id=:id"),
                     {"extra": challenge, "id": key})
        return dict(code="SECOND_CONFIRMATION_REQUIRED", extra_confirmation_id=challenge, total=data["total"])
    require(row["challenge"] == extra, "INVALID_CONFIRMATION")
    if editing:
        order.update(version=order["version"] + 1, quote=data)
        conn.execute(text("""
            UPDATE genie.orders SET version=:version, quote=:quote
            WHERE owner=:owner AND order_id=:id
        """), dict(version=order["version"], owner=owner, id=order["order_id"], quote=Jsonb(data)))
        event(conn, order, f"EDIT_{order['version']}", at)
    else:
        order = dict(owner=owner, order_id=token_urlsafe(16), placed_at=at, version=1, cancelled_at=None, quote=data)
        conn.execute(text("""
            INSERT INTO genie.orders (owner, order_id, placed_at, quote) VALUES (:owner,:id,:at,:quote)
        """), dict(owner=owner, id=order["order_id"], at=at, quote=Jsonb(data)))
        event(conn, order, "PLACED", at)
        save_cart(conn, owner, {}, {})
    result = receipt(order, at)
    conn.execute(text("UPDATE genie.reviews SET receipt=:result WHERE id=:id"),
                 dict(result=Jsonb(result), id=key))
    return result


def call(conn, owner, tool, **args):
    # Lock the profile before reading any mutable state. This also serializes
    # competing previews when an owner has no cart row yet.
    found = conn.scalar(text("SELECT owner FROM genie.profiles WHERE owner=:owner FOR UPDATE"),
                        {"owner": owner})
    require(found, "PROFILE_REQUIRED")
    profile = profile_for(conn, owner)
    if tool == "search_restaurants":
        return catalog.search(conn, profile, **args)
    if tool == "get_menu":
        return catalog.menu(conn, profile, **args)
    if tool in ("track_order", "cancel_order"):
        return track(conn, owner, args["order_id"], tool == "cancel_order")
    conn.execute(text("INSERT INTO genie.carts(owner) VALUES (:owner) ON CONFLICT DO NOTHING"),
                 {"owner": owner})
    cart = conn.execute(text("SELECT * FROM genie.carts WHERE owner=:owner FOR UPDATE"),
                        {"owner": owner}).mappings().one()
    if tool == "view_cart":
        try:
            return cart_result(quote(conn, profile, cart["quantities"], cart["restrictions"]), cart["version"])
        except ValueError as exc:
            if str(exc) not in {"DISH_UNAVAILABLE", "RESTAURANT_CLOSED", "DIET_CONFLICT",
                                "ALLERGEN_CONFLICT", "ETA_CONFLICT", "PRICE_CONFLICT", "TOTAL_CONFLICT", "INVALID_RESTRICTION"}:
                raise
            # Keep the current version so an owner can explicitly discard the invalid cart.
            return dict(version=cart["version"], items=[], restaurant_id=None, total=0,
                        eta_minutes=0, blocked=str(exc))
    if tool in ("add_to_cart", "update_cart"):
        return change(conn, owner, profile, cart, args)
    if tool in ("preview_order", "preview_order_edit"):
        return preview(conn, owner, profile, cart, args, tool == "preview_order_edit")
    if tool in ("place_order", "confirm_order_edit"):
        return confirm(conn, owner, profile, cart, args, tool == "confirm_order_edit")
    raise ValueError("UNKNOWN_TOOL")
