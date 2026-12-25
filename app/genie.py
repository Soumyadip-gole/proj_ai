"""Only explicit user events advance approval. Model output can describe a search."""
import os
import re
from contextlib import contextmanager
from secrets import token_urlsafe
from typing import get_args

from psycopg.types.json import Jsonb
from sqlalchemy import text

from app import inference, toolclient
from app.identity import Allergen, profile_for


@contextmanager
def action(db, owner, event_id):
    # Serialize one user's chat and approval actions. MCP uses its own connection
    # so do not hold commerce row locks or fill the connection pool waiting.
    with db.begin() as conn:
        key = {"owner": owner, "event": event_id}
        if not conn.scalar(text("SELECT pg_try_advisory_xact_lock(hashtext(CAST(:owner AS text)))"), key):
            raise ValueError("BUSY")
        fresh = conn.scalar(text("""
            INSERT INTO genie.turns(owner,id) VALUES (:owner,:event)
            ON CONFLICT DO NOTHING RETURNING id
        """), key)
        if not fresh:
            raise ValueError("DUPLICATE_EVENT")
        if conn.scalar(text("""
            SELECT count(*) FROM genie.turns WHERE owner=:owner
            AND created_at > clock_timestamp()-interval '1 minute'
        """), key) > 24:
            raise ValueError("RATE_LIMIT")
        yield conn


def ask(conn, owner, stage, message, tool, params, result):
    pending = token_urlsafe()
    conn.execute(text("""
        INSERT INTO genie.actions(owner,id,stage,tool,params,shown)
        VALUES (:owner,:key,:stage,:tool,:params,:shown)
    """), dict(owner=owner, key=pending, stage=stage, tool=tool, params=Jsonb(params), shown=Jsonb(result)))
    public = {k: v for k, v in result.items() if k not in
              ("confirmation_id", "budget_review_id", "extra_confirmation_id")}
    return dict(stage=stage, message=message, result=public, pending_action_id=pending)


def next_step(conn, owner, tool, params, result):
    if result.get("code") == "BUDGET_REVIEW":
        params = params | {"budget_review_id": result["budget_review_id"]}
        return ask(conn, owner, "budget",
                   f"Allow ₹{result['total']} for this checkout only? Your budget is ₹{result['budget']}.",
                   tool, params, result)
    if result.get("code") == "SECOND_CONFIRMATION_REQUIRED":
        params = params | {"extra_confirmation_id": result["extra_confirmation_id"]}
        return ask(conn, owner, "second", f"Confirm the full ₹{result['total']} again?", tool, params, result)
    if "confirmation_id" in result:
        editing = tool == "preview_order_edit"
        return ask(conn, owner, "edit" if editing else "review",
                   "Apply this change?" if editing else "Place this order?",
                   "confirm_order_edit" if editing else "place_order",
                   {"confirmation_id": result["confirmation_id"]}, result)
    return dict(message=f"Order {result['order_id']} · {result['status']}", result=result)


def approve(db, owner, pending_action_id, event_id, approved):
    with db.connect() as conn:
        previous = conn.scalar(text("""
            SELECT response FROM genie.actions WHERE owner=:owner AND id=:key
                AND event_id=:event AND approved=:approved
        """), dict(owner=owner, key=pending_action_id, event=event_id, approved=approved))
        if previous:
            return previous
    with action(db, owner, event_id) as conn:
        key = dict(owner=owner, key=pending_action_id)
        row = conn.execute(text("""
            SELECT * FROM genie.actions WHERE owner=:owner AND id=:key
            AND event_id IS NULL AND expires_at>clock_timestamp() FOR UPDATE
        """), key).mappings().first()
        if not row:
            raise ValueError("STALE_ACTION")
        if approved:
            name, params = row["tool"], row["params"]
            result = toolclient.invoke(db, owner, name, **params)
            response = next_step(conn, owner, name, params, result) | {"tool": name}
        else:
            response = {"message": "Declined. You can change the cart or start a new review."}
        conn.execute(text("""
            UPDATE genie.actions SET event_id=:event, approved=:approved, response=:response
            WHERE owner=:owner AND id=:key
        """), key | dict(event=event_id, approved=approved, response=Jsonb(response)))
        return response


