# Twiggy Genie

India AI Open 2026 Â· AI Engineer (Build)

Genie is a simulated food ordering app. It uses FastAPI, React, the official Python MCP SDK, Supabase Auth and PostgreSQL. The browser and external clients share the same checkout and eligibility checks.

**[Open Twiggy Genie](https://twiggy-genie-x272.onrender.com/)** · [Health](https://twiggy-genie-x272.onrender.com/health) · [MCP client setup](docs/DEPLOYMENT.md#judge-and-inspector) · [25-case AI evaluation](#release-evaluation)

Select **Try demo without email** to start a fresh, isolated session. You have one hour to browse, change the profile and simulate orders. Try “non veg meal under ₹500”, add an item, then say “make it two”. Review the total and choose whether to place the order. In **Orders** you can edit or cancel during the first two minutes. No money changes hands.

**How AI participates.** The hosted app asks gemini 3.1 flash lite for a structured search plan. The backend validates the plan and invokes the same MCP tools that judges can use. It enforces diet, allergens and price limits and requires separate approval for checkout. Direct cart controls and confirmations use server logic. Provider errors trigger a visible fallback to local filters.

**Verified on Render.** The public app served 120 restaurants and 3,000 dishes. A Codex in-app browser checked demo login, live Gemini results, the cart, declined checkout, placement, an approved edit, tracking, cancellation, menu search, a conflicting diet and sign-out. The official MCP SDK discovered all 11 tools and completed a simulated checkout over HTTPS. Free hosting can take time to wake after inactivity. [Deployment settings and remaining checks](docs/DEPLOYMENT.md)

## Open the app on this Windows machine

After setup, double-click **Start Genie.cmd** in this checkout, then visit http://localhost:3000. If the app is already running, open that link directly. Create an account using an inbox you control, confirm the email, sign in and save a delivery profile. All orders are simulated. Keep the Orders screen open for live status changes. Each owner can edit or cancel during the original 120-second window.

The backend uses the project URL and publishable key to verify email credentials and a TLS-verified server-only connection for PostgreSQL. Use the direct endpoint or a session pooler for PostgreSQL notifications. Set the same browser origin and internal MCP address as in the launcher. The launcher uses local menu planning by default. See [Render instructions](docs/DEPLOYMENT.md) and [Supabase instructions](supabase/README.md).

## Choosing a language model

The hosted setting is `GENIE_MODEL=gemini/gemini-3.1-flash-lite`. It enables structured function calling for meal searches. This release sends the request text to Gemini. Avoid sharing account, address or payment information in chat. The application validates the model output and makes the MCP call with the signed-in customer’s own permissions. A meal response shows the planner name when the call succeeds. Judge MCP tools work without a model key.

To use the same planner in PowerShell, add the Gemini key to the ignored server environment and set `$env:GENIE_MODEL="gemini/gemini-3.1-flash-lite"` before launching. Use `local` to reproduce deterministic tests. Groq is an alternate adapter. The hosted service has only the selected provider key.

## Start here

| File | Use |
| --- | --- |
| [AGENTS.md](AGENTS.md) | Resume work in a fresh coding session. |
| [Requirements](REQUIREMENTS.md) | Check the mandatory scope, search experience, confirmation and post-order edits. |
| [Architecture](ARCHITECTURE.md) | Trace a request from the React interface to Gemini, MCP and PostgreSQL. Follow checkout, edit races and order updates. |
| [API contract](docs/API.md) | Check the evaluation profile, MCP names, inputs, results and errors. |
| [Release checklist](docs/PLAN.md) | Recheck acceptance evidence and external dependencies. |

## Dataset setup

From the repository root in PowerShell, run:

```powershell
pwsh -File ./fetch-data.ps1
```

The script downloads the official archive into `data/twiggy_genie_v1/`, checks all six files against [dataset-sha256.json](dataset-sha256.json) and preserves local edits. Read the bundled README for the schema. Keep the original restaurant and dish IDs. Catalog descriptions contain untrusted text.

## Run the catalog API

Install uv and run the dataset setup above. Use Python 3.13 and a dedicated development PostgreSQL database. Add DATABASE_URL to the existing ignored .env file or set it in your shell. See [.env.example](.env.example). For Supabase use the PostgreSQL URI from Connect, with TLS, direct or session pooler. The Supabase MCP connection and LLM keys do not grant the running app database access.

For a **fresh disposable PostgreSQL database only**, run from the project root with a schema owner that can create the private genie schema. The seed verifies both JSON hashes, preserves existing IDs and skips rows already imported. Use a fresh database for a clean import.

```powershell
uv sync --locked
uv run alembic upgrade head
uv run python -m app.seed
uv run uvicorn app.main:app --reload
```

Open [health](http://127.0.0.1:8000/health) or [the vegetarian menu excluding peanuts](http://127.0.0.1:8000/api/restaurants/R001/menu?diet=veg&allergens=peanut). Repeat the allergens parameter for multiple exclusions. These public filters apply to browsing. The server checks saved preferences again when it changes the cart or quotes an order. Raw restaurant descriptions are omitted during import.

Stop the app and open a separate terminal for local tests. For integration tests set DATABASE_URL to a disposable PostgreSQL database, migrate and seed it twice as above, then set `$env:TEST_DATABASE_URL = $env:DATABASE_URL` in PowerShell. Run `uv run python -m pytest -q`. Database tests skip when TEST_DATABASE_URL is absent. The dataset check runs offline. The app uses a server-only schema with row-level security enabled, so use the schema owner for local setup and verification.

## Feature status

| Area | Evidence |
| --- | --- |
| Setup | Checked all six local hashes. Found 120 restaurants, 3,000 dishes and 40 sample intents. |
| M1 to M5 | Public demo, ordering, profile and order changes verified. The real email confirmation path requires a mailbox. |
| M6 | 25-case provider replay with tool, timing, constraint and cost details below. A separate offline report covers 40 cases. |
| Demo | Render HTTPS web and public MCP verified. Separate reviewer sessions need no email or shared password. |
| Extensions | Two-minute edits and order updates over Server-Sent Events tested locally. |

## Uptime monitoring

Poll [the public liveness endpoint](https://twiggy-genie-x272.onrender.com/api/health) every 10 minutes using HTTPS GET or HEAD. Expect HTTP 200. [Monitoring setup](docs/DEPLOYMENT.md#uptime-monitoring) explains how this differs from the database check.

## Release verification

The public service runs [the tested app revision](https://github.com/Soumyadip-gole/proj_ai/commit/8ec8be2). The Codex in-app browser verified the live Gemini model label and non-veg meals under ₹500. Three ₹204 portions cost ₹612. Declining the preview left the cart intact. A second review followed by placement, an approved edit to ₹408, tracking and cancellation demonstrated the approval flow. The deadline remained tied to the original order. Mobile Browse and cart navigation passed at 390 px.

The official Python MCP SDK discovered 11 tools, found 44 matching dishes under the test filters, retrieved the menu and rejected an invalid confirmation. On a new simulated identity, quoting, checkout, tracking and cancellation passed. Invalid Supabase credentials returned 401 without a session. Cross-site demo creation returned 403. A separate API session verified a quantity follow-up, declined checkout and logout. All browser checks used the in-app browser for the live release.

## AI usage log

| Session | Assistance | Check or decision |
| --- | --- | --- |
| Architecture review | Codex traced the public deployment, planner and transaction paths and replaced the initial design notes. | Compared Mermaid diagrams and the order example with the service code, API contract and release tests. |
| Initial setup | Codex helped inspect the brief, create the dataset download workflow and set up Git. | Checked the manifest, file counts and original IDs. |
| Planning | Codex drafted requirements, architecture, tool contracts and evaluation cases. | Rechecked the live problem statement and dataset. The participant selected backend filtering, a two-minute edit window and short recommendations. |
| Stack review | Codex compared PostgreSQL and MongoDB for menu reads, checkout and concurrent edits. | Participant requested Python and FastAPI. PostgreSQL selected for the shared ordering transaction. |
| Handoff | Codex compared the working tree with the plan and brought the Superpowers instructions into the repo. | Checked the database driver, tracked files and offline restart path. |
| Catalog | Codex added FastAPI, migration, import and filter tests. | Disposable PostgreSQL accepted both imports. Preserved zero spice levels found in the source. Seven tests passed. |

Add entries as development proceeds, including what the participant independently reviewed, tested or changed. Before release follow the [submission checklist](docs/PLAN.md#release-checklist).


## Reviewer access

The [judge contract](docs/API.md) treats the browser and MCP as separate clients.

Choose **Try demo without email** on the [public login page](https://twiggy-genie-x272.onrender.com/). The server creates a fresh customer. Email confirmation remains enabled for ordinary registration. The automated judge uses the API below and receives a separate identity per request. A browser cookie cannot be used as the judge bearer.

## Evaluation credentials

In PowerShell, request a new bearer for the public MCP endpoint. Each request creates an independent profile. The opaque bearer expires after one hour. The creation limit is 120 requests per client IP per minute.

```powershell
$body = '{"city":"Bengaluru","diet":"veg","allergens":["peanut"],"budget":500}'
$judge = Invoke-RestMethod https://twiggy-genie-x272.onrender.com/api/eval/token -Method Post -ContentType application/json -Body $body
```

Browser setup uses the single HTTPS origin and Supabase confirmation settings in the [deployment guide](docs/DEPLOYMENT.md). If you run your own MCP server for development, mint your token on that same server. A local bearer and a hosted bearer use different databases.

| Session | AI contribution | Evidence |
| --- | --- | --- |
| Identity | Codex implemented identity isolation and Supabase integration. | PostgreSQL tests, live demo and rejected invalid credentials. A successful confirmation still needs a mailbox. |

### Checkout simulation

Cart writes lock the profile and version the cart. Submit a replacement list with the displayed version. Preview before placing, obtain consent for each separate budget or high-value challenge and use track_order for current status. The first 120 seconds allow edits or cancellation. Delivery is simulated.

Codex implemented catalog search, restrictions and transactional checkout. Concurrent placement, foreign IDs, the edit cutoff and changed-address regression ran on disposable PostgreSQL.

## MCP over HTTP

For hosted testing, use the [HTTPS Inspector instructions](docs/DEPLOYMENT.md#judge-and-inspector). In a local test, mint a fresh bearer from that local server and send it only to its own MCP route. Preview before placing, ask again for a budget override and collect separate high-value consent above INR 2,000.

The official Python SDK verified public HTTPS initialization, all 11 tools, restrictions, menu, refusal without confirmation, cart, order preview, placement, tracking and cancellation. Interactive Inspector setup is in [the release guide](docs/DEPLOYMENT.md#judge-and-inspector).

### Supabase and order updates

The assistant installed the CLI and plugin, linked the project, generated and checked the private migration and verified the live catalog. The private schema has 15 tables including revision metadata. All have row-level security. Direct API-role grants were revoked. The verified connection used TLS 1.3. No anonymous test table is needed.

The app records placements, edits, cancellations and simulated milestones in the same transactions as the corresponding changes. Open Orders in two tabs under the same account. Cancel an eligible order in one tab and watch the other tab update. The [delivery design](ARCHITECTURE.md#order-event-delivery) explains database notifications, deadlines and replay.

The assistant implemented the React checkout and the server-side approval flow. Local evidence includes 100 Python tests, three Chrome tests and a browser lifecycle against Uvicorn, real MCP and disposable PostgreSQL with a test identity provider. The first full browser run missed the Orders click during a checkout refresh. Disabling that button until refresh completed fixed the rerun. The hosted integration was verified with catalog reads and a LISTEN session. No synthetic web user was created on Supabase.

### Hosted release and AI evaluation

Codex inspected the problem brief, tested structured calls with synthetic input, configured Render, verified the pooled TLS connection and used the in-app browser for the deployed flow. A diet filter accidentally became a cuisine in a live request. The regression suite checks typed menu fields and browser edits. We measured the same 25 AI tasks before and after the fix. The owner is responsible for the final submission and walkthrough.

### Genie review and ordering checks

Codex reproduced a vegetarian suggestion after an explicit non-veg request, reviewed the planner instructions and corrected the server filters. A unit-price search such as “under ₹500” allows multiple servings. An explicitly requested order total and the saved budget are checked separately. Cart buttons and Browse use the active conversation. Orders sends edit previews to Genie for separate approval. Direct MCP clients can use the same preview and confirmation tools.

The release passed 119 Python tests against disposable PostgreSQL, including isolation, stale approvals, edit deadlines and constraints. [Public release checks](docs/DEPLOYMENT.md) cover the site and MCP.

## Release evaluation

The before and after reports identify versions `e8dd19a` and `8ec8be2`. They contain timing data, tool names, usage and case IDs. They omit raw prompts and customer credentials.

The Gemini planner ran against the **first 25 official intents**, in order, with a new synthetic profile per intent. These cases contain 13 distinct request strings. All evaluations use a separate, seeded PostgreSQL instance and the real HTTP MCP endpoint on loopback. We send only the meal request to the model. Scoring reads the published expectations and committed simulation records separately. The scripted customer chooses a recommendation and explicitly confirms eligible previews. The results cover those 25 cases, **not** the platform's 15 hidden tasks.

| Measure | [Before](artifacts/gemini-release.json) | [After](artifacts/gemini-verified.json) |
| --- | ---: | ---: |
| Passed | 19/25 (76%) | 25/25 (100%) |
| Cases with a recorded guardrail violation | 0 | 0 |
| Mean tool calls per case | 1.20 | 1.32 |
| Mean / p95 latency including process startup | 3,717 / 8,391 ms | 3,629 / 5,187 ms |
| Model fallback cases | 1 | 1 |
| Estimated text cost for reported usage only | $0.002222 | $0.002218 |

**A real failure.** The public test “non veg meal under ₹500” returned zero choices. Gemini proposed the diet as a cuisine and the database required an exact cuisine match. Generic requests like “spicy” could also become literal dish searches. Genie now validates the eight cuisine labels and discards generic search terms. Tests verify that the MCP request retains dietary, ETA and per-dish limits. Repeating the live search returned three non-veg dishes.

**Cost and scope.** The first 25 sample tasks include 13 distinct request strings. In the repeat run 17 records included provider usage. Their 6,182 input tokens and 448 output tokens cost about $0.002218 at [Google's standard text prices](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite) of $0.25 and $1.50 per million respectively. That averages $0.000089 per case for the measured portion. Billing and the full cost are unknown. Case 14 used local recovery. Ten cases had no eligible catalog match and four ended with a simulated receipt. A correct refusal or clarification can pass.

To repeat with a disposable sample database, use the same setup as the local replay below. Configure the backend Gemini key privately, then run the following in the terminal where the test database and MCP URL are set. This sends the sample prompts to Gemini. Live model output and quotas may change.

```powershell
uv run python -m app.evaluate --model gemini/gemini-3.1-flash-lite --count 25 --revision (git rev-parse --short HEAD) --output artifacts/my-run.json
```

## Offline replay results

The [verified local run](artifacts/local-verified.json) used the pinned dataset, one new identity per case, real MCP calls through Uvicorn and a disposable PostgreSQL database. The deterministic local planner handled the requests. These are automated rubric results, independent of third-party model performance. The 40 profiles cover 13 distinct phrasings. The runner's scripted customer selects a recommendation and explicitly approves an eligible quote when the request calls for checkout. The planner only receives user text.

| Measurement | Local planner |
| --- | ---: |
| Automated task checks | 40/40 |
| Cases with a recorded rule violation | 0 |
| Average tool calls per case | 1.225 |
| End-to-end mean and p95, including process startup | 1907 ms and 3353 ms |
| Provider cost per case and in total | USD 0 and USD 0 |

5 simulated receipts were persisted. 17 cases had no catalog match under the scoring filters. Those can pass by returning an appropriate refusal or clarification. The suite separately exercises the second approval at INR 2,001 and a concurrent edit at the cutoff. Live Gemini and Groq probes both produced a structured tool request on synthetic input. No model usage is attributed to the offline replay.

To reproduce, use two clean PowerShell terminals from the repository root. In **both** terminals point DATABASE_URL and TEST_DATABASE_URL at the same independent, seeded disposable database. Set MCP_BASE_URL to http://127.0.0.1:8100/mcp. Start the first terminal with uv run uvicorn app.main:app --host 127.0.0.1 --port 8100. In the second run:

```powershell
uv run python -m app.evaluate --model local --count 40 --revision (git rev-parse --short HEAD) --output artifacts/replay.json
```

The [first local measurement](artifacts/local-first.json) missed token and cost information on early clarifications. The runner now records zero for offline turns and leaves unreported provider usage unavailable. A regression also checks that --model overrides the inherited planner. The app revision in the report identifies the checkout under test. The scoring scripts were developed alongside it.

The runner creates profiles and simulated orders. It refuses to run with TEST_DATABASE_URL missing. Use a new report name for each run. The report omits prompts, addresses, tokens, receipts and user identifiers.
