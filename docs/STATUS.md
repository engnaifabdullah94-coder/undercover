# Status

Phases 1 through 4 of the pilot are complete. FastAPI seeds 25 claims on first startup and preserves their order and status across restarts. USD fields ending in `_cents` hold integer cents. The approval limit is 100,000 cents.

## Run locally

From the repository root, install dependencies with `uv sync` and `npm install`. Run `npm run dev` for the backend and dashboard or `npm run dev:backend` for the API alone. Open `http://127.0.0.1:8000/docs` to try the API operations.

- `GET /api/health` reports backend health.
- `GET /api/claims` lists claims in source order.
- `GET /api/claims/CLM-1001` returns the Rome claim, evidence, policy, plan, add-ons and customer history.
- `GET /api/policy-wording` returns the policy text.
- `GET /api/handlers` lists handlers authorized to sign off over-limit payouts.
- `GET /api/instructions` returns the read-only agent instructions.
- `GET /api/claims/{claim_id}/activity` lists steps in recording order.
- `GET /api/claims/{claim_id}/activity/{thread_id}` lists steps for one run. The agent records steps through `POST /api/claims/{claim_id}/activity` with `thread_id` and `step`.

Each workflow action uses a separate POST under `/api/claims/{claim_id}`.

- `/start` starts a waiting claim.
- `/decision` records `outcome`, `reason`, `policy_section` and `payout_cents`. Send `null` for the payout on a decline or referral.
- `/sign-off` records the authorized `handler_id` and a UTC timestamp. The queue stays at `waiting_for_sign_off` until payment succeeds. Claim detail includes the recorded sign-off.
- `/pay` takes `amount_cents` and records one simulated payment. SQLite checks the exact approved amount and any required sign-off within the payment transaction. Duplicate or ineligible requests return 409.

SQLite defaults to `undercover.db` in the working directory. Set `UNDERCOVER_DB` before startup to use a different file.

## Handler dashboard

Open `http://localhost:5173` after starting `npm run dev`. Select a claim to review its status, evidence, decision and recorded activity. Use **Agent instructions** to read the instructions served by the API.

The queue and selected claim refresh about every two seconds. If an agent run stalls, the dashboard shows the status and last recorded step reported by the API. Agent recovery is outside the dashboard workflow.

For an approval awaiting sign-off, select an authorized handler and choose **Sign off and pay**. Payment starts only after sign-off succeeds. If payment fails after sign-off, reload the page and choose **Retry payment**. The selected claim stays in the URL. The dashboard reads the saved sign-off and submits the exact approved amount.

## Run the claims agent

Start the backend and set `OPENROUTER_API_KEY` in `.env` for a live run. The default model is `openai/gpt-6-luna` with low reasoning effort. Set `MODEL_NAME` to override it.

- `uv run -m agent` works all waiting claims in queue order.
- `uv run -m agent CLM-1001` works only that waiting claim.

The agent reads evidence and instructions through the API. Each run has its own thread ID and records visible steps as it works. Eligible approvals trigger simulated payment. Over-limit approvals wait for a handler through the backend sign-off operation. If a run ends before recording a decision, the claim remains in progress and the CLI skips it on later runs.

## Local checks

- `uv run pytest -q agent backend` verifies the API and agent workflows with scripted model replies and temporary databases.
- `npm run check:python` checks Python formatting, lint, types and tests.
- `npm run check:ts` checks TypeScript formatting, lint, types and dashboard tests.
- `npm run e2e` checks the Rome claim through Vite's proxy. Playwright starts separate local servers on ports 5174 and 8001 with a temporary SQLite database.
- `npm run check` runs the full local suite.

Live model accuracy has not been evaluated.