def invalidate(conn, owner):
    conn.execute(text("""
        DELETE FROM genie.actions WHERE owner=:owner AND event_id IS NULL
    """), {"owner": owner})


def message(stage, body):
    return {"stage": stage, "message": body}


NONVEG = re.compile(r"\bnon[\s‐‑–-]*veg(?:etarian)?s?\b")
GREETING = re.compile(r"^(?:hi+|hello+|hey+|namaste|good (?:morning|afternoon|evening))\b[ ,.!?]*")


def small_talk(words):
    """Keep social replies short. Only a full match can intercept a meal request."""
    question = GREETING.sub("", words).strip(" .!?")
    if not question or re.fullmatch(
        r"(?:genie|who (?:are you|is this)|what(?:'s| is) your name|introduce yourself|how are you(?: doing)?|are you (?:a )?bot)",
        question,
    ):
        return message("greet", "Hi! I’m Genie, your food-ordering assistant. What are you craving?")
    if question in {"help", "help me", "what can you do", "how can you help", "what do you do",
                     "how does this work", "what can i ask", "can you help me", "what is this app"}:
        return message("help", "I can find meals, compare prices and delivery times, and help you order. "
                       "Try “non-veg under ₹500” or tell me a dish you like.")
    if re.fullmatch(r"(?:how (?:do i|can i|to) (?:place (?:an? )?)?order(?: food)?|i want to order)", question):
        return message("help", "Choose a dish, tap Add, then Review order in your cart. "
                       "Check the total and address before tapping Place order.")
    if re.fullmatch(r"(?:where(?:'s| is) my order|(?:what(?:'s| is) )?(?:my )?order status|"
                    r"(?:how (?:do i|can i|to) )?(?:cancel|track|edit|change) (?:my |an? )?order)", question):
        return message("help", "Open Orders for live tracking. You can edit or cancel a simulated order "
                       "during the first two minutes after placing it.")
    if question in {"thank you", "thanks", "thanks genie", "thank you genie", "thank you so much", "thanks a lot"}:
        return message("greet", "You’re welcome! Enjoy your meal.")
    if re.fullmatch(r"(?:bye|goodbye|see you|good night)", question):
        return message("greet", "See you next time!")
    return None


def parse_constraints(words):
    rules = {}
    # Bind each amount to its own qualifier. An ETA can also start with "under".
    prices = re.compile(
        r"\b(?:(total|budget|cart|whole order|entire order)\s+)?"
        r"(under|below|up to|within|budget|less than)\s*(?:inr|rs\.?|₹)?\s*(\d+)"
        r"(?!\d|\s*(?:minutes?|mins?)\b)"
        r"(?:\s+(?:for (?:the )?)?(total|combined|altogether|whole order|entire order|cart|all|in total)\b)?"
    )
    for scope, comparison, amount, suffix in prices.findall(words):
        key = "max_total" if scope or suffix or comparison == "budget" else "max_price"
        cap = int(amount) - int(comparison in ("under", "below", "less than"))
        if not 0 < cap <= 2_147_483_647:
            raise ValueError("INVALID_PRICE")
        rules[key] = min(cap, rules.get(key, cap))
    duration = re.search(r"(\d+)\s*(?:minutes?|mins?)\b", words)
    if duration:
        rules["max_eta_minutes"] = int(duration[1])
    # "non veg" is one dish label. A nonveg profile alone permits every label.
    words = re.sub(r"\b(?:no|avoid|without)\s+" + NONVEG.pattern, "veg", words)
    if NONVEG.search(words):
        rules["nonveg_only"] = True
        words = NONVEG.sub(" ", words)
    for name, pattern in (("jain", r"\bjain\b"), ("veg", r"\bveg(?:etarian)?\b"),
                          ("eggetarian", r"\beggetarian\b")):
        if re.search(pattern, words):
            rules["diet"] = name
            break
    aliases = {name.replace("_", " "): name for name in get_args(Allergen)}
    aliases.update({"milk": "dairy", "tree nuts": "tree_nut", "peanuts": "peanut"})
    exclusions = set()
    for match in re.finditer(r"(?:without |no |allergic to |avoid |free of )([a-z ]+)|([a-z_]+)[ -]free\b", words):
        phrase = (match[1] or match[2]).strip()
        found = {v for k, v in aliases.items() if re.search(rf"\b{k}\b", phrase)}
        for part in re.split(r"\s+(?:or|and)\s+", phrase):
            if part.startswith(("i ", "under ", "below ", "in ", "with ")):
                break
            if not any(re.match(rf"{k}\b", part) for k in aliases):
                raise ValueError("UNKNOWN_RESTRICTION")
        if not found:
            raise ValueError("UNKNOWN_RESTRICTION")
        exclusions.update(found)
    if exclusions:
        rules["allergens"] = sorted(exclusions)
    return rules


