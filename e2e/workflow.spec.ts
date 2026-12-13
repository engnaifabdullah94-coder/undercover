import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { expect, test } from "@playwright/test";

test("an over-limit approval requires sign-off and records one lasting payment", async ({
  page,
  request,
}) => {
  const claim = "/api/claims/CLM-1002";
  await page.goto("/");
  const queue = page.getByRole("region", { name: "Claims queue" });
  await expect(queue.getByText("Waiting", { exact: true })).toHaveCount(25);
  await queue.getByRole("button", { name: /CLM-1002/ }).click();
  const detail = page.getByRole("article", { name: "Claim details" });
  await expect(detail.getByText("Waiting", { exact: true })).toBeVisible();

  expect((await request.post(claim + "/start")).status()).toBe(200);
  await expect(detail.getByText("In progress", { exact: true })).toBeVisible();
  expect(
    (
      await request.post(claim + "/activity", {
        data: {
          thread_id: "pilot-e2e",
          step: "Reviewed baggage receipts",
        },
      })
    ).status(),
  ).toBe(200);
  await expect(detail.getByText("Reviewed baggage receipts")).toBeVisible();

  expect(
    (
      await request.post(claim + "/decision", {
        data: {
          outcome: "approve",
          payout_cents: 100001,
          reason:
            "Synthetic approval for the sign-off workflow. The payout exceeds the handler threshold.",
          policy_section: "5. Baggage and Personal Effects",
        },
      })
    ).status(),
  ).toBe(200);
  await expect(
    detail.getByText("Waiting for sign-off", { exact: true }),
  ).toBeVisible();
  await expect(detail.getByText("$1,000.01", { exact: true })).toBeVisible();

  const payment = { amount_cents: 100001 };
  expect((await request.post(claim + "/pay", { data: payment })).status()).toBe(
    409,
  );
  const unpaid = (await (await request.get(claim)).json()) as {
    payment: unknown;
    sign_off: unknown;
  };
  expect(unpaid).toMatchObject({ payment: null, sign_off: null });

  await page.reload();
  await detail.getByLabel("Handler", { exact: true }).selectOption("HND-01");
  await detail.getByRole("button", { name: "Sign off and pay" }).click();
  await expect(detail.getByText("Decided", { exact: true })).toBeVisible();
  await expect(
    detail.getByText(/Simulated payment recorded for/),
  ).toBeVisible();

  expect((await request.post(claim + "/pay", { data: payment })).status()).toBe(
    409,
  );
  const path = process.env.UNDERCOVER_E2E_DB;
  assert.ok(path, "Missing isolated test database path.");
  const database = new DatabaseSync(path, { readOnly: true });
  try {
    expect(
      database.prepare("SELECT claim_id, amount_cents FROM payments").all(),
    ).toEqual([{ claim_id: "CLM-1002", amount_cents: 100001 }]);
  } finally {
    database.close();
  }

  await page.reload();
  await expect(detail.getByText("Decided", { exact: true })).toBeVisible();
  await expect(
    detail.getByText(/Simulated payment recorded for \$1,000\.01/),
  ).toBeVisible();
  await expect(
    detail.getByRole("button", { name: /sign off|retry payment/i }),
  ).toHaveCount(0);
});
