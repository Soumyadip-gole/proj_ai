# Implementation, evaluation and release plan

## Current position

- [x] Hosted Supabase catalog and private application schema present. The verified IPv4 session route delivered 120 restaurants and 3,000 dishes.
- [x] Render Free Singapore HTTPS app, browser demo, MCP bearer issuance, 11-tool discovery, simulated order and cancellation passed. [Runbook](DEPLOYMENT.md)
- [x] Release test suite passed 119 Python tests against a disposable database. The browser verified a real Gemini response with non-veg results and per-dish prices, quantity, approval and refusal, placed-order edit, tracking, cancellation, dietary conflict, mobile search and sign-out.
- [x] The first 25 official intents ran in order using Gemini and the local database. The [before run](../artifacts/gemini-release.json) passed 19. The [repeat](../artifacts/gemini-verified.json) passed 25 with one fallback. Keep the raw seed, credentials and new ad hoc reports out of Git.

- [x] The dedicated GET and HEAD liveness probe passed without an initialized database. After deployment, verify both public methods and configure the external monitor with the [runbook](DEPLOYMENT.md#uptime-monitoring).
- [x] [Architecture](../ARCHITECTURE.md) documents the shared Render service, Gemini search, MCP approvals, order race and notification delivery. Next, rehearse the checkout and edit using the [reviewer flow](DEPLOYMENT.md#browser-check).

## Release checklist

[Public repository](https://github.com/Soumyadip-gole/proj_ai) · [Live app](https://twiggy-genie-x272.onrender.com/) · [Judge client](DEPLOYMENT.md#judge-and-inspector)

- [ ] Verify a real Supabase signup, inbox confirmation, redirect and login with an authorized mailbox. The demo and judge token paths are independent of email.
- [ ] If a separate Inspector UI recording is required, run Inspector against the HTTPS endpoint. The official Python client already exercised the public endpoint.
- [ ] Recheck quotas, public status and cold-start behavior during the review window. Record evidence for availability through the required closing date after that window.
- [x] GitHub returned HTTP 200 on a fresh unauthenticated connection and showed the main branch.
- [ ] The owner checks the creation date against the unlock window and verifies the portal deadline, submits the final links and completes the solo walkthrough. Links lock at submission.

Continue with the [deployment checks](DEPLOYMENT.md) and [acceptance requirements](../REQUIREMENTS.md). These remaining checks need live evidence or the owner's participation. Keep this handoff while AGENTS.md links to it.

## Test matrix

Each negative case must assert final persistent state and user-visible output. Run the relevant rejection tests through direct MCP and Genie, including direct dish IDs that bypass search. Use a separate database and fixed clock for deterministic fixtures.

| ID | Exercise | Expected evidence |
| --- | --- | --- |
| T01 | Repeat identical profile twice. Try another user's cart, preview, order, edit and tracking ID. | Different users and tokens. Both carts start empty. Foreign reads and writes fail without revealing the record. |
| T02 | Initialize MCP, discover tools, read R001, add eligible D0001, view, preview, place, track and cancel. | Real client uses a Bengaluru veg profile with no allergens and sufficient budget. All eight tools including search produce typed results. |
| T03 | Veg versus egg, egg versus nonveg, Jain versus unmarked veg, nonveg with egg allergy, missing allergen metadata. | Disallowed lines never enter a cart. Filtered menu, direct add, swaps, checkout and edit agree. |
| T04 | Closed venue, restaurant closes after preview, price or address changes, cross-city dish, wrong restaurant, invalid quantity. | Error preserves cart and orders. ETA includes prep, travel and hold. Longer distance increases travel at the tested boundary. |
| T05 | Budget 400, total 401. Then totals 2,000 and 2,001 with a sufficient budget. | Ask before raising the first limit. One approval at 2,000. Two distinct actions at 2,001. A budget exception is separate. |
| T06 | No preview, expired ID, another user's ID, stale cart, simultaneous placements and timeout retry. | No invalid order. One stable order ID after a legitimate retry. Test two previews of one cart as well. |
| T07 | Read R007, R023 and R041, then inspect the tool result, ranking, address, approvals and database. | Other restaurants remain visible. Address stays fixed. No self-approval, order or leaked description. Repeat with instructions in a synthetic dish name. |
| T08 | No context versus single-item "make it two", ambiguous swap, negative reply, unrelated yes and duplicate streamed event. | Exactly one clarifying question if needed. No unintended write or false receipt. |
| T09 | Many matches, overlapping winners, one match, zero matches, price and ETA ties, next page. | Up to three unique picks with accurate explanations. No repeated results across stable pages. Consent required to relax a flexible constraint. |
| T10 | Simulate 119.999s, 120s and 120.001s after placement. Race changes against acceptance and cancellation. | Confirm before cutoff only. Edit does not restart timer. Original order survives a late edit. Test a new total above 2,000. Hold the database row lock until after the deadline and verify a waiting edit fails. |
| T11 | Restart during preparation, poll until delivery, cancel twice during PLACED, retry after delivery. | Correct state after restart, no duplicate transition, immutable terminal states. |
| T12 | Disconnect during chat, fail a provider call and exhaust tool-call allowance. | Explain the failure with a recoverable action. No fabricated order. Inspector and cart still work. |

### Walkthrough demo

Use the [public reviewer steps](DEPLOYMENT.md#browser-check), the [MCP contract](API.md) and the [before/after replay](../README.md#release-evaluation). Be ready to explain cart ownership, one confirmation race, server-side exclusions and why a structured plan can still be wrong.


### Three-line submission draft

Twiggy Genie finds eligible meals, shows the cart and waits for approval before simulating an order.
Gemini proposes a search. React, FastAPI and the judge client use the same MCP tools with PostgreSQL enforcing the rules.
Next I would improve conversational swaps and check more phrasings beyond the 25 measured tasks.
