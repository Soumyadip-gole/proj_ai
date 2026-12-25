# HTTP and MCP contract

The [AI Engineer Build brief](https://indiaaiopen.acciojob.com/aiopen/) defines the judge flow. The server publishes eight required tools and three extensions. [Transport models](../app/transport.py) generate the schemas returned by `tools/list`. All amounts are integer INR. Timestamps use ISO 8601 and durations are in minutes unless stated otherwise.

## Test identity

[Public app](https://twiggy-genie-x272.onrender.com/), [exact MCP endpoint](https://twiggy-genie-x272.onrender.com/mcp) and [release instructions](DEPLOYMENT.md). Tool protocol requests use POST and a bearer. Opening the endpoint in a browser without credentials will return 401.

Send a JSON request to the API origin. Each successful call creates a fresh simulated customer with an empty cart, even when the body is identical. Save the token privately. A second request starts a separate test.

```http
POST /api/eval/token HTTP/1.1
Content-Type: application/json

{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
```

HTTP 200 returns only the following object with caching disabled.

```json
{"token":"<opaque bearer token>"}
```

- Required fields are `city`, `diet` and `allergens`. Use Bengaluru, Mumbai, Delhi, Hyderabad, Chennai or Pune. City matching ignores case and accepts Bangalore, Bombay, New Delhi, Madras and Poona.
- Choose `veg`, `jain`, `eggetarian` or `nonveg`. Use an empty array or up to 20 listed allergens from `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy` and `tree_nut`. The profile endpoint normalizes plurals such as peanuts and tree nuts. Use canonical values for tools.
- Omit `budget` for unlimited spending. If present, send a positive integer up to 2,147,483,647. An explicit null fails validation.
- Tokens last one hour and authorize MCP only. Token issuance, signup, demo access and login share a 120-request limit per source IP per minute. Judge access requires no email, browser session or model key.

## Connect a judge client

Choose Streamable HTTP at the exact path `/mcp`. Send `Authorization: Bearer <token>` on every request. Initialize with the SDK, then use `tools/list` and `tools/call`. Send JSON via POST and accept both `application/json` and `text/event-stream`. The server uses stateless JSON responses, limits bodies to 65,536 bytes and checks the host and any supplied origin against loopback and `APP_ORIGIN`. A missing or invalid bearer returns 401. Authenticated GET and DELETE return 405.

For a first order, call `search_restaurants` with `{}`, select an open result and pass its `restaurant_id` to `get_menu`. Pass an eligible `dish_id` to `add_to_cart`, check `view_cart`, then call `preview_order` with `{}`. Follow the [approval steps](#approval-and-retries). Use the returned `order_id` for `track_order` and, if requested, `cancel_order` while `can_cancel` is true.

## Tools

A question mark marks an optional field. Input objects reject extra fields and coercion of strings to numbers. IDs are nonempty strings of up to 128 characters. A selection is `{"dish_id":"D0001","quantity":1}`. Quantities are 1–20 per distinct dish, with at most 25 distinct dishes at one restaurant. Always take IDs and versions from the response for the current owner.

| Required name | Arguments | Result |
| --- | --- | --- |
| `search_restaurants` | Optional browsing filters | Open restaurants with eligible dishes, first-page picks and paging fields |
| `get_menu` | `restaurant_id` and optional browsing filters | `restaurant_id`, `is_open`, filtered `dishes` and paging fields |
| `add_to_cart` | `dish_id`, `quantity?` (default 1), `request_id?`, `constraints?` | Cart after adding that quantity |
| `view_cart` | `{}` | Cart |
| `preview_order` | `budget_review_id?` | Preview or budget review |
| `place_order` | `confirmation_id`, `extra_confirmation_id?` | Receipt or second confirmation challenge |
| `track_order` | `order_id` | Current receipt |
| `cancel_order` | `order_id` | Cancelled receipt if still eligible, including a repeated cancellation |

| Extension | Arguments | Result |
| --- | --- | --- |
| `update_cart` | `cart_version`, `items` (full selection array), `constraints?` | Replaces the whole cart atomically. An empty array clears it and its constraints. |
| `preview_order_edit` | `order_id`, `order_version`, `lines` (full nonempty selection array), `budget_review_id?` | Edit preview or budget review. Use the tracked receipt's `version`. |
| `confirm_order_edit` | `confirmation_id`, `extra_confirmation_id?` | Revised receipt with the same order ID or second confirmation challenge |

### Search and eligibility

- Filters include `query` (up to 200 characters), `cuisine` (100), `veg` (boolean), `max_price`, `min_rating` (0–5), `max_eta_minutes`, `exclusions` (up to 20 allergen values), `constraints`, `sort` (`best`, `price`, `eta`), `cursor` and `limit` (1–25, default 10). Rating filters apply to restaurants in search and dishes in menus. A false `veg` filter selects eligible egg and nonveg dishes.
- `constraints` accepts `diet`, `nonveg_only` (true), `allergens`, `max_price`, `max_total` and `max_eta_minutes`. Amounts and time caps are positive integers. A nonveg profile allows every category. Explicit non-veg requests use `nonveg_only`. Under ₹500 means `max_price: 499` per serving. Under ₹500 total means `max_total: 499` for the whole meal. Search compares each dish with the limits. Cart writes check quantities and the resulting total. Forward constraints on writes to preserve them. Later writes can tighten cart limits. Saved profile checks also apply to direct IDs.
- Search pages count restaurants, menu pages count dishes. Pass `next_cursor` as `cursor` with the same filters until it is null. When nothing matches, `relaxations` can report the minimum increase in INR or minutes for a single flexible limit. Ask before changing it. Diet and allergen exclusions always apply.
- Restaurant fields include `restaurant_id`, `name`, `cuisine`, `rating`, `is_open` and `dishes`. Each dish includes `dish_id`, `restaurant_id`, `name`, `price`, `rating`, `spice_level`, `veg_type`, `jain_friendly`, `allergens`, `prep_minutes`, `travel_minutes` and `eta_minutes`. Each pick has a `dish` and a `reason` of `best`, `cheapest_remaining` or `fastest_remaining`.

### Approval and retries

1. A cart has `version`, `restaurant_id`, `items`, `total`, `eta_minutes` and optional `blocked`. Each line has `dish_id`, `name`, `quantity`, `unit_price` and `line_total`. A blocked cart can show empty items while retaining its version. Use that version to replace or clear the cart.
2. If the saved budget is exceeded, the preview tool returns `BUDGET_REVIEW` with `budget`, `total` and `budget_review_id`. Ask for a one-time exception, then repeat the same preview with that ID. Hard meal limits still apply.
3. Show the preview's `lines`, `address`, `total`, `eta_minutes`, `expires_at` and `requires_second_confirmation`. Edits also include `previous_lines`, `previous_total` and signed `difference`. Collect explicit approval before calling the corresponding placement or edit tool with `confirmation_id`. Reviews expire after five minutes or at the original edit cutoff, whichever applies first.
4. Strictly above ₹2,000 the first call returns `SECOND_CONFIRMATION_REQUIRED` with `total` and `extra_confirmation_id`. Ask separately about that amount and repeat the call with both IDs. These two review codes are successful structured results. Only a receipt establishes completion. External clients collect consent. The server validates the review, owner and snapshot but cannot verify the external conversation.
5. A receipt includes cart fields plus `order_id`, `placed_at`, `estimated_delivery_at`, `status`, `edit_until`, `can_edit` and `can_cancel`. Only `PLACED` allows edits or cancellation, strictly before placement plus 120 seconds. An edit preserves that deadline. Subsequent states are `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY` and `DELIVERED`. Cancellation ends in `CANCELLED`.
6. Retry an additive write with the same `request_id` and identical arguments to get the stored result. Reusing that key with changed arguments yields `REQUEST_CONFLICT`. Without a key, inspect the cart before retrying. Retrying a completed confirmation with matching IDs returns the order's current state. A stale version requires another read and fresh review.

### Errors

Read tool failures from `isError: true` and `structuredContent` with `code` and `message`. Examples include `INVALID_ARGUMENTS`, `DIET_CONFLICT`, `ALLERGEN_CONFLICT`, `STALE_CART`, `STALE_PREVIEW`, `EXPIRED_PREVIEW` and `ORDER_LOCKED`. Keep transport and JSON-RPC failures separate. HTTP application errors typically use `{"error":{"code":"...","message":"..."}}`. Malformed JSON returns 400, schema errors 422, expired sessions 401, denied origins 403, state conflicts 409, throttling 429 and service failures 503.

## Web interactions

Browser writes require the application Origin. Login issues a Secure, HttpOnly, SameSite=Strict session cookie valid for one hour. All paths below start with `/api`.

| Method and path | Request | Response |
| --- | --- | --- |
| POST `/auth/signup`, `/auth/login` | `email`, `password` (8–256 characters) | `profile` or null inside the response object, or HTTP 202 with `confirmation_pending: true` |
| POST `/auth/demo` | Same-origin request, empty object | New simulated customer with a separate profile, private cart and one-hour web cookie. HTTP 200 returns `profile`. Replaces any previous browser session. |
| POST `/auth/logout` | Current session | `signed_out: true` |
| GET `/profile` | Session | Profile or 404 if setup is incomplete |
| PATCH `/profile` | Full profile plus `address`, `lat`, `lng`, `version` (0 on creation) | Saved profile with new version. Reload on `STALE_PROFILE`. |
| POST `/tools/{tool}` | Tool arguments and optional `conversation_id` | Only search, menu, add, cart view, cart replacement and tracking are available. The conversation supplies active constraints when browsing or changing the cart. |
| POST `/chat` | `conversation_id`, unique `turn_id`, `text` (1–600 characters) | Server-sent events with tool names, messages, results and pending approval actions as applicable |
| POST `/approvals` | `pending_action_id`, unique `event_id`, boolean `approved` | Next review stage, receipt or decline. An identical completed retry returns the saved response. |
| GET `/orders` | Session | `orders` with the latest ten receipts at most |
| GET `/orders/stream` | Session | Owner-only order snapshots over server-sent events |

Chat and approval actions share a limit of 24 events per owner in a rolling minute. IDs are 1–128 characters. A new chat turn or direct web cart change invalidates outstanding actions. Use a separate button event for every approval. The server keeps MCP confirmation IDs out of review cards.

Public `GET /api/health` returns HTTP 200 with `{"status":"ok"}`. HEAD returns the same status without a body. Both disable caching, require no credentials and skip the database and model. [Monitor setup](DEPLOYMENT.md#uptime-monitoring).

Public `GET /health` returns catalog counts. `GET /api/restaurants/{restaurant_id}/menu` accepts `diet` and repeated `allergens` for anonymous browsing. Customer eligibility comes from authenticated tools.

## Order stream

Open `GET /api/orders/stream` with a current session. Each data event replaces the order list, newest first. Initial connection and reconnection receive a snapshot. Close on an `expired` event and sign in again. An unauthenticated request returns 401. The server calculates delivery times and edit cutoffs.

References: [MCP transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) · [MCP tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).
