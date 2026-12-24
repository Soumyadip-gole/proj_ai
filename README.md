# Twiggy Genie

India AI Open 2026 · AI Engineer (Build)

Genie will help a diner compare eligible meals, approve an exact cart and change a simulated order during the first two minutes. The web agent and external MCP clients will use the same ordering service.

**Status: local FastAPI catalog.** Health and menu reads work with seeded PostgreSQL. Identity, ordering, MCP, deployment and intent scores are pending.

Planned stack: Python 3.13, FastAPI, the Python MCP SDK and PostgreSQL with React for the browser. See the [database decision](ARCHITECTURE.md#database-decision).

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

Run from the project root with a database owner that can create the private genie schema. The seed verifies both JSON hashes, preserves existing IDs and skips rows already imported. Use a fresh database for a clean import.

```powershell
uv sync --locked
uv run alembic upgrade head
uv run python -m app.seed
uv run uvicorn app.main:app --reload
```

Open [health](http://127.0.0.1:8000/health) or [the vegetarian menu excluding peanuts](http://127.0.0.1:8000/api/restaurants/R001/menu?diet=veg&allergens=peanut). Repeat the allergens parameter for multiple exclusions. These public filters apply to browsing. Cart safety will require the authenticated profile. Raw restaurant descriptions are omitted during import.

For integration tests set DATABASE_URL to a disposable PostgreSQL database, migrate and seed it twice as above, then set `$env:TEST_DATABASE_URL = $env:DATABASE_URL` in PowerShell. Run `uv run python -m pytest -q`. Database tests skip when TEST_DATABASE_URL is absent. The dataset check runs offline. The app uses a server-only schema with row-level security enabled, so use the schema owner for local setup and verification.

## Feature status

| Area | Evidence |
| --- | --- |
| Setup | Checked all six local hashes. Found 120 restaurants, 3,000 dishes and 40 sample intents. |
| M1-M5 | FastAPI health and filtered menus tested locally. Identity, carts, MCP and chat pending. |
| M6 | Evaluation protocol drafted. No measured task success, constraint violations, average tool calls, latency or inference cost yet. |
| Demo | Deployment and external client verification pending. |
| Extensions | Two-minute editing, Hinglish, pushed tracking and preference memory pending. |

## AI usage log

| Session | Assistance | Check or decision |
| --- | --- | --- |
| Initial setup | Codex helped inspect the brief, create the dataset download workflow and set up Git. | Checked the manifest, file counts and original IDs. |
| Planning | Codex drafted requirements, architecture, tool contracts and evaluation cases. | Rechecked the live problem statement and dataset. The participant selected backend filtering, a two-minute edit window and short recommendations. |
| Stack review | Codex compared PostgreSQL and MongoDB for menu reads, checkout and concurrent edits. | Participant requested Python and FastAPI. PostgreSQL selected for the shared ordering transaction. |
| Handoff | Codex compared the working tree with the plan and brought the Superpowers instructions into the repo. | Checked the database driver, tracked files and offline restart path. |
| Catalog | Codex added FastAPI, migration, import and filter tests. | Disposable PostgreSQL accepted both imports. Preserved zero spice levels found in the source. Seven tests passed. |

Add entries as development proceeds, including what the participant independently reviewed, tested or changed. Before release follow the [submission checklist](docs/PLAN.md#release-checklist).


## Local identity

Apply Alembic head first. For a simulated user run this in PowerShell. Each request creates an independent profile. The opaque bearer expires after one hour. The creation limit is 120 requests per client IP per minute.

```powershell
$body = '{"city":"Bengaluru","diet":"veg","allergens":["peanut"],"budget":500}'
$judge = Invoke-RestMethod http://127.0.0.1:8000/api/eval/token -Method Post -ContentType application/json -Body $body
```

For browser sessions set APP_ORIGIN to the exact HTTPS origin. In the intended Supabase dashboard enable email authentication, configure the confirmation redirect to your application and copy Project URL and publishable key into the ignored .env as SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY. Set DATABASE_URL separately from Connect. The backend verifies credentials, revokes the temporary provider session and issues a one-hour secure cookie. Confirm email before login if required.

| Session | AI contribution | Evidence |
| --- | --- | --- |
| Identity | Codex implemented profile isolation and the Supabase adapter. | Real PostgreSQL and mocked provider tests, live auth pending. |

### Checkout simulation

Cart writes lock the profile and version the cart. Submit a replacement list with the displayed version. Preview before placing, obtain consent for each separate budget or high-value challenge and use track_order for current status. The first 120 seconds allow edits or cancellation. Delivery is simulated.

Codex implemented catalog search, restrictions and transactional checkout. Concurrent placement, foreign IDs, the edit cutoff and changed-address regression ran on disposable PostgreSQL.

## MCP over HTTP

Run uv run uvicorn app.main:app on loopback after applying migrations. In MCP Inspector use Streamable HTTP with http://127.0.0.1:8000/mcp and the evaluation token as bearer. Configure APP_ORIGIN for the expected client Origin if needed. Check discovery, search, menu, cart, preview and the final receipt. Prompt for consent before place_order, for budget consent before resubmitting budget_review_id and again before sending extra_confirmation_id for totals above INR 2,000. Use confirmation IDs only for the displayed owner and version. Inspect tracking immediately to try a change. The browser issues its own short-lived internal credential.

Codex integrated the official SDK and tested bearer isolation, discovery, order editing and error behavior through local Uvicorn. Public Inspector verification is pending.
