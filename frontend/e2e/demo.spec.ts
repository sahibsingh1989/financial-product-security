import { test, expect, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";

async function capture(page: Page, name: string) {
  if (process.env.CAPTURE_DOCS !== "true") return;
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: "../docs/" + name + ".png", fullPage: true, animations: "disabled" });
}

test("post, inspect both legs, trigger a rule and save an evidence-backed advisory", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const button = (name: string) => page.getByRole("button", { name, exact: true });
  const title = (name: string) => page.getByRole("heading", { name, exact: true });
  const config = await (await page.request.get("/config")).json();
  expect(config).toMatchObject({ demo: true, provider: "demo" });
  await page.goto("/");
  await button("Open analyst demo").click();
  await expect(title("Overview")).toBeVisible();
  await expect(page.getByText("Operating account", { exact: true }).first()).toBeVisible();
  await capture(page, "overview");
  await button("7D").click();
  await expect(page.getByText("Gross volume · 7 days")).toBeVisible();
  await button("New transfer").click();
  await page.getByLabel("Amount (USD)").fill("12.50");
  await button("Confirm transfer").click();
  const ordinary = page.getByRole("row").filter({ hasText: "$12.50" }).first();
  await ordinary.getByRole("button").click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("-$12.50", { exact: true })).toBeVisible();
  await expect(dialog.getByText("+$12.50", { exact: true })).toBeVisible();
  await expect(dialog.getByText("$0.00", { exact: true })).toBeVisible();
  await button("Close").click();
  await button("Simulate large transfer").click();
  await button("Confirm transfer").click();
  await expect(title("Large transaction")).toBeVisible();
  const caseUrl = page.url();
  await expect(page.getByText("High", { exact: true })).toBeVisible();
  await page.getByLabel("Investigation status").selectOption("investigating");
  await expect(button("Run investigation")).toBeEnabled();
  await button("Run investigation").click();
  await expect(page.getByText(/Demo provider · No live model/)).toBeVisible();
  await expect(page.locator(".refs .ref")).toHaveCount(2);
  await expect(page.getByRole("status")).toHaveCount(0);
  await capture(page, "investigation");
  await page.locator(".linked").first().click();
  await expect(dialog.getByText("-$7,500.00", { exact: true })).toBeVisible();
  await expect(dialog.getByText("+$7,500.00", { exact: true })).toBeVisible();
  await button("Close").click();
  await page.locator("summary").first().click();
  await expect(page.getByText("Request", { exact: false }).first()).toBeVisible();
  await page.getByRole("link", { name: "Operations" }).click();
  await expect(title("Alerts by severity")).toBeVisible();
  await capture(page, "operations");
  await button("Review alerts").click();
  await page.getByLabel("Severity").selectOption("high");
  await page.getByLabel("Search alerts").fill(caseUrl.split("/").pop()!);
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await page.locator("tbody button").click();
  await expect(page.getByLabel("Investigation status")).toHaveValue("investigating");
  await expect(title("Limitations")).toBeVisible();
  await page.getByRole("link", { name: "Event timeline" }).click();
  await page.getByLabel("Search events").fill("investigation");
  await expect(page.locator("summary").first()).toBeVisible();
  await page.getByRole("link", { name: "Investigations" }).click();
  await page.locator(".reportRow").first().click();
  await expect(title("Supporting evidence")).toBeVisible();
  await button("Sign out").click();
  await expect(title("Welcome back")).toBeVisible();
  expect(errors).toEqual([]);
});

test("a lost confirmation keeps the key and typed recipient for a safe retry", async ({ page }) => {
  const credentials = { username: "retry_" + randomUUID().slice(0, 12), password: randomUUID() };
  const headers = { "X-Requested-With": "Meridian" };
  const api = page.request;
  expect((await api.post("/auth/register", { data: credentials, headers })).status()).toBe(201);
  const create = async (owner: string) =>
    (await (await api.post("/accounts", { data: { owner, currency: "USD" }, headers })).json())
      .account_id;
  const source = await create("Spending");
  const recipient = await create("Reserve");
  await api.post("/deposits", {
    data: { destination_id: source, amount_cents: 10000 },
    headers: { ...headers, "Idempotency-Key": randomUUID() },
  });
  await page.goto("/");
  const keys: string[] = [];
  await page.route("**/transfers", async (route) => {
    keys.push(route.request().headers()["idempotency-key"]);
    const response = await route.fetch();
    expect(response.ok()).toBeTruthy();
    if (keys.length === 1) await route.abort();
    else await route.fulfill({ response });
  });
  await page.getByRole("button", { name: "New transfer" }).click();
  await page.getByRole("combobox", { name: "To", exact: true }).selectOption("external");
  await page.getByLabel("Recipient account ID").fill(recipient);
  await page.getByLabel("Amount (USD)").fill("5.00");
  await page.getByRole("button", { name: "Confirm transfer" }).click();
  await page.getByRole("button", { name: "Retry same request" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBeTruthy();
  expect(keys[0]).toBe(keys[1]);
  const history = await (await api.get("/transactions")).json();
  expect(history.filter((t: { kind: string }) => t.kind === "transfer")).toHaveLength(1);
  expect((await (await api.get("/accounts/" + recipient)).json()).balance_cents).toBe(500);
});

test("mobile customer registration, deposit, session restoration and role boundary", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const username = "case_" + randomUUID().slice(0, 12);
  const password = randomUUID();
  await page.goto("/");
  await page.getByRole("button", { name: "Create account" }).click();
  const credentials = async () => {
    await page.locator("[name=username]").fill(username);
    await page.locator("[name=password]").fill(password);
  };
  await credentials();
  await page.getByRole("button", { name: "Register" }).click();
  await page.getByRole("button", { name: "Add", exact: true }).click();
  await page.getByLabel("Account name").fill("Personal checking");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("button", { name: "Deposit", exact: true }).click();
  await page.getByLabel("Amount (USD)").fill("128.49");
  await page.getByRole("button", { name: "Confirm deposit" }).click();
  await expect(page.locator(".brandCard strong")).toHaveText("$128.49");
  await page.reload();
  await expect(page.locator(".brandCard strong")).toHaveText("$128.49");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByRole("button", { name: "Open menu" }).click();
  await expect(page.getByRole("link", { name: "Operations" })).toHaveCount(0);
  await page.getByRole("button", { name: "Sign out" }).click();
  await credentials();
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.locator(".brandCard strong")).toHaveText("$128.49");
});
