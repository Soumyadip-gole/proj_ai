# Twiggy Genie

India AI Open 2026 · AI Engineer (Build)

Genie will help a diner compare eligible meals, approve an exact cart and change a simulated order during the first two minutes. The web agent and external MCP clients will use the same ordering service.

**Status: pre-implementation.** The verified dataset and planning documents are available. The app, test accounts, test-token endpoint, live URL and evaluation results are pending.

Planned stack: Python 3.13, FastAPI, the Python MCP SDK and PostgreSQL with React for the browser. See the [database decision](ARCHITECTURE.md#database-decision).

## Start here

| File | Use |
| --- | --- |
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

## Feature status

| Area | Evidence |
| --- | --- |
| Setup | Checked all six local hashes. Found 120 restaurants, 3,000 dishes and 40 sample intents. |
| M1–M5 | Planned. Identity, commerce, MCP, Genie and guardrails await implementation. |
| M6 | Evaluation protocol drafted. No measured task success, constraint violations, average tool calls, latency or inference cost yet. |
| Demo | Deployment and external client verification pending. |
| Extensions | Two-minute editing, Hinglish, pushed tracking and preference memory pending. |

## AI usage log

| Session | Assistance | Check or decision |
| --- | --- | --- |
| Initial setup | Codex helped inspect the brief, create the dataset download workflow and set up Git. | Checked the manifest, file counts and original IDs. |
| Planning | Codex drafted requirements, architecture, tool contracts and evaluation cases. | Rechecked the live problem statement and dataset. The participant selected backend filtering, a two-minute edit window and short recommendations. |
| Stack review | Codex compared PostgreSQL and MongoDB for menu reads, checkout and concurrent edits. | Participant requested Python and FastAPI. PostgreSQL selected for the shared ordering transaction. |

Add entries as development proceeds, including what the participant independently reviewed, tested or changed. Before release follow the [submission checklist](docs/PLAN.md#release-checklist).
