# Supabase setup

Use a separate Supabase project for each environment. The browser connects to the same FastAPI origin as the menu. Auth verifies the account on the server, and the backend owns browser sessions. The browser never has a PostgreSQL password. The app's genie schema stays outside the Data API. The schema owner is trusted to enforce ownership, as it bypasses RLS. Direct API roles cannot use the schema.

### Render deployment

The [live service](https://twiggy-genie-x272.onrender.com/) uses the existing catalog and an IPv4 session pooler. Check the exact session pool host, use port 5432 and supply `sslmode=verify-full` and the Git-tracked CA path as described below. The direct IPv6 connection on a development machine can work even if the cloud host cannot reach it. The deployment needs the application URL and publishable key for signup and login. Keep provider management tokens out of the app.

Demo sessions create a new simulated owner in the existing private schema without sending an Auth email. Judge tokens have a separate scope. See the [deployment guide](../docs/DEPLOYMENT.md) for verification, URL and email settings.

### Existing linked database

The initial migration through b4001 and the verified catalog have already been applied. Do not run the initial Alembic migration, a reset, a schema pull or a configuration push against that database. The hosted revision marker lives inside genie. The CLI tracks the hosted releases. Alembic remains the development path on an independent, disposable PostgreSQL instance.

The connection uses the app's ignored .env in the repository root. For a new device set SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, and DATABASE_URL from Connect. Browser login currently uses password verification and a local opaque cookie. Use a direct or session connection on port 5432 with sslmode=verify-full and sslrootcert=supabase/prod-ca-2021.crt. Run from the repository root so this relative path resolves. Obtain the public CA from the intended project's Database Settings. Keep the password URL-encoded and server-side.

After installing development dependencies in web, use the Windows executable from the checkout root in PowerShell.

```powershell
$cli = (Get-Item .\web\node_modules\@supabase\cli-windows-*\bin\supabase.exe).FullName
& $cli --version
& $cli projects list
& $cli db push --remote --dry-run
```

For a new machine sign in with the CLI login command and link the exact dashboard project reference before running the dry run. A Supabase connector sign-in is independent from this link. For new changes use migration new to create SQL under supabase/migrations. Review the preview and get approval before applying any hosted change. Config defaults are for local CLI tooling. Pushing those defaults could change live Auth.

### Fresh development setup

Install Python 3.13, uv and Node 22.12+ with npm. Run uv sync --locked in the root. In web run npm ci then npm run build. Follow the project README for the checksummed dataset. For a fresh and explicitly approved Supabase development database, apply the reviewed private migration with the linked CLI and use uv run python -m app.seed from the repository root. Keep integration tests and evaluations isolated on a separate disposable database.

For order streaming the backend needs a session connection for LISTEN and a proxy that preserves text/event-stream. PostgreSQL handles commit notifications. The browser never subscribes to the Supabase public table feed.
