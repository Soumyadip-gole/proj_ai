# Twiggy Genie architecture

**FastAPI serves the React client and MCP endpoint from one Render web service.** Supabase runs PostgreSQL and handles email authentication. Gemini interprets meal searches. Python checks what the customer can order, calculates the quote and verifies approval before saving a simulated order.

[Open the app](https://twiggy-genie-x272.onrender.com/) · [Run the service](docs/DEPLOYMENT.md) · [Inspect the API](docs/API.md) · [Review evaluation results](README.md#release-evaluation)

## Where each request goes

```mermaid
flowchart LR
    Browser["Browser"]
    Client["Judge or external assistant"]
    subgraph Render["One Render web service"]
        UI["React assets"]
        Web["FastAPI web routes"]
        Chat["Genie controller"]
        Tools["Streamable HTTP /mcp"]
        Rules["Catalog and commerce"]
        Feed["Order event stream"]
    end
    subgraph Supabase["Supabase"]
        Login["Auth"]
        DB[("PostgreSQL")]
    end
    AI["Gemini meal planner"]
    UI -->|HTML, JS and CSS| Browser
    Browser -->|HTTPS and session cookie| Web
    Web -->|Email and password| Login
    Web -->|Chat and approvals| Chat
    Chat <-->|Meal text and search plan| AI
    Web -->|Browse and cart buttons| Tools
    Chat -->|Internal MCP client| Tools
    Client -->|POST /api/eval/token| Web
    Client -->|Bearer token| Tools
    Tools -->|Validated arguments and owner| Rules
    Rules -->|Read and write| DB
    Web -->|Sessions and profiles| DB
    Chat -->|Constraints and pending actions| DB
    Feed -->|Reload customer receipts| DB
    DB -->|Committed order notifications| Feed
    Feed -->|Server-sent events| Browser
```

Render builds the Vite client into `web/dist`. [FastAPI](app/main.py) mounts it **after** the API and MCP routes. React uses relative URLs, so the UI and browser session share one HTTPS origin. The Python MCP client connects back to the same service over loopback. The judges connect to [the public MCP endpoint](https://twiggy-genie-x272.onrender.com/mcp) over HTTPS.

### Which actions pass through Genie?

| Customer action | Route through the system | Decision |
| --- | --- | --- |
| “Find me a non-veg meal under ₹500” | Chat → Genie → search tool | Gemini can propose a search. The server narrows the menu using saved and requested restrictions. |
| Browse a menu, tap Add or change a cart quantity | React → web tool route → MCP | The server applies the active conversation filters and cart rules, without a model call. |
| “Make it two” | Chat → Genie → read cart → update cart | With one item the change is unambiguous. With several, Genie asks which one. |
| Edit a placed order in Orders | React → Genie → track → edit preview → approval → confirm edit | The original receipt stays in effect until the customer approves and the database accepts the change. |
| External assistant edits an order | MCP client → same edit tools | The external client displays the review and collects consent. The service checks ownership, deadline and versions. |

The [web proxy](app/web.py) exposes six tools for browsing, tracking and cart changes. It rejects a direct checkout attempt. Chat returns tool activity and result events over an HTTP response stream. Orders uses a separate, long-lived stream for live updates.

## How Genie selects dishes

1. **Read the request.** [Genie](app/genie.py) handles greetings, help and explicit cart commands directly. It parses diet, exclusions, price and delivery limits on the server. The same customer and conversation can reuse saved constraints for follow-up turns.
2. **Interpret the search.** For meal discovery, [the provider adapter](app/inference.py) asks `gemini/gemini-3.1-flash-lite` for a structured `plan_meal` call. The adapter sends the meal text and tool schema. It keeps profile records, tokens and raw catalog descriptions out of the prompt. The server validates the result and uses only the proposed dish, restaurant or cuisine for catalog lookup. Provider failure produces a visible warning and a local search.
3. **Check eligibility.** [Catalog code](app/catalog.py) checks the city, restaurant status, diet, declared allergens and other limits before selecting dishes. A non-veg profile permits all categories. An explicit non-veg request narrows that set. Saved vegetarian rules still win if a request conflicts.
4. **Rank eligible dishes.** Genie takes the best-rated option, the cheapest remaining dish and the fastest remaining dish when available. Removing each winner prevents duplicates. The catalog estimates travel from coordinates using great-circle distance at 20 km/h, rounded up to minutes. The cart uses the longest preparation time plus travel and the two-minute edit window.

**Why validate the model?** A live request once returned no dishes because Gemini proposed a diet as a cuisine. The menu compares cuisine labels exactly. Genie checks proposed cuisines against the eight catalog labels and strips generic meal terms before it invokes MCP. [Regression test](tests/test_genie.py) · [Before](artifacts/gemini-release.json) · [After](artifacts/gemini-verified.json)

**Example.** For “non veg under ₹500”, each eligible dish costs at most ₹499. Three ₹204 portions total ₹612. A saved order budget of ₹500 would trigger a separate budget review. An explicit “under ₹500 for the entire order” would reject that cart change.

## From preview to receipt

The review screen shows the server’s quote. The browser sends the customer’s choice to `POST /api/approvals`. If the cart changed in another tab, the server asks the customer to review the new total.

```mermaid
sequenceDiagram
    actor User as Customer
    participant UI as React
    participant G as Genie
    participant M as MCP and commerce
    participant DB as PostgreSQL
    User->>UI: Review order
    UI->>G: POST /api/chat (checkout)
    G->>M: preview_order
    M->>DB: Read current profile, cart and eligible prices
    DB-->>M: Versioned selection
    M-->>G: Quote and private confirmation ID
    G-->>UI: Show total, address, ETA, expiry and pending action
    alt Customer declines
        UI->>G: POST /api/approvals (declined)
        G-->>UI: Keep the cart editable
    else Customer approves
        UI->>G: POST /api/approvals (approved)
        G->>M: place_order with stored confirmation
        M->>DB: Lock rows and recheck eligibility, price and time
        alt Preview is stale or expired
            M-->>G: Reject and require a new preview
            G-->>UI: Ask customer to review again
        else Valid quote and all approvals collected
            M->>DB: Commit order, event, receipt and empty cart
            M-->>G: Simulated receipt
            G-->>UI: Order ID and tracking
        end
    end
```

Two conditions add steps to the checkout or edit flow.

- **Over the saved budget.** The server asks whether to allow this quote once. Acceptance creates a fresh review without raising the saved budget or relaxing explicit limits.
- **Over ₹2,000.** Placement or edit confirmation requires a second distinct approval. Exactly ₹2,000 does not trigger this check. The first click alone produces no order.

[Genie](app/genie.py) stores the underlying tool parameters in the database. The browser gets a pending action ID and sends an explicit decision with an event ID. An identical completed retry returns its saved response. A new chat turn or a cart change through the web proxy invalidates pending decisions. Typing “yes” in chat prompts the customer to use the review button. External clients collect consent in their own conversations. MCP can verify a valid confirmation ID, but it cannot see that conversation.

## What happens when two requests race

Each [MCP tool call](app/transport.py) runs in its own database transaction. The typed response is validated before commit. A whole chat turn can involve several separate transactions. [Commerce](app/commerce.py) locks the customer profile and relevant mutable rows before making a decision.

| Race or failure | What the server does |
| --- | --- |
| Two tabs edit one cart | A full replacement must present the current cart version. Stale edits fail instead of overwriting newer quantities. |
| A dish, price, address or quantity changes after review | Recompute the quote and compare the saved snapshot and version. Ask for a new preview if they differ. |
| A browser retries after losing the receipt | The confirmation row holds the receipt. An identical retry retrieves the existing order. A different owner cannot use the confirmation. |
| An edit waits on a lock past the cutoff | Read the PostgreSQL clock after acquiring the lock. Even a request that arrived in time fails if it is no longer eligible. |

A preview is valid for at most five minutes. A placed-order edit is limited further by the original deadline. The server accepts only a nonempty selection from the same restaurant while the order is `PLACED`. An approved edit increments the version and adds an event while preserving the ID and placement time. At exactly 120 seconds, editing and cancellation close.

[Checkout and boundary tests](tests/test_commerce.py) · [Cross-owner and replay tests](tests/test_transport.py)

## Order event delivery

```mermaid
flowchart LR
    A[PLACED] -->|120 seconds| B[ACCEPTED]
    A -->|Approved cancellation before cutoff| C[CANCELLED]
    B --> D[PREPARING]
    D --> E[OUT_FOR_DELIVERY]
    E --> F[DELIVERED]
```

The simulator calculates status from persisted timestamps, preparation time and travel time. It can reconstruct progress after a restart. For example, an order placed at 12:00:00 can be edited at 12:01:59. An edit approved then leaves the 12:02:00 cutoff intact.

The [order stream](app/order_events.py) uses PostgreSQL notifications to wake the right browser sessions.

1. Commerce writes the change and its event together. PostgreSQL releases the notification on commit. A rollback sends no signal. The payload contains a hashed owner routing key.
2. One dedicated `LISTEN` connection per process wakes the relevant subscribers. This is why the hosted database connection uses a session pooler on port 5432.
3. The Orders screen opens `GET /api/orders/stream`. The server rechecks the cookie, reads the owner's ten latest orders and sends a fresh snapshot when they change. It wakes at the next simulated milestone or within 15 seconds to recover missed signals. Reconnection starts with a fresh snapshot.

The stream only reports simulated state. A restaurant dashboard would require venue membership and separate authorization. [Stream tests](tests/test_order_stream.py)

## Identity and storage

| Entry point | How the server determines the customer |
| --- | --- |
| Email registration and login | [Supabase Auth adapter](app/provider.py) verifies credentials. FastAPI owns the one-hour Secure, HttpOnly, SameSite=Strict cookie. |
| Try demo without email | [Identity API](app/identity.py) creates a new simulated owner and web session. Each demo gets a separate cart and history. |
| Judge or MCP client | `POST /api/eval/token` creates a fresh identity and one-hour bearer scoped to MCP. No email or web session is required. |
| Browser tool call | [Internal client](app/toolclient.py) checks the parent session and issues a short-lived internal bearer. The session and bearer determine the owner. |

PostgreSQL holds the catalog and customer data in the private `genie` schema. The application keeps token digests and scopes in `sessions`. Browser roles cannot read the private tables through the Supabase Data API. Server queries must always scope private records to the authenticated owner. The schema owner can bypass row-level security, so ownership checks in the application are essential.

| Data | Tables and purpose |
| --- | --- |
| Menu | `restaurants` and `dishes` preserve dataset IDs and structured menu facts. |
| Identity | `users`, `profiles`, `sessions` and `throttle` hold customer identity, saved settings, scoped access and rate limits. |
| Conversation | `contexts`, `turns` and `actions` keep current rules, turn IDs and pending or completed decisions. |
| Checkout | `carts`, `requests` and `reviews` store versioned selections, retry records and quotes. |
| Tracking | `orders` and `events` hold receipts and the history used to recover tracking state. |

## Walkthrough in the code

For a short demonstration, open the [React event handlers](web/main.jsx), the [Genie controller](app/genie.py) and [commerce checks](app/commerce.py) side by side. Search for a meal, change the quantity, then decline checkout. Show how the search generated an MCP trace, the quantity updated the cart and the decline left the order list empty. Next, confirm a fresh quote and open Orders to see the edit timer.

## Operating the service

- **Uptime.** [GET or HEAD /api/health](https://twiggy-genie-x272.onrender.com/api/health) checks the FastAPI process without touching the database or Gemini. [GET /health](https://twiggy-genie-x272.onrender.com/health) reads both catalog counts. For an end-to-end check, open a fresh demo and request an order preview.
- **Availability.** The free Render service can sleep between visits. Serving the UI, tools and tracking together simplifies deployment but gives them a shared outage and cold start. PostgreSQL preserves committed state across restarts.
- **Verification.** Use [the release runbook](docs/DEPLOYMENT.md) for an isolated browser session and an external client. The [API contract](docs/API.md) describes tool arguments, approval challenges and error codes. The [release checklist](docs/PLAN.md#release-checklist) records open checks, including delivery of a real confirmation email.
