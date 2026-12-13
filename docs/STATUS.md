# Status

Phases 1 and 2 of the pilot are complete. FastAPI seeds 25 claims on first startup and preserves their order and status across restarts. USD fields ending in `_cents` hold integer cents. The approval limit is 100,000 cents.

## Run locally

From the repository root, install dependencies with `uv sync` and `npm install`. Run `npm run dev` for the backend and dashboard or `npm run dev:backend` for the API alone. Open `http://127.0.0.1:8000/docs` to try the API operations.

- `GET /api/health` reports backend health.
- `GET /api/claims` lists claims in source order.
- `GET /api/claims/CLM-1001` returns the Rome claim, evidence, policy, plan, add-ons and customer history.
- `GET /api/policy-wording` returns the policy text.

Each workflow action uses a separate POST under `/api/claims/{claim_id}`.

- `/start` starts a waiting claim.
- `/decision` records `outcome`, `reason`, `policy_section` and `payout_cents`. Send `null` for the payout on a decline or referral.
- `/sign-off` records the authorized `handler_id` and a UTC timestamp. The queue stays at `waiting_for_sign_off` until payment succeeds. Claim detail includes the recorded sign-off.
- `/pay` takes `amount_cents` and records one simulated payment. SQLite checks the exact approved amount and any required sign-off within the payment transaction. Duplicate or ineligible requests return 409.

SQLite defaults to `undercover.db` in the working directory. Set `UNDERCOVER_DB` before startup to use a different file.

## Local checks

Run `uv run pytest -q backend` for the API, persistence and payment tests. Run `npm run check:python` for formatting, lint, types and Python tests. For the full suite including the browser smoke test, use a temporary database in PowerShell.

```powershell
$env:UNDERCOVER_DB = Join-Path $env:TEMP ("undercover-" + [guid]::NewGuid() + ".db")
npm run check
Remove-Item Env:UNDERCOVER_DB
```

The dashboard and agent still check health only. Agent tests use scripted replies.
