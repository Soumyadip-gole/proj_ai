# Twiggy Genie architecture

The [live app](https://twiggy-genie-x272.onrender.com/) serves React, FastAPI, Streamable HTTP MCP and SSE from a single Render service. See [deployment](docs/DEPLOYMENT.md), [requirements](REQUIREMENTS.md) and [API](docs/API.md).

## Live runtime

A browser has either a Supabase-verified web session or an independent demo identity with a simulated address. Both use an opaque Secure and HttpOnly session cookie. A demo generates a new owner and cannot choose someone else’s ID. The judge creates a distinct evaluation bearer. Web chat uses a session-linked internal bearer to run MCP.

The hosted planner uses `gemini/gemini-3.1-flash-lite`. It supplies a read-only meal proposal to Python. An explicit instruction or eligibility constraint takes priority over inferred filters. Tool arguments are validated before invoking HTTP MCP. The server drops generic meal queries and invalid cuisine labels. An unavailable provider triggers an explicit warning and local search. No model response can approve a transaction. A cart edit is a versioned mutation. A placed-order edit is a separate preview and approval with its original deadline.

## System diagram

```mermaid
flowchart TD
  Browser[Genie web app] -->|session cookie and user actions| Web[Web API and chat controller]
  Web -->|meal request text| AI[Model adapter]
  AI -->|structured meal plan| Web
  Web -->|server MCP client| MCP["/mcp"]
  Eval["POST /api/eval/token"] --> Identity[Identity and profile]
  Judges[Inspector and judge clients] -->|bearer| MCP
  MCP --> Identity
  MCP -->|validated tool call and principal| Service[Commerce application services]
  Web -->|profile updates| Identity
  Service --> Rules[Eligibility, ranking and order rules]
  Service --> Repo[Transaction and query adapters]
  Identity --> DB[(PostgreSQL)]
  Repo --> DB
  Seed[Verified JSON import] --> DB
  Web -->|stream and cart updates| Browser
```

Use Python 3.13 and FastAPI for one backend. Serve the built React client and API on one HTTPS origin with Uvicorn. Mount the official Python MCP SDK's Streamable HTTP app at /mcp and manage its lifetime in the parent ASGI app. Test the exact path without redirects or a doubled prefix. Use Pydantic for tool inputs and results, SQLAlchemy with Psycopg 3 for PostgreSQL, and Alembic for migrations. Keep a separate database session per request and a short transaction per write.

Supabase Auth verifies registered customers. Reviewers can start a separate simulated identity. Gemini Flash-Lite proposes structured meal searches on Render. The server enforces profile restrictions, tool authorization and order approvals. Groq is an alternate adapter. Direct MCP calls work without a model.

## Ownership of decisions

| Module | Owns | Boundary |
| --- | --- | --- |
| Identity | Web sessions, evaluation tokens, addresses and saved restrictions | Resolve the principal per request. Restrict profile updates to the owner's explicit settings action. |
| Catalog | Verified seed, city search, menu projection, eligibility and ETA | Free text can be displayed as escaped data. Only structured facts determine commerce decisions. |
| Cart and checkout | Quantity changes, pricing, budget reviews, confirmations and transactions | Both clients use the same commands. Never trust totals or restriction flags from a model. |
| Orders | State progression, edit deadline, cancellation and history | Read a server clock and lock the order for changes. |
| MCP adapter | Tool discovery, schemas, authentication, errors and safe response fields | Stateless HTTP requests. No client-specific implementation of ordering rules. |
| Genie | Conversation references, streaming, tool selection and approval UI | The server drives approval from a real user event. The model proposes bounded actions. |
| Evaluation | Fresh profiles, scripted conversations, assertions and measured usage | Run through the deployed interfaces. Keep the answer key outside the model context. |

Organize by feature under the planned src directory: identity, catalog, cart, orders, mcp, genie and web. Place shared schemas at the transport boundary. Pass the current principal, clock and transaction explicitly. Keep ranking and policy functions independent of HTTP and SQL. Handlers validate input, call a use case and shape the result. Use a real database for concurrency tests and a controlled clock for simulator tests.

## Database decision

Keep PostgreSQL as the single database. The verified catalog has 120 restaurants and 3,000 dishes. Each dish belongs to one restaurant. Store each dish once, index restaurant_id and enforce the reference with a foreign key. Use a text array for the small allergen list and JSONB for immutable preview details. Keep prices, owners, versions, states and deadlines in typed columns.

MongoDB would suit a menu read that loads all 25 dishes as one restaurant document. It also supports transactions across documents. The deciding case here is checkout. Two requests may hold different valid previews for one cart. Locking the cart row and checking its version ensures only one placement consumes that cart. A unique constraint on preview ID alone would miss this case. PostgreSQL can commit the receipt, order lines, event and cart reset in the same transaction. A second datastore would add deployment and recovery work for a small catalog.

For an edit waiting on another writer, take the owner-scoped order lock with SELECT FOR UPDATE and then check clock_timestamp() against edit_until. PostgreSQL now() reflects transaction start and could admit a late edit after a lock wait. Add a real PostgreSQL test that starts before the cutoff, blocks on the row and resumes after it. The edit must fail without changing confirmed lines.

## Data model

| Record | Keys, relationships and relevant fields |
| --- | --- |
| Users, web sessions, evaluation tokens | User records and server-managed sessions. Evaluation and internal MCP credentials reference one user, scope and expiry. Store only token digests. Revoke internal access on logout. |
| Profiles | One per user, address label, city, latitude, longitude, diet, allergen set, optional budget and version. Increment version on changes. |
| Restaurants and dishes | Original restaurant and dish IDs, city, cuisine, coordinates, rating, is_open, price_band and menu facts. Index restaurant by city and dishes by restaurant. Keep raw descriptions outside agent views. |
| Conversations | Owner, current referents, request constraints, pending question and current approval stage. Keep history scoped and bounded. |
| Carts and cart lines | One active cart per owner, restaurant, version and active request constraints. Unique cart plus dish, positive quantity. |
| Previews | Owner, purpose, cart or order ID and version, profile version, quoted snapshot, budget decision, confirmation stage, expiry, consumption and receipt reference. |
| Orders and order lines | Owner, restaurant, version, placement time, edit deadline, state, estimated delivery, delivery snapshot and line snapshots including price. |
| Order events and request receipts | Ordered sequence per order with timestamps and changes. Unique owner, action and request key for deduplication. Store the original result and payload fingerprint. |

Use foreign keys and uniqueness constraints. Keep money in integer rupees and timestamps in UTC. Include owner in every private lookup, including conversation history and edit drafts. Never infer ownership from a model argument. Seed by original IDs in a transaction, verify counts and restaurant references, and preserve users and orders on repeat deploys.

## Web screens

On desktop place the conversation and tool trace alongside a persistent cart. Show the address and active constraints above results. On narrow screens use a compact summary opening a full-height cart with the total and approval controls visible. Put edit and cancellation actions beside tracking. Support keyboard approval, screen-reader labels and text status updates. Avoid announcing the countdown every second.

## Search and ETA

1. Retrieve open restaurants in the user's city. Match typed cuisine and dish filters. Apply restrictions before scoring, then price, rating and ETA limits. Check the extended cart total when recommending additions. Support direct ID lookup with a clear unavailable reason.
2. Derive travel minutes from the great-circle distance between the restaurant and delivery location. Use an explicit simulation assumption of 20 km/h, rounded up to the next minute. A city-only profile uses a deterministic city reference point derived from the mean restaurant coordinates in that city.
3. Quote two minutes for the edit window plus the longest prep time in the cart plus travel. Show the two-minute hold separately. Use the same calculation for search, preview and checkout. Recalculate an edit using only the time remaining in the original hold.
4. Rank eligible items deterministically by requested matches, rating and ID. Select the three options specified in [recommendations](REQUIREMENTS.md#conversation-and-recommendations). Generate explanations from computed fields. The model never sees a full raw restaurant record.

## From request to receipt

- The web server authenticates a session, derives a short-lived user-scoped MCP credential and invokes the same remote tools via the SDK client. The browser gets sanitized events. Keep credentials and approval IDs out of the model's chat history.
- Store user restrictions and active request constraints server-side. Explicit exclusions and amounts must survive subsequent calls. Parse common restrictions independently of model suggestions. Clarify uncertain restrictions before mutating. Resolve references from the latest verified selection and cart version.
- Use a bounded loop, initially eight calls per turn with a timeout and duplicate-action detection. Distinguish asking, searching, editing, awaiting approval and tracking. Re-read the cart after an uncertain write. Stop on unresolved ambiguity. Never display a successful order without a receipt.
- Preview issues a five-minute ID tied to the owner, purpose, profile, address, cart version, exact lines, prices, total and restrictions. An edit preview expires no later than the order's edit deadline. The web app renders the preview from trusted values. Only a fresh affirmative user turn or button for that displayed version can trigger placement. Require an independent second action above INR 2,000.
- For external MCP clients the caller handles the user's affirmative action. The server enforces preview validity, the additional high-total challenge and all profile rules. It cannot attest to the external conversation. Do not block the judges on a separate Genie browser session.
- In one short database transaction lock the owner-scoped records in a consistent order, recheck time, version, profile, eligibility, availability, prices and approval stage. Consume the preview, create the order, record the event and clear the cart atomically. Two different previews of the same cart cannot both succeed. Return the prior receipt for an identical completed retry. Reject altered, stale or foreign requests. Keep model calls outside transactions.

## Simulator and the edit race

```mermaid
stateDiagram-v2
  [*] --> PLACED
  PLACED --> PLACED: confirmed edit before 120s
  PLACED --> CANCELLED: owner cancels before 120s
  PLACED --> ACCEPTED: 120s elapsed
  ACCEPTED --> PREPARING: kitchen starts
  PREPARING --> OUT_FOR_DELIVERY: prep done
  OUT_FOR_DELIVERY --> DELIVERED: travel done
  DELIVERED --> [*]
  CANCELLED --> [*]
```

Compute transitions from persisted server timestamps on reads and writes. Record due transitions once, in sequence, even after a restart. At 120 seconds accept, then start preparing after a short simulated handoff included in prep. Use the quoted prep and travel to calculate subsequent boundaries. Server-sent events reuse this same timeline. A reconnect reconstructs due states from database time.

For an edit, create a proposed replacement snapshot beside the current order. Lock and re-read the order, check database wall time after taking the lock, compare the version and require a fresh preview. Only one edit or cancellation can win against that version. Update the original receipt and version, preserve prior lines in history and keep placed_at and edit_until fixed. If the window closes, discard the draft and return the current receipt. Client clock changes cannot extend it.

## Security and operations

- Exclude free-form descriptions during projection for every model and tool response. Treat names and model text as plain data. Never execute embedded links or markup. Allow only registered tools and validated fields. Do not grant the model arbitrary network access, credentials, address editing or the ability to approve its own requests.
- Use HTTPS, restricted origins, protected session cookies, anti-CSRF checks on cookie writes and per-user authorization. Separate test identities from chat billing. Limit request sizes, pagination, quantities, model calls and spend. Redact addresses, secrets, approval IDs and sensitive profile data from telemetry.
- Deploy one always-available FastAPI service with managed PostgreSQL in the same region. Use a single origin for the web UI and MCP, persistent storage and an HTTPS endpoint that preserves streams. Test cold starts, restarts, quota exhaustion and access in incognito before locking the link. Keep the model replaceable. Direct commerce tools work during a model outage.
- Render stores the PostgreSQL DSN, Supabase URL and publishable key, GENIE_MODEL and the active provider key. APP_ORIGIN comes from the HTTPS service address. MCP_BASE_URL points to the same Uvicorn process over loopback.
- Log request ID, tool, result code, duration and model usage. Use a server time source for the edit window. Check health and a synthetic read-only search during the judging window. Revert a broken release to the last tested build with compatible migrations.

## Trade-offs and release checks

A single process reduces deployment work and keeps transactions together. Calling MCP over HTTP adds latency but exposes client drift early. Simulated ETA is repeatable and cannot predict live traffic. A two-minute hold makes editing predictable at the cost of two extra minutes. A time-derived simulator eliminates a worker but records transitions when observed. Saved profile protections persist across clients. A free-text restriction unknown to an external client cannot be inferred by the server unless forwarded.

The official SDK passed public discovery, menu and order calls on the hosted endpoint. A separate hosted email test, free-service availability and the competition walkthrough remain in the [release checklist](docs/PLAN.md#release-checklist).

Sources: [Python MCP SDK](https://github.com/modelcontextprotocol/python-sdk), [PostgreSQL row locks](https://www.postgresql.org/docs/current/explicit-locking.html), [PostgreSQL time functions](https://www.postgresql.org/docs/current/functions-datetime.html), [MongoDB atomicity](https://www.mongodb.com/docs/manual/core/write-operations-atomicity/), [Gemini tool calling](https://ai.google.dev/gemini-api/docs/function-calling), [OWASP prompt injection prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html).

## Order event delivery

An order change and its history entry commit together. A new event calls PostgreSQL pg_notify in that transaction. The only payload is a hashed owner routing key. A rolled-back change produces no signal. Each FastAPI process uses one dedicated session connection for LISTEN, separate from the request pool.

The Orders view opens a same-origin EventSource. FastAPI resolves the web session and emits only that owner's latest ten receipts. Browser commands still pass through commerce and MCP. Feed wake-ups cannot place, edit or cancel an order. A wake-up loads the current records from PostgreSQL, so losing a signal does not lose the order. The listener resynchronizes after a reconnect. The stream checks session expiry and the next simulated transition on the server, with a 15-second maximum recovery interval.

This is an event-driven customer view of a simulator. Restaurant staff access would require a separate restaurant membership model and venue-scoped authorization. Each receipt carries a restaurant ID. Orders are never served directly through the anonymous Data API.