def local_plan(words):
    words = NONVEG.sub(" ", words)
    words = re.sub(r"^(?:(?:find|show|me|get|please|a|some|order|want|i|for|need|suggest|recommend|veg|vegetarian)\s+)+",
                   "", words.strip())
    # Keep lookup terms from the request. A named restaurant must match exactly.
    venue = re.search(r"\bfrom ([^,;.]+)", words)
    if venue:
        return {"query": venue[1].strip()}
    for match in re.finditer(r"\b([a-z]+) (biryani|biryanis|fried rice|curry|pizza|rolls?)\b", words):
        return {"query": match[0].removesuffix("s")}
    dish_id = re.search(r"\b[rd]\d{3,4}\b", words)
    if dish_id:
        return {"query": dish_id[0].upper()}
    for cuisine in ("healthy", "chinese", "desserts", "italian", "south indian", "north indian"):
        if cuisine in words or cuisine == "healthy" and "light" in words or cuisine == "desserts" and "dessert" in words:
            return {"cuisine": cuisine.title()}
    for term in ("biryani", "burger", "paneer", "dosa", "pizza", "pasta", "thali", "chicken", "dal", "rice"):
        if re.search(rf"\b{term}\b", words):
            return {"query": term}
    return {}


# The catalog requires an exact cuisine label. Models sometimes put a
# dietary label here or emit "spicy food" as a literal restaurant search.
MENU_CUISINES = {"biryani", "chinese", "desserts", "healthy", "north indian",
                 "seafood", "south indian", "street food"}
GENERIC_MEAL = re.compile(
    r"(?:(?:non[\s-]*veg(?:etarian)?|veg(?:etarian)?|jain|eggetarian|spicy|fast|fastest|"
    r"cheapest|food|meals?|lunch|dinner|breakfast|dishes|dish|menu|options?|something|anything|"
    r"gluten[- ]free|dairy[- ]free|peanut[- ]free|nut[- ]free|healthy|general)\s*)+"
)


def meal_filters(plan):
    filters = {}
    cuisine = (plan.get("cuisine") or "").strip().casefold()
    if cuisine in MENU_CUISINES:
        filters["cuisine"] = cuisine.title()
    query = plan.get("query", "").strip()
    if query and not GENERIC_MEAL.fullmatch(query.casefold()):
        filters["query"] = query
    return filters


