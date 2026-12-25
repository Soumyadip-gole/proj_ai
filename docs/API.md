# HTTP and MCP contract

Source: [live brief](https://indiaaiopen.acciojob.com/aiopen/). Freeze the test route, profile vocabulary, bearer auth, MCP path, tool names and preview dependency. The parameter designs below are project choices where the brief is silent. Verify them against Inspector and any published examples before release.

## Test identity

`POST /api/eval/token` accepts application/json without prior login. Each valid call, including a repeated identical request, creates a new isolated user with an empty cart. Return HTTP 200 with only a token. Document this example in the README.

```http
POST /api/eval/token HTTP/1.1
Content-Type: application/json

{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
```

```json
{"token":"<opaque bearer token>"}
```

- Accept diet values `veg`, `jain`, `eggetarian`, `nonveg`. Validate city against the six cities, canonicalize case and common aliases. Accept an empty allergen list. Map peanuts to peanut and tree nuts to tree_nut. Keep the two categories separate. Reject unknown values explicitly. If budget is omitted, use no default limit. Accept positive integer INR when supplied.
- Restrict these identities to simulated data and MCP. No model quota, admin access or other users' data. Rate-limit creation, tolerate judge bursts and document token expiry. Do not silently retry token creation.
- Serve Streamable HTTP at `/mcp`. Require `Authorization: Bearer <token>` on each request. Validate Origin when present. Support MCP initialization, tools/list and tools/call with SDK negotiation. Support JSON POST responses. For stateless operation without an independent SSE stream, GET returns 405. Exercise a real MCP Inspector session over HTTPS. Document this bearer integration for the judges.

## Tools

Each row describes a typed input object and a typed success result. A question mark indicates optional input. Use a shared runtime schema for validation, generated inputSchema/outputSchema and contract tests. Never accept client-supplied identities, totals, prices, approval flags that waive checks or arbitrary URLs. Amounts are integer INR at the tool boundary. Times are UTC ISO strings and durations are minutes.

| Required name | Input | Success |
| --- | --- | --- |
| `search_restaurants` | query?, cuisine?, veg?, max_price?, min_rating?, max_eta_minutes?, exclusions?, sort?, cursor?, limit? | restaurants with ID, name, cuisine, rating, open flag and eligible dish summaries, picks, next_cursor |
| `get_menu` | restaurant_id, same optional dish filters and paging | restaurant ID, is_open, eligible dishes, next_cursor |
| `add_to_cart` | dish_id, quantity (default 1), request_id? | Cart |
| `view_cart` | empty object | Cart, including an empty items list for new users |
| `preview_order` | empty object for standard checkout | Preview containing confirmation_id, total, lines, ETA, expires_at, requires_second_confirmation |
| `place_order` | confirmation_id, extra_confirmation_id? | Order receipt or a high-total challenge |
| `track_order` | order_id | Order with server status, edit_until, can_edit, can_cancel and ETA |
| `cancel_order` | order_id | Cancelled receipt or a state conflict |

- Dish summary includes dish_id, restaurant_id, name, price, rating, spice_level, veg_type, jain_friendly, allergens and eta_minutes. Use stable IDs for tool calls. Paginate by an opaque cursor tied to filters and sort, default 10, maximum 25. Show only a small subset in chat.
- Cart includes version, restaurant_id, items with dish_id, name, quantity, unit_price and line_total, total and eta_minutes. Order includes order_id, version, items, total, placed_at, status and estimated_delivery_at. No saved address, raw description or credential in search results.
- Proposed additive tools: `update_cart` accepts cart_version and the desired list of dish IDs and quantities for atomic edits. `preview_order_edit` accepts order_id, order_version and proposed lines, returning a Preview with differences. `confirm_order_edit` accepts the edit confirmation and optional extra confirmation, returning the revised Order. Separate placement and edit IDs by purpose. Never require an extension for the standard judge flow.
- For a total above INR 2,000, the first valid placement call returns a structured SECOND_CONFIRMATION_REQUIRED challenge with the exact amount and extra_confirmation_id. The caller asks again and submits both IDs on a new call. The challenge creates no order. Bind both IDs to one preview and expiry. A retry without the second ID repeats the same challenge. Apply the same rule to edits.
- A budget overrun blocks preview until explicit consent to the quoted amount. Proposed extension: return a short-lived budget review ID with the cart conflict and accept it on a subsequent preview after approval. Bind to the exact cart and amount. Never change saved preferences. An external client is responsible for showing prompts and collecting user responses. An MCP token and a preview ID alone cannot establish what someone saw.

### Request restrictions across tools

Use an optional constraints object on search, menu and cart mutations for diet narrowing, extra allergens, per-dish price, order limit and requested ETA. An explicit non-veg request sets nonveg_only to true. The nonveg profile alone allows every category. For “under ₹500” set max_price to 499 and compare against each unit price regardless of quantity. An explicit “under ₹500 total” sets max_total to 499. Saved profile budgets apply to the checkout total and require separate consent for an overrun. Persist active cart restrictions through successive edits. Save a change in an order-specific limit only on a user action. A client that only supplies dish_id still receives every saved profile check. Provide an optional budget_review_id on preview_order for a previously quoted overrun. Do not expose a bypass switch.

### Typical judge session

Issue the example token, initialize MCP with that bearer, then list tools. Search within Bengaluru, get_menu for R001, add_to_cart for D0001 with quantity 1, and view_cart. Call preview_order with an empty object. Display the returned total, wait for approval and pass the returned confirmation_id to place_order. Use the resulting order_id with track_order and cancel_order before the cutoff. Substitute live IDs only when the server reports that a fixture has changed.

## Web interactions

Proposed same-origin routes for the web app. Session cookies authorize the browser. Restrict evaluation bearers to MCP. The internal evaluation runner may invoke the same Genie controller using a dedicated test principal and its own model budget.

| Route | Request | Result |
| --- | --- | --- |
| /api/auth/* | FastAPI registration, login, logout and session requests | Session or safe authentication error |
| GET /api/profile | Current session | Saved profile and version |
| PATCH /api/profile | Version and validated address, diet, allergens or budget changes | New profile version and any cart conflicts |
| POST /api/chat | Conversation ID, unique turn ID and user text | Stream of sanitized text, tool summaries, cart snapshots, preview cards, receipts or errors |
| POST /api/approvals | Pending action ID, unique event ID and user decision | Updated review stage, receipt or declined result |

Require a fresh turn ID per user action. Reusing an event ID cannot advance a second confirmation. The browser can refresh a cart or track an order through a session-scoped server proxy limited to read-only MCP calls. Publish actual route schemas during implementation.

## Web boundary and failures

Use cookie sessions for web sign-up/login/logout and owner-scoped profile reads and edits. The server mediates chat, approval actions and tracking. No provider credential goes to the browser. The first implementation slice must publish schemas for these internal routes alongside handlers. Keep customer tool access independent of model availability.

- Reject invalid types, extra properties and unreasonable quantities. Distinguish invalid JSON (400), invalid profile (422), missing/invalid credentials (401), rate limit (429) and service outage (503). Use `{"error":{"code":"...","message":"..."}}` for HTTP application errors. Preserve the MCP protocol's own errors for malformed requests and unknown tools.
- Return domain failures as tool results with isError true and a safe code/message. Examples include DIET_CONFLICT, ALLERGEN_CONFLICT, RESTAURANT_CLOSED, BUDGET_REVIEW, STALE_PREVIEW, EDIT_WINDOW_CLOSED and ORDER_LOCKED. Hide another user's resource behind the same unavailable response as a missing one. No raw database errors or secrets.
- Never automatically repeat an additive write without a stable request_id. For keyed writes claim (owner, action, key) atomically with the payload fingerprint and outcome. Return the original receipt on identical retries and a conflict on different payloads. Retain keys for at least the full retry window. An identical cancellation retry returns the cancelled receipt. Use the preview ID for placement deduplication. A consumed ID cannot create a new order.

References: [MCP transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports) · [MCP tools](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).

## Order stream

Open GET /api/orders/stream with a current web session cookie. The response uses text/event-stream with private cache controls. Each data event contains an orders array in descending placement order. Replace the displayed list on each message. Initial connection and reconnection receive a snapshot. The event named expired instructs the client to close the stream and sign in again. An unauthenticated request returns 401. Delivery times and edit cutoffs come from the database. The browser cannot advance order state.

GET /api/orders returns up to ten receipts. POST /api/tools/{tool} with a JSON argument object permits search, menu, cart reads, direct cart changes and tracking. Only an explicit POST /api/approvals decision on a pending server action may place or amend a browser order.
