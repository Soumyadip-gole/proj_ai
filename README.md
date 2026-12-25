# Twiggy Genie

India AI Open 2026 Â· AI Engineer (Build)

Genie is a simulated food ordering app. It uses FastAPI, React, the official Python MCP SDK, Supabase Auth and PostgreSQL. The browser and external clients share the same checkout and eligibility checks.

**Current setup.** The local app reads a seeded private Supabase database. Email signup is enabled with confirmation. A new account and email confirmation still need a real user test. Public hosting and judge access over HTTPS remain open.

## Open the app on this Windows machine

After setup, double-click **Start Genie.cmd** in this checkout, then visit http://localhost:3000. If the app is already running, open that link directly. Create an account using an inbox you control, confirm the email, sign in and save a delivery profile. All orders are simulated. Keep the Orders screen open for live status changes. Each owner can edit or cancel during the original 120-second window.

The backend uses the project URL and publishable key to verify email credentials and a TLS-verified server-only connection for PostgreSQL. Use the direct endpoint or a session pooler for PostgreSQL notifications. Set the same browser origin and internal MCP address as in the launcher. The launcher uses local menu planning by default. Hosting instructions are in [supabase/README.md](supabase/README.md).

## Start here

| File | Use |
| --- | --- |
| [Complete Superpowers prompt](docs/SUPERPOWERS.md) | Paste this into a fresh implementation session or ask it to follow the file. |
| [AGENTS.md](AGENTS.md) | Resume work in a fresh coding session. |
| [Requirements](REQUIREMENTS.md) | Check the mandatory scope, search experience, confirmation and post-order edits. |
| [Architecture](ARCHITECTURE.md) | Follow the system diagram, data model, transaction boundaries and trade-offs. |
| [API contract](docs/API.md) | Check the evaluation profile, MCP names, inputs, results and errors. |
| [Build and evaluation plan](docs/PLAN.md) | Start at B1, follow the test matrix and check release evidence. |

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