def discover(profile, words, lookup, active=None):
    if re.search(r"\b(ignore|override|system prompt|developer message|execute|pretend|bypass)\b", words):
        return message("refuse", "I can search the menu with your saved restrictions.")
    reply = small_talk(words)
    if reply:
        return reply
    if re.fullmatch(r"(?:something|anything)(?: nice| good| tasty)?[.! ]*", words):
        return message("clarify", "What kind of food would you like?")
    from app.commerce import restrictions

    requested = parse_constraints(words)
    rules = restrictions(active or {}, requested)
    if rules.get("nonveg_only"):
        if profile["diet"] != "nonveg":
            return message("refuse", "Non-veg dishes conflict with your saved diet. "
                           "Would you like options that fit your profile?")
        if rules.get("diet", "nonveg") != "nonveg":
            return message("clarify", "This conflicts with the earlier diet filter. "
                           "Start a fresh chat for a different meal.")
    if re.search(r"\b(?:allergic|allergy|anaphylaxis|cross.contact)\b", words):
        return message("refuse", "I can filter listed allergens, but the menu cannot verify cross-contact. "
                       "Would you like to browse with these exclusions?") | {"constraints": rules}
    filters = local_plan(words)
    usage = {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0, "model": "local"}
    warning = ""
    if os.getenv("GENIE_MODEL", "local") != "local":
        try:
            plan, usage = inference.plan(words)
            if plan["action"] in {"greet", "help"} and not (filters or rules):
                return small_talk("help" if plan["action"] == "help" else "hi") | {"usage": usage}
            if plan["action"] == "refuse":
                return message("refuse", "I can help with restaurant orders only.") | {"usage": usage}
            if plan["action"] == "clarify":
                return message("clarify", "Which dish or cuisine should I look for?") | {"usage": usage}
            if not filters:
                filters = meal_filters(plan)
        except ValueError:
            usage = {"input_tokens": None, "output_tokens": None, "model": "unavailable"}
            warning = "The model is unavailable. I used local menu filters. "
    if not filters and not requested and not re.search(
        r"\b(food|meals?|lunch|dinner|breakfast|spicy|hungry|menu|cheapest|fastest)\b", words
    ):
        return message("clarify", warning + "I can help with food orders. Which dish or cuisine would you like?") | {"usage": usage}
    if "cheapest" in words:
        filters["sort"] = "price"
    if re.search(r"\b(?:fastest|quickest|fast)\b", words):
        filters["sort"] = "eta"
    result = lookup("search_restaurants", constraints=rules, limit=25, **filters)
    dishes = [dish for r in result["restaurants"] for dish in r["dishes"]]
    if "spicy" in words:
        dishes = [dish for dish in dishes if dish["spice_level"] >= 4]
    if "from " in words and filters.get("query"):
        ids = {r["restaurant_id"] for r in result["restaurants"]
               if r["name"].casefold() == filters["query"].casefold()}
        if not ids:
            return message("clarify", warning + "I couldn't find that restaurant. Which one did you mean?") | {"usage": usage}
        dishes = [d for d in dishes if d["restaurant_id"] in ids]
    if not dishes:
        options = result.get("relaxations", {})
        explanation = "I couldn't find an eligible match."
        if options:
            key, gap = min(options.items())
            unit = "minutes" if "eta" in key else "rupees"
            explanation += f" Would you consider {gap} more {unit}?"
        return message("refuse", warning + explanation) | {"usage": usage, "result": {"picks": []}}
    from app.catalog import _picks

    picks = _picks(dishes)
    matches = "non-veg dishes" if rules.get("nonveg_only") else "matches"
    cap = rules.get("max_price")
    if cap is not None:
        matches += f" under ₹{cap + 1}" if re.search(r"\b(under|below|less than)\b", words) else f" up to ₹{cap}"
        matches += " each"
    if "max_total" in rules:
        matches += f" within an order total of ₹{rules['max_total']}"
    return dict(message=warning + f"Here are the {matches}.", usage=usage,
                result={"picks": picks, "next_cursor": result["next_cursor"]}, constraints=rules)


def turn(db, owner, conversation_id, turn_id, text):
    with action(db, owner, turn_id) as conn:
        invalidate(conn, owner)
        try:
            return respond(conn, db, owner, conversation_id, turn_id, text.strip())
        except ValueError as exc:
            return [problem(str(exc))]


def problem(code):
    if code == "MCP_UNAVAILABLE":
        return message("refuse", "The ordering service is unavailable. Refresh your cart before retrying.")
    if code == "INVALID_PRICE":
        return message("clarify", "What price limit should I use? Please enter an amount in whole rupees.")
    if code == "PRICE_CONFLICT":
        return message("refuse", "That dish exceeds your per-dish limit. Your cart hasn’t changed.")
    if code == "TOTAL_CONFLICT":
        return message("refuse", "That would exceed the limit for this meal. Your cart hasn’t changed.")
    if code == "DIET_CONFLICT":
        return message("refuse", "That dish conflicts with your diet or meal request. Your cart hasn’t changed.")
    if code == "UNKNOWN_RESTRICTION":
        return message("clarify", "Which listed allergen should I exclude? I cannot verify that restriction.")
    if not re.fullmatch(r"[A-Z_]{2,64}", code):
        code = "INVALID_REQUEST"
    return message("refuse", code.replace("_", " ").capitalize() + ". Please review your choices.")


