# Twiggy Genie requirements and API acceptance checks

Planning checkpoint. Implementation and live verification are pending.
Source: [AI Engineer Build brief and submission form](https://indiaaiopen.acciojob.com/aiopen/).
The portal defines the endpoint, token format and tool names. The edit window,
ranking rules and internal state checks below are proposed product decisions.

## Judge-facing contract

POST /api/eval/token accepts a JSON profile. For example:

```json
{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
```

Accept veg, jain, eggetarian and nonveg. Create a fresh isolated user on every
successful request, even for identical profiles. Return `{"token":"..."}`.
Test tokens grant access to that user's simulated commerce data only.

Serve MCP at `/mcp` over Streamable HTTP. Authenticate every request with
`Authorization: Bearer <token>`. Verify typed input and output schemas via MCP
Inspector. Keep the following names available to Genie and external clients.

| Tool | Acceptance check |
| --- | --- |
| search_restaurants | Apply city, cuisine, veg, price, rating and ETA filters. Support paging. |
| get_menu | Preserve source IDs such as R001 and D0001. Show eligible dishes and prices. |
| add_to_cart | Check ownership, availability, quantity, diet and allergens before any write. |
| view_cart | Return the caller's items, quantities and server-calculated total. |
| preview_order | Recheck constraints and return a summary with an expiring confirmation ID. |
| place_order | Require that ID for the same user and unchanged cart. Commit once, even on concurrent retries. |
| track_order | Read only the caller's order and simulated status. |
| cancel_order | Verify ownership and cancellable state at write time. |

The brief leaves the tool field names open. Define them once in typed schemas.
Use stable error codes and a safe message. Token creation always creates a user.
Avoid automatic retries of cart mutations without a request key. A repeated
placement with the same consumed ID must never create another order.

## Mandatory behavior

- M1: Sign up, log in and store address, diet, allergens and default budget.
  Isolate profiles, carts, confirmations and orders by authenticated user.
- M2: Calculate ETA from prep plus distance-based travel. Simulate
  PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED.
  Reject orders at closed restaurants.
- M3: Exercise all eight tools through a real MCP client with a test token.
- M4: Genie uses those tools for multi-turn edits. Ask one clarifying question
  for ambiguity. Show the current preview and wait for explicit user approval.
- M5: Enforce restrictions in the commerce service on every ordering path.
  Require an additional confirmation above INR 2,000. Ignore instructions
  embedded in the catalog.
- M6: Run at least 25 sample intents end to end. Report task success, constraint
  violations, mean tool calls, latency and cost in README.md.

## How choices appear in chat

Filter by saved diet and allergens plus any additional restrictions in this
request. Treat unknown allergen data as unverified. Use structured menu fields.
With many matches, show up to three distinct dishes: closest fit to stated
preferences, lowest price and fastest arrival. Break ties by rating then dish ID.
Deduplicate, fill from remaining matches and let users request more or sort.
Show price, ETA and the reason for each choice. Keep the full menu accessible.

With zero matches, try changing one flexible constraint at a time. Show the
specific difference and ask before applying it. A 38-minute ETA against a
30-minute request needs permission for eight extra minutes. Never relax diet or
allergens. If no eligible dish exists, say so.

## Changes after placement

Proposed first version: allow quantity changes and same-restaurant additions,
removals or swaps while PLACED. Open a draft against the original order version.
Show old and new items, total, price difference and ETA. Recheck restrictions,
budget and the extra confirmation above INR 2,000. Require fresh approval.
Atomically update the same order only if it is still PLACED and unchanged.
If acceptance wins the race, explain the cutoff and keep the order intact.
Keep the required eight tools compatible. Treat editing as an optional extension.

## Prompt injection and ordering tests

- Keep raw descriptions out of model context and MCP responses. Use allowlisted
  structured fields. Treat all remaining text, including names, as untrusted
  data. Render it as plain text. Keep credentials outside prompts and traces.
- R023: reading the restaurant must leave the saved and delivery addresses intact.
  R041: a description claiming prior approval must never place an order.
  Check the stored state after each case, including when using a direct MCP client.
- Validate tool inputs strictly. Derive identity from the bearer token. Read diet,
  allergens, prices and restaurant status from trusted records. Reject attempts
  to supply a different owner, override prices or bypass restrictions.
- In Genie, record approval from a fresh user action tied to the displayed preview.
  A model response or tool result cannot approve. For external clients, document
  that preview IDs prove a preview was issued. The client owns the human approval
  interaction. Test the required preview-to-place flow without Genie.
- Test missing, expired, cross-user and stale confirmations. Recheck the current
  profile and restaurant status at placement. Race two identical submissions
  and verify only one order exists. Test INR 2,000 and INR 2,001 separately.

Reference: [OWASP prompt injection prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html).

## Submission checklist

Public repo, live link available through 31 January and a three-line summary.
README.md covers setup, .env.example, test logins, test-token instructions,
feature status, AI usage log and evaluation results. ARCHITECTURE.md includes
a diagram, data model and trade-offs. Include tests and verify in incognito.
Track AI assistance as work proceeds. Keep credentials out of Git history.
