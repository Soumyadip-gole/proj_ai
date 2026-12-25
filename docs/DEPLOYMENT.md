# Running the public release

[Open Twiggy Genie](https://twiggy-genie-x272.onrender.com/) · [Health](https://twiggy-genie-x272.onrender.com/health) · [Judge contract](API.md) · [Measured results](../README.md#release-evaluation)

## Uptime monitoring

Use an HTTPS monitor with the exact URL `https://twiggy-genie-x272.onrender.com/api/health`. Choose GET or HEAD every **10 minutes**, require HTTP 200 and allow 90 seconds for a cold start. For a GET body check, match `"status":"ok"`. No token or account is needed. This request checks the running web process and skips PostgreSQL and AI.

Render Free [sleeps after 15 minutes without inbound traffic](https://render.com/docs/free). External requests count while the monitor is running. An outage, free-hour exhaustion or a missed check can still interrupt service. Keep Render's own readiness check on `/health` for catalog and database connectivity.

## Browser check

Open the HTTPS link in a private tab. Allow time for Render Free to start after inactivity. Select **Try demo without email** for a new one-hour simulated customer. This account has its own cart, profile, conversation and order history. Signing out revokes access. A second demo creates another customer. There is no shared password. Use a simulated location and avoid personal information.

1. Ask “Hi, what can you do?” and then “non veg meal under ₹500”. The reply should show an ordering explanation followed by three eligible choices when available. Look for the search tool and the planner label. A provider failure displays a fallback notice.
2. Add a dish, change quantity and review the cart. A per-dish cap allows multiple portions. A saved budget applies to the order. Decline a preview and check that the cart remains editable.
3. Review again, approve and open Orders. Change a quantity before two minutes elapse. Check the old and new amounts, approve the edit, and confirm that the original order ID and cutoff are retained. Track and cancel while eligible.
4. Try a fresh demo and confirm its order list is empty. Set a vegetarian preference and request a non-veg meal. The server should reject the conflict.

**Normal registration** uses Supabase email confirmation. For external testers configure [email delivery](https://supabase.com/docs/guides/auth/auth-smtp) and the [redirect allow list](https://supabase.com/docs/guides/auth/redirect-urls) for the public HTTPS site. A demo session does not test mailbox delivery. Do not put customer passwords in the repository.

**Cold starts.** Visit [health](https://twiggy-genie-x272.onrender.com/health) once before the demo. A healthy release returns 120 restaurants and 3,000 dishes. Check this again after a restart. On a new account no orders should be visible. Sign out from the test browser before recording.

**What was tested.** The Codex browser used a fresh demo session on desktop and mobile. Cross-site demo creation returned 403. Invalid email login returned 401 with no session. A demonstration customer can use the whole simulated order flow without receiving email. Verify inbox delivery in a separate account.

## Judge and Inspector

Send a fresh request for each test identity. This PowerShell example keeps the bearer in memory. Open MCP Inspector in Streamable HTTP mode, set the exact endpoint below and supply the returned token in the private Bearer field. Direct MCP access works independently of Gemini and browser cookies.

```powershell
$site = 'https://twiggy-genie-x272.onrender.com'
$profile = '{"city":"Bengaluru","diet":"veg","allergens":["peanut"],"budget":500}'
$judge = Invoke-RestMethod "$site/api/eval/token" -Method Post -ContentType 'application/json' -Body $profile
$endpoint = "$site/mcp"
```

Use the [API contract](API.md) to inspect the 11 tools. Check an empty cart, search, menu and price. Review the server quote and ask for approval before placement. Try the same confirmation as another customer and expect a refusal. Simulated orders and evaluation identities write to the selected database. Keep the full evaluation runner on disposable PostgreSQL.

## Render web service

Deploy the repository root on branch `main` as one native Python 3.13 web service. The current instance uses the free plan in Singapore. Commit both lockfiles, Vite source assets and the public database CA. Build the browser before startup because FastAPI mounts the compiled directory at import time.

**Build**

```sh
uv sync --frozen --no-dev && npm --prefix web ci --include=dev && npm --prefix web run build
```

**Start**

```sh
export APP_ORIGIN="$RENDER_EXTERNAL_URL" MCP_BASE_URL="http://127.0.0.1:$PORT/mcp" && exec .venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --no-access-log
```

Render provides the public URL and port. Keep the public browser origin exact, without a trailing slash. The server calls its own MCP route over loopback. The health path is `/health` and queries the two catalog counts.

| Server setting | Purpose |
| --- | --- |
| `DATABASE_URL` | Private PostgreSQL session connection with an encoded password and TLS verification. Use the project’s session host on port 5432, with the project-qualified user, for IPv4 and LISTEN. |
| `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` | Supabase Auth endpoint and application publishable key. |
| `GENIE_MODEL` | `gemini/gemini-3.1-flash-lite` for deployed language planning. The local launcher defaults to `local`. |
| `GEMINI_API_KEY` | Server-only key for the selected Gemini model. |

Use Render’s Environment settings. Do not expose secrets through Vite, logs or Git. The [linked database](../supabase/README.md) already contains the schema and catalog. The build performs no migration or reseed. A session pooler preserves the connection used for order updates. Transaction pooling on port 6543 cannot keep that listener.

**Release procedure.** Deploy the selected GitHub revision manually. Verify the live revision and check the browser, public MCP client and SSE after each backend change. Use a fresh checkout for rollback testing and retain the existing Supabase data. The free [web service](https://render.com/docs/free) can sleep after 15 idle minutes. [Supabase](https://supabase.com/docs/guides/platform/going-into-prod) can pause low-activity free projects. Recheck both before judging and through the required hosting window.
