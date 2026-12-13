import { expect, test } from "@playwright/test";

test("opens the Rome claim and its supporting documents through the API proxy", async ({
  page,
}) => {
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Claims queue" }),
  ).toBeVisible();
  const detailResponse = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/api/claims/CLM-1001",
  );
  await page.getByRole("button", { name: /CLM-1001/ }).click();
  const response = await detailResponse;
  expect(response.ok()).toBe(true);
  expect(new URL(response.url()).origin).toBe(new URL(page.url()).origin);
  const detail = page.getByRole("article", { name: "Claim details" });
  await expect(detail.getByText(/^Rome, Italy.*Trip delay$/)).toBeVisible();
  await expect(
    detail.getByText("Hotel receipt", { exact: true }),
  ).toBeVisible();
  await detail
    .getByText("Meridian Air cancellation notice", { exact: true })
    .click();
  await expect(
    detail.getByText(/Flight MA 611 Rome FCO to Newark EWR/),
  ).toBeVisible();
});
