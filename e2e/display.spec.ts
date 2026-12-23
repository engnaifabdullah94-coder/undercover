import { expect, test } from "@playwright/test";

test("every item amount stays on one line on a phone", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const rows = page
    .getByRole("region", { name: "Claims queue" })
    .getByRole("listitem");
  await expect(rows).toHaveCount(25);

  const lineCounts: number[] = [];
  for (const row of await rows.all()) {
    const id = await row.getByText(/^CLM-\d+$/).innerText();
    await row.getByRole("button").click();
    const detail = page.getByRole("article", { name: "Claim details" });
    await expect(detail.getByText(id, { exact: true })).toBeVisible();
    lineCounts.push(
      ...(await detail.locator(".items .mono").evaluateAll((amounts) =>
        amounts.map((amount) => {
          const range = document.createRange();
          range.selectNodeContents(amount);
          return range.getClientRects().length;
        }),
      )),
    );
  }
  expect(lineCounts).toEqual(Array<number>(68).fill(1));
});

test("the page links to an SVG favicon that loads", async ({
  page,
  request,
}) => {
  await page.goto("/");
  const icon = page.locator('link[rel="icon"]');
  await expect(icon).toHaveAttribute("href", "/favicon.svg");
  const response = await request.get("/favicon.svg");
  expect(response.ok()).toBe(true);
  expect(response.headers()["content-type"]).toBe("image/svg+xml");
});
