# Twiggy Genie

India AI Open 2026, Round 2, AI Engineer (Build)

Run `pwsh -File ./fetch-data.ps1` in this directory to download the official dataset into `data/twiggy_genie_v1/`. The script checks all six files against `dataset-sha256.json` and preserves local edits. Read the bundled README for the schema.

## Progress

- Imported the original restaurant, dish and evaluation files. Preserve their IDs for the judges' tests.
- Planned design: the commerce API enforces profile restrictions and order confirmation for both Genie and external MCP clients. The model handles conversation and clarification.
- Next step: load the catalog and verify diet and allergen filters against the sample requests.

See [requirements and API acceptance checks](REQUIREMENTS.md) for the judge contract and planned product behavior.
