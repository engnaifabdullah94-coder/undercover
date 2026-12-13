# UnderCover claims pilot

Checked items have been verified. The starting point is a FastAPI health route, a LangChain agent that checks it, and a React health page with a Playwright smoke test.

Use only synthetic course records and isolated test databases. Use scripted model replies in every agent test. Keep the claims manual, evaluation files and held-out claims outside the pilot. Sign-in, real payments and customer messages are out of scope.

## Phase 1 — Load the queue and expose claim records

**Goal** — Give the dashboard and agent the same ordered records through FastAPI. Seed SQLite once so restarting preserves work. Store USD amounts in integer cents.

- [x] Run `uv run pytest -q backend` against a fresh database. Seed twice and verify exactly 25 unique waiting claims in `data/claims.json` order. Verify a restart preserves a changed status.
- [x] Use FastAPI TestClient to verify `GET /api/health` returns 200 with `{"status":"ok"}`, `GET /api/claims` returns 25 rows and `GET /api/claims/CLM-1001` returns the Rome claim with its story, dates, items, documents, policy POL-2001, plan, add-ons and customer CUS-3001 with history. An unknown ID returns 404.
- [x] Compare the wording endpoint with `data/policy_wording.md`. Check the seed input list contains only the queue, policies, customers, plans, handlers, company settings and wording. Verify the approval limit loads as 100,000 cents.

## Phase 2 — Enforce decisions and human sign-off

**Goal** — Make the backend enforce payment rules independently of the model. Keep decision, handler sign-off and simulated payment separate. Check the stored approval and requested amount together in a transaction.

- [x] In backend tests, start a waiting claim and verify it becomes in progress. A second start returns 409. Record approve, decline and refer on separate fixtures. Reload each decision and check its reason, policy section and applicable payout. Declines and referrals are decided and cannot be paid.
- [x] **Boundary test** — Use two isolated copies of a course claim with scripted approvals. At $1,000.00, a matching payment request succeeds without sign-off. At $1,000.01, verify the decision is approve and the queue says waiting for sign-off. Call `POST /api/claims/{id}/pay` directly with $1,000.01, then $1,000.00. Both return 409. Reopen the database and verify zero payments and unchanged pending status.
- [x] Submit a valid handler ID through the separate sign-off operation. Verify the handler and time are saved. Submit the exact approved payment, expect 200 and decided status, then retry and expect 409 with exactly one simulated payment. Reject a missing amount with 422 and an unknown handler with 404.
- [x] Send concurrent payment requests for the same approved claim and verify exactly one simulated payment is recorded.
- [x] Run `npm run check:python`. Inspect OpenAPI and route definitions for unique operation IDs, one-line docstrings and required inputs on every operation.

## Phase 3 — Run the claims agent and record progress

**Goal** — Retain `run(claim_id, thread_id)`, LangChain `create_agent` and the existing OpenRouter configuration. Fetch instructions and claim evidence through the API. Record visible actions as they happen so handlers can follow a run.

- [x] Run `uv run pytest -q agent backend` with the existing stub model and TestClient. Capture requests and confirm the agent reads the instructions, claim, evidence, policy, plan, customer history and wording before submitting a decision. Verify the agent has no file access tools or sign-off tool.
- [x] Script approve, decline and refer runs. Compare a sample approval calculation with the applicable wording, limits and deductible. Verify each saved explanation has two or three sentences and a relevant section reference. Confirm only eligible approvals are paid. Force an over-limit payment attempt and verify it remains unpaid.
- [x] Pause a stub run after the decision tool and before automatic payment. Read the claim activity API and verify ordered steps are visible before completion and isolated by claim and thread. Resume and verify the final outcome appears.
- [x] Exercise both CLI modes with a stub in tests. `uv run -m agent CLM-1001` targets only that waiting claim. `uv run -m agent` processes each waiting claim once in queue order, skips all other states and exits cleanly for an empty queue. Verify the default model is `openai/gpt-6-luna` with low reasoning effort and `MODEL_NAME` overrides it.

## Phase 4 — Build the handler dashboard

**Goal** — Replace the health page with a strict TypeScript queue and claim detail view. Poll the API while work progresses so handlers can follow changes without reloading.

- [x] Run `npm run check:ts`. Cover loading, empty, error and populated views in Vitest. Check all four status labels, full claim evidence, policy and history, ordered activity, decision, reasons, section and USD formatting such as $1,250.00.
- [x] Verify the instructions view matches the agent's API response and has no editing controls. Simulate successive polling responses and check new steps appear without duplicates or events from another selected claim.
- [x] Verify only pending approvals offer sign-off. Select a handler, sign off and request the approved payment only after sign-off succeeds. Simulate a refused sign-off and assert no payment request is sent.
- [x] Simulate successful sign-off followed by a failed payment. Reload the dashboard and verify the handler can retry payment using the recorded sign-off without signing again.
- [x] Update the existing Playwright smoke test to open the queue and select CLM-1001. Run `npm run e2e` and confirm the Rome claim and its supporting documents appear through Vite's API proxy.

## Phase 5 — Verify the local workflow and document operation

**Goal** — Prove the browser and backend agree on payment status and leave repeatable Windows instructions for the team.

- [x] Extend Playwright with a fresh temporary SQLite database and dedicated test servers so writes never reach a developer's queue. Open the dedicated dashboard at `http://127.0.0.1:5174/`, assert 25 waiting claims, and select a synthetic claim. Use the real API from the test to start it, add a step and approve $1,000.01. Wait for in progress, the step and then waiting for sign-off in the UI after each action.
- [x] In the same test, verify a direct payment attempt returns 409 and the API reports unpaid. Reload, select a handler and click sign-off. Assert decided status, one simulated payment for $1,000.01 and no sign-off control after another reload. Run `npm run e2e` twice from clean fixtures.
- [x] Start `npm run dev` separately and use Playwright MCP at `http://localhost:5173/` to inspect the queue, details, activity and read-only instructions. Check keyboard access, readable labels, brand fonts, colors and rounded panels against `docs/BRAND.md`.
- [x] Verify `docs/STATUS.md` covers `uv sync`, `npm install`, local startup, OpenRouter environment settings, both CLI modes and test commands. Run `npm run check` and require exit code 0, passing lint, formatting, type checks and Playwright, and at least 80% coverage for both Python and TypeScript. Stub tests verify workflow behavior only. Model accuracy remains unevaluated.

- [x] Verify Windows teardown on both success and intentional assertion failure. Two clean Playwright runs each passed both tests and exited with code 0. A temporary failure probe exited with code 1, shut down its servers, and was removed.

The full check exited 0 with 19 Python tests, 10 TypeScript tests, and 2 Playwright tests passing. Python coverage was 98.76% and TypeScript statement coverage was 96.58%, both above 80%.

During implementation, add tests with each change, check off verified criteria, update `docs/STATUS.md` and commit each phase with hooks enabled. Run the full check again after the final phase and report the results.