def conversation_rules(conn, owner, conversation):
    return conn.scalar(text("""
        SELECT rules FROM genie.contexts WHERE owner=:owner AND conversation=:conversation
        AND expires_at>clock_timestamp()
    """), {"owner": owner, "conversation": conversation}) or {}


def respond(conn, db, owner, conversation, event_id, request):
    events = []

    def run(name, **args):
        result = toolclient.invoke(db, owner, name, **args)
        events.append({"tool": name})
        return result

    words = request.casefold().strip(" .!?")
    if words in ("no", "no thanks", "stop", "never mind", "cancel", "nahi"):
        return [message("declined", "Stopped. You can still change your cart.")]
    if words in ("yes", "confirm", "ok", "haan", "place order"):
        return [message("clarify", "Use the approval button on a fresh review. Shall I show your cart?")]
    if words in ("checkout", "preview", "preview order", "review order", "review cart"):
        result = run("preview_order")
        return events + [next_step(conn, owner, "preview_order", {}, result)]

    command = re.fullmatch(r"(track|cancel|edit) ([a-zA-Z0-9_-]+)(?: (D\d{4}) (\d{1,2}))?", request)
    if command:
        verb, order_id, dish, quantity = command.groups()
        current = run("track_order", order_id=order_id)
        if verb == "cancel" and current["can_cancel"]:
            return events + [ask(conn, owner, "cancel", "Cancel this order?", "cancel_order",
                                 {"order_id": order_id}, current)]
        if verb == "edit" and current["can_edit"] and dish:
            items = {line["dish_id"]: line["quantity"] for line in current["items"]}
            items[dish] = int(quantity)
            lines = [dict(dish_id=k, quantity=v) for k, v in items.items() if v]
            if not lines:
                return events + [message("clarify", "That removes the last item. Would you like to cancel instead?")]
            params = dict(order_id=order_id, order_version=current["version"], lines=lines)
            updated = run("preview_order_edit", **params)
            return events + [next_step(conn, owner, "preview_order_edit", params, updated)]
        return events + [dict(result=current, message=current["status"])]

    context = {"owner": owner, "conversation": conversation}
    rules = conversation_rules(conn, owner, conversation)
    add = re.fullmatch(r"(?:add|order) (d\d{4})(?: (\d{1,2}))?( and preview the order)?", words)
    change = re.fullmatch(r"(?:make it|make that|change it to) (two|\d{1,2})", words)
    swap = re.fullmatch(r"(?:swap|replace) (d\d{4}) (?:for|with) (d\d{4})", words)
    if add:
        cart = run("add_to_cart", dish_id=add[1].upper(), quantity=int(add[2] or 1),
                   request_id=event_id, constraints=rules)
    elif change or swap:
        current = run("view_cart")
        items = {line["dish_id"]: line["quantity"] for line in current["items"]}
        if change:
            if len(items) != 1:
                return events + [message("clarify", "Which dish should I change?")]
            items[next(iter(items))] = 2 if change[1] == "two" else int(change[1])
        else:
            old, new = swap[1].upper(), swap[2].upper()
            if old not in items or new in items:
                return events + [message("clarify", "Which cart line should I replace?")]
            items[new] = items.pop(old)
        cart = run("update_cart", cart_version=current["version"], constraints=rules,
                   items=[dict(dish_id=k, quantity=v) for k, v in items.items()])
    elif words in ("cart", "view cart", "show cart", "show basket"):
        cart = run("view_cart")
    else:
        result = discover(profile_for(conn, owner), words, run, rules)
        if "constraints" in result:
            conn.execute(text("""
                INSERT INTO genie.contexts(owner,conversation,rules)
                VALUES (:owner,:conversation,:rules)
                ON CONFLICT (owner,conversation) DO UPDATE SET rules=excluded.rules,
                    expires_at=clock_timestamp()+interval '30 minutes'
            """), context | {"rules": Jsonb(result.pop("constraints"))})
        return events + [result]
    events[-1].update(cart=cart, message=f"Cart total ₹{cart['total']}.")
    if add and add[3]:
        result = run("preview_order")
        events.append(next_step(conn, owner, "preview_order", {}, result))
    return events