Open [health](http://127.0.0.1:8000/health) or [the vegetarian menu excluding peanuts](http://127.0.0.1:8000/api/restaurants/R001/menu?diet=veg&allergens=peanut). Repeat the allergens parameter for multiple exclusions. These public filters apply to browsing. Cart safety will require the authenticated profile. Raw restaurant descriptions are omitted during import.

Stop the app and open a separate terminal for local tests. For integration tests set DATABASE_URL to a disposable PostgreSQL database, migrate and seed it twice as above, then set `$env:TEST_DATABASE_URL = $env:DATABASE_URL` in PowerShell. Run `uv run python -m pytest -q`. Database tests skip when TEST_DATABASE_URL is absent. The dataset check runs offline. The app uses a server-only schema with row-level security enabled, so use the schema owner for local setup and verification.

## Feature status

| Area | Evidence |
| --- | --- |
| Setup | Checked all six local hashes. Found 120 restaurants, 3,000 dishes and 40 sample intents. |
| M1â€“M5 | Browser profiles, private carts, MCP checkout and the order stream verified locally. Hosted catalog reads verified with TLS. Real mailbox flow pending. |
| M6 | Local scoring and a redacted [40-case report](artifacts/local-verified.json) are available. Live model evaluation pending. |
| Demo | Deployment and external client verification pending. |
| Extensions | Two-minute edits and order updates over Server-Sent Events tested locally. |

## AI usage log

| Session | Assistance | Check or decision |
| --- | --- | --- |
| Initial setup | Codex helped inspect the brief, create the dataset download workflow and set up Git. | Checked the manifest, file counts and original IDs. |
| Planning | Codex drafted requirements, architecture, tool contracts and evaluation cases. | Rechecked the live problem statement and dataset. The participant selected backend filtering, a two-minute edit window and short recommendations. |
| Stack review | Codex compared PostgreSQL and MongoDB for menu reads, checkout and concurrent edits. | Participant requested Python and FastAPI. PostgreSQL selected for the shared ordering transaction. |
| Handoff | Codex compared the working tree with the plan and brought the Superpowers instructions into the repo. | Checked the database driver, tracked files and offline restart path. |
| Catalog | Codex added FastAPI, migration, import and filter tests. | Disposable PostgreSQL accepted both imports. Preserved zero spice levels found in the source. Seven tests passed. |

Add entries as development proceeds, including what the participant independently reviewed, tested or changed. Before release follow the [submission checklist](docs/PLAN.md#release-checklist).


## Reviewer access

The [AI Engineer Build brief](https://indiaaiopen.acciojob.com/aiopen/) specifies independent browser and MCP checks. Automated judges create a fresh customer using the example below. Supply its token to /mcp as a bearer. Email verification applies only to browser signup.

For browser review, use Sign in with a verified demo account. A hosted test login still needs provisioning and an incognito check. For a fresh signup, select Create account, verify the email, then sign in and save preferences. Supabase's [built-in sender](https://supabase.com/docs/guides/auth/auth-smtp) limits recipients to project team addresses. Test external delivery and the redirect on the final HTTPS origin before inviting reviewers. Keep private account and provider credentials out of Git.

## Local identity

Apply Alembic head first. For a simulated user run this in PowerShell. Each request creates an independent profile. The opaque bearer expires after one hour. The creation limit is 120 requests per client IP per minute.

```powershell
$body = '{"city":"Bengaluru","diet":"veg","allergens":["peanut"],"budget":500}'
$judge = Invoke-RestMethod http://127.0.0.1:3000/api/eval/token -Method Post -ContentType application/json -Body $body
```

For browser sessions set APP_ORIGIN to the exact HTTPS origin. In the intended Supabase dashboard enable email authentication, configure the confirmation redirect to your application and copy Project URL and publishable key into the ignored .env as SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY. Set DATABASE_URL separately from Connect. The backend verifies credentials, revokes the temporary provider session and issues a one-hour secure cookie. Confirm email before login if required.

| Session | AI contribution | Evidence |
| --- | --- | --- |
| Identity | Codex implemented profile isolation and the Supabase adapter. | Real PostgreSQL and mocked provider tests, live auth pending. |

### Checkout simulation

Cart writes lock the profile and version the cart. Submit a replacement list with the displayed version. Preview before placing, obtain consent for each separate budget or high-value challenge and use track_order for current status. The first 120 seconds allow edits or cancellation. Delivery is simulated.

Codex implemented catalog search, restrictions and transactional checkout. Concurrent placement, foreign IDs, the edit cutoff and changed-address regression ran on disposable PostgreSQL.

## MCP over HTTP

Use the local launcher, or run uv run uvicorn app.main:app on loopback after applying migrations to an independent database. In MCP Inspector use Streamable HTTP with http://127.0.0.1:3000/mcp and the evaluation token as bearer. Configure APP_ORIGIN for the expected client Origin if needed. Check discovery, search, menu, cart, preview and the final receipt. Prompt for consent before place_order, for budget consent before resubmitting budget_review_id and again before sending extra_confirmation_id for totals above INR 2,000. Use confirmation IDs only for the displayed owner and version. Inspect tracking immediately to try a change. The browser issues its own short-lived internal credential.

Codex integrated the official SDK and tested bearer isolation, discovery, order editing and error behavior through local Uvicorn. Public Inspector verification is pending.

### Supabase and order updates

The assistant installed the CLI and plugin, linked the project, generated and checked the private migration and verified the live catalog. The private schema has 15 tables including revision metadata. All have row-level security. Direct API-role grants were revoked. The verified connection used TLS 1.3. No anonymous test table is needed.

The app records placements, edits, cancellations and simulated milestones in the same transactions as the corresponding changes. Open Orders in two tabs under the same account. Cancel an eligible order in one tab and watch the other tab update. The [delivery design](ARCHITECTURE.md#order-event-delivery) explains database notifications, deadlines and replay.

The assistant implemented the React checkout and the server-side approval flow. Local evidence includes 100 Python tests, three Chrome tests and a browser lifecycle against Uvicorn, real MCP and disposable PostgreSQL with a test identity provider. The first full browser run missed the Orders click during a checkout refresh. Disabling that button until refresh completed fixed the rerun. The hosted integration was verified with catalog reads and a LISTEN session. No synthetic web user was created on Supabase.

### Genie review and ordering checks

Codex reproduced a vegetarian suggestion after an explicit non-veg request, reviewed the planner instructions and corrected the server filters. A unit-price search such as “under ₹500” allows multiple servings. An explicitly requested order total and the saved budget are checked separately. Cart buttons and Browse use the active conversation. Orders sends edit previews to Genie for separate approval. Direct MCP clients can use the same preview and confirmation tools.

The latest local run passed 113 Python tests and all 40 official sample cases with the local planner. The official MCP client discovered 11 tools and verified separate customer carts and private confirmations. The Codex in-app browser used a test identity provider, real HTTP MCP and local PostgreSQL. It exercised confirmation notice, login, preferences, greeting, non-veg results, menu, cart changes, checkout, accepted and declined edits, tracking, cancellation and logout. Hosted email delivery and the public link are pending.

## Replay results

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
