import { test, expect, type Page } from "@playwright/test";

async function shot(page: Page, name: string) {
  if (process.env.CAPTURE_PREVIEW !== "1") return;
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: "../.runtime/" + name + ".png", animations: "disabled" });
}

async function enter(page: Page) {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Investigate a transfer" })).toBeVisible();
  await expect(page.locator("input")).toHaveCount(0);
  await page.getByRole("button", { name: "Open analyst demo" }).click();
  await expect(page.locator(".brandCard strong")).toHaveText("$58,883.00", { timeout: 15000 });
  await expect(page.getByRole("button", { name: "Add", exact: true })).toHaveCount(0);
}

test("fresh private workspace, investigated transfer, isolated second visitor and reset", async ({
  page,
  browser,
  baseURL,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("response", (response) => {
    if (response.status() >= 400) errors.push(response.status() + " " + response.url());
  });
  const config = await (await page.request.get("/config")).json();
  expect(config).toMatchObject({ hosted: true, returning: false, provider: "demo" });
  expect((await page.request.get("/ready")).ok()).toBeTruthy();
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Open analyst demo" })).toBeVisible();
  await shot(page, "hosted-entry");
  await enter(page);
  const cookie = (await page.context().cookies()).find((c) => c.name === "__Host-meridian_demo");
  expect(cookie).toMatchObject({ httpOnly: true, secure: true, sameSite: "Strict", path: "/" });
  await shot(page, "hosted-overview");
  const second = await browser.newPage({
    baseURL,
    ignoreHTTPSErrors: new URL(baseURL!).hostname === "127.0.0.1",
  });
  try {
    await enter(second);
    await page.getByRole("button", { name: "Simulate large transfer" }).click();
    await page.getByRole("button", { name: "Confirm transfer" }).click();
    await expect(page.getByRole("heading", { name: "Large transaction" })).toBeVisible();
    const alertId = page.url().split("/").pop();
    expect((await second.request.get("/security/alerts/" + alertId)).status()).toBe(404);
    await page.getByRole("button", { name: "Run investigation" }).click();
    await expect(page.getByText(/Demo provider · No live model/)).toBeVisible();
    await expect(page.locator(".refs .ref")).toHaveCount(2);
    await page.locator(".linked").first().click();
    await expect(page.getByRole("dialog").getByText("-$7,500.00", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Close", exact: true }).click();
    await page.reload();
    await expect(page.getByRole("heading", { name: "Supporting evidence" })).toBeVisible();
    expect((await (await second.request.get("/security/overview")).json()).reports).toHaveLength(0);
    await page.getByRole("button", { name: "Reset demo" }).click();
    await page.getByRole("button", { name: "Start fresh" }).click();
    await expect(page.locator(".brandCard strong")).toHaveText("$58,883.00", { timeout: 15000 });
    expect(await (await page.request.get("/transactions")).json()).toHaveLength(37);
    expect((await page.request.get("/security/alerts/" + alertId)).status()).toBe(404);
    expect((await second.request.get("/accounts")).status()).toBe(200);
    await page.getByRole("button", { name: "Sign out" }).click();
    await expect(page.getByRole("button", { name: "Open analyst demo" })).toBeVisible();
    expect((await page.request.get("/accounts")).status()).toBe(401);
    expect(errors).toEqual([]);
  } finally {
    await second.close();
  }
});

test("mobile reviewer can reach the guided action and inspect the case", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Open analyst demo" })).toBeInViewport();
  await shot(page, "hosted-mobile-start");
  await enter(page);
  const action = page.getByRole("button", { name: "Simulate large transfer" });
  await expect(action).toBeInViewport();
  await shot(page, "hosted-mobile");
  await action.click();
  await page.getByRole("button", { name: "Confirm transfer" }).click();
  await page.getByRole("button", { name: "Run investigation" }).click();
  await expect(page.getByRole("heading", { name: "Supporting evidence" })).toBeVisible();
  await expect(page.getByRole("status")).toHaveCount(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await shot(page, "hosted-mobile-case");
});
