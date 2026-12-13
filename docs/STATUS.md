# Status

Phase 1 of the pilot is complete. FastAPI seeds 25 claims on first startup and preserves their order and status across restarts. USD fields ending in `_cents` hold integer cents. The approval limit is 100,000 cents.

## Run locally

From the repository root, install dependencies with `uv sync` and `npm install`. Run `npm run dev` for the backend and dashboard or `npm run dev:backend` for the API alone. Open `http://127.0.0.1:8000/docs` to try the read-only routes.

- `GET /api/health` reports backend health.
- `GET /api/claims` lists claims in source order.
- `GET /api/claims/CLM-1001` returns the Rome claim, evidence, policy, plan, add-ons and customer history.
- `GET /api/policy-wording` returns the policy text.

SQLite defaults to `undercover.db` in the working directory. Set `UNDERCOVER_DB` before startup to use a different file.

## Local checks

Run `uv run pytest -q backend` for the API and persistence tests. For the full suite including the browser smoke test, use a temporary database in PowerShell.

```powershell
$env:UNDERCOVER_DB = Join-Path $env:TEMP ("undercover-" + [guid]::NewGuid() + ".db")
npm run check
Remove-Item Env:UNDERCOVER_DB
```

The dashboard and agent still check health only. Agent tests use scripted replies. Decisions, sign-off and payments remain planned.
