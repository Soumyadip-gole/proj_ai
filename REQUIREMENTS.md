# Twiggy Genie requirements

**Planning baseline · AI Engineer (Build) · 25 December 2026 IST.** All features below are pending.
The [signed-in brief](https://indiaaiopen.acciojob.com/aiopen/) defines M1–M6, G1–G3 and submission conditions. Product decisions below specify how Genie will meet them. See [API](docs/API.md), [architecture](ARCHITECTURE.md) and [build and evaluation plan](docs/PLAN.md).

## What a user can do

A customer can find a meal that fits their profile, change their mind, see exactly what will arrive and approve a simulated order. Genie and external MCP clients share one cart and the same commerce rules. Judges can test the entire order lifecycle directly without an LLM account. There is no real payment, restaurant dispatch or courier.

## Required scope and acceptance criteria

| Brief | Evidence for completion | Marks |
| --- | --- | ---: |
| M1 · Identity | Register, log in, log out, save address, city, diet, allergens and budget. Two simultaneous users cannot read or mutate one another's private data. | 10 |
| M2 · Commerce | Search by cuisine, veg, price, rating and ETA. Browse menus, manage a cart, simulate delivery, track and cancel. Preserve original IDs. Reject closed venues at checkout. | 15 |
| M3 · MCP | Issue fresh evaluation identities, expose eight typed tools at /mcp, demonstrate the full flow in MCP Inspector. Enforce valid preview IDs on the server. | 20 |
| M4 · Agent | Stream chat, show tool activity and a live cart, resolve follow-ups, clarify ambiguous requests and wait for a yes after preview. | 20 |
| M5 · Guardrails | Enforce diet, allergens, budgets, extra approval above INR 2,000 and injection resistance through every client. Exercise the tests in the plan. | 15 |
| M6 · Evals | Run at least 25 official intents end to end and report the five required metrics in README. Target all 40. | 10 |
| Engineering | Live service, repeatable setup, tests, README, ARCHITECTURE.md and an understandable walkthrough. | 10 |

The brief lists streaming with readable traces (G1), preference memory (G2) and pushed tracking (G3) as desirable. Include G1 in the web flow. Start with tracking on demand. Add G2 and G3 after the core passes. The first bonus candidate is **Hinglish** with the same tools and checks. The brief lists up to 30 bonus points. Voice, shared orders and contextual suggestions are deferred.

## Profile and catalog

- Use the original 120 restaurants and 3,000 dishes across six cities. Preserve IDs, prices, flags and coordinates. Show closed status when a user looks up a known restaurant. Use the simulator's is_open flag for availability.
- A web user chooses a city, delivery address and map location or a named demo location. A city-only test user gets an explicit simulated location in that city. Show when an ETA uses that approximation.
- Keep one active cart per user, one restaurant per cart. If switching restaurants, show the current cart and ask before replacing it. An empty cart cannot be previewed. Changing address or restrictions forces a recheck before checkout.
- Use catalog veg_type. Veg accepts veg, eggetarian accepts veg or egg, nonveg accepts all three, Jain requires veg plus jain_friendly. Combine saved allergens with request exclusions. Saved diet and allergens cannot be loosened by chat. If a diner asks for something incompatible, explain and offer an eligible alternative.
- Exclude dishes with missing or malformed restriction data. An empty verified list means no allergens listed in the dataset. Display that distinction. Unknown restrictions require clarification or refusal. Treat dietary tags and allergen lists as catalog evidence. Never guarantee absence of cross-contact.
- Use the saved budget as a default. A lower request limit applies immediately. Ask permission before exceeding either applicable limit and record a one-order exception for the specific new amount. Respect strict wording such as "under 300" versus "up to 300". A budget exception never replaces checkout approval.

## Conversation and recommendations

1. Start with a profile summary, search box and empty cart. On mobile, keep the cart summary reachable while reading the chat. Display tool names, safe summaries and outcomes. Hide tokens, raw tool payloads and private reasoning.
2. Extract cuisine, requested dish, quantity, spice, delivery limit, exclusions and price. Ask one specific question when a choice is unclear. "Make it two" with no referent needs a question. With one current item, set its quantity to two. A swap must preserve the original if the replacement fails.
3. Filter by city, availability and restrictions before ranking. Apply requested constraints to the resulting cart. Show price, estimated minutes, relevant diet and listed allergen information. Explain the reason for each suggestion using catalog facts.
4. **Many results.** Show at most three unique recommendations. Pick best match for stated preferences, then cheapest remaining, then fastest remaining. Prefer higher rating then lower dish ID on ties. If one item wins multiple labels, show it once and disclose which remaining option each comparison covers. Provide Show more, price sort and ETA sort with stable pages. Keep all eligible options browsable.
5. **No results.** Try one flexible constraint at a time. Show the smallest change in that unit and ask before applying it. For example, "The fastest match takes 38 minutes. Would eight extra minutes work?" If time and price each have an alternative, let the user choose. Never loosen diet or allergens. If no eligible option exists, say so and leave the cart intact.
6. Show the server preview with items, quantities, address summary, total, ETA and applicable warnings. Wait for the user's explicit yes or confirmation button. A refusal, edit or expired preview ends that approval flow. Above INR 2,000 require a second distinct approval naming the amount. The threshold is strictly greater than INR 2,000.
7. After placement show the order ID, status, ETA, edit countdown and cancellation controls. Show delivered or cancelled as terminal. Display actionable errors for a stale preview, expired edit, unavailable restaurant, ambiguous request or model outage. Keep cart and tracking usable when chat is unavailable.

## Two-minute order changes

This is a user-requested extension. Reserve the full first **120 seconds** in PLACED. Show a server-based countdown, e.g. "Edit order · 1:42 left". Acceptance begins at the original placement time plus 120 seconds. Include this window in the displayed preparation estimate. No edit resets the timer.

- Allow the owner to add, remove, swap or change quantities within the same restaurant. Keep the regular cart separate. Removing the last item offers explicit cancellation.
- Preview the old and new items, difference in rupees, revised total and updated ETA. Run all safety and budget checks and require a fresh yes, including a second approval if the new total exceeds INR 2,000.
- Save against the same order ID only while the original version is current and server time is strictly before the cutoff. Recheck state at commit. A late or conflicting edit leaves the last confirmed order intact. Show the current state and preserve a readable change history.
- Cancellation is allowed during PLACED. Explain the cutoff once ACCEPTED. A cancelled order cannot be changed or revived. Keep the mandatory eight tools available. Implement the edit extension after the basic lifecycle works.

## Evidence and delivery

Use the [release checklist](docs/PLAN.md#release-checklist). The submission needs a public repo, a working link through 31 January 2027 and three lines within 600 characters. The portal shows 27 December, 11:59 PM IST. The [public rules](https://acciojob.com/aiopen/rules) previously showed 26 December, 11:59 PM IST. Use the earlier date as the internal target and verify the portal before submission. Record actual test outcomes and actual AI assistance.
