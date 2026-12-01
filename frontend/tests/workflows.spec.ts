import { expect, test, type Page } from "@playwright/test";

async function login(page: Page, path = "/complaints", account = "officer") {
  const email = account === "officer" ? process.env.ROOTSIGNAL_TEST_EMAIL : process.env[`ROOTSIGNAL_TEST_${account.toUpperCase()}_EMAIL`];
  const password = account === "officer" ? process.env.ROOTSIGNAL_TEST_PASSWORD : process.env[`ROOTSIGNAL_TEST_${account.toUpperCase()}_PASSWORD`];
  if (!email || !password) throw new Error("Set the seeded test account email and password in the environment.");
  await page.goto(path, { waitUntil: "domcontentloaded" });
  await expect(page.getByRole("heading", { name: "Sign in", exact: true })).toBeVisible();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  const request = page.waitForRequest((item) => item.url().endsWith("/api/auth/login") && item.method() === "POST");
  const response = page.waitForResponse((item) => item.url().endsWith("/api/auth/login") && item.request().method() === "POST");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  expect((await request).headers()["x-rootsignal-request"]).toBe("1");
  expect((await response).status()).toBe(200);
}

test("Phase 2 gate: browser sign-in, complaint list and detail, sign-out", async ({ page }) => {
  const results = page.waitForResponse((item) => new URL(item.url()).pathname === "/api/complaints" && item.status() === 200);
  await login(page);
  await expect(page).toHaveURL(/\/complaints$/);
  const { total } = await (await results).json();
  expect(total).toBeGreaterThan(0);
  const first = page.getByRole("row").nth(1).getByRole("link");
  await expect(first).toBeVisible();
  await first.click();
  await expect(page.getByRole("heading", { name: /^Complaint #/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Status history" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.goto("/complaints");
  await expect(page.getByRole("heading", { name: "Sign in", exact: true })).toBeVisible();
});

test("officer files a complaint, posts a comment, resolves it, and checks similar reports", async ({ page }) => {
  const description = `Browser smoke: low water pressure outside the ward office ${Date.now()}.`;
  await login(page);
  await page.getByRole("link", { name: "New complaint" }).click();
  await page.getByLabel("Complaint description").fill(description);
  await page.getByLabel("Department").selectOption({ index: 1 });
  await page.getByLabel("Ward").selectOption({ index: 1 });
  await page.getByRole("button", { name: "Submit complaint" }).click();
  await expect(page.getByText(description, { exact: true })).toBeVisible();
  await page.getByLabel("Add a comment").fill("Field visit completed.");
  await page.getByRole("button", { name: "Post comment" }).click();
  await expect(page.getByText("Field visit completed.")).toBeVisible();
  await page.locator('select[name="status"]').selectOption("resolved");
  await page.getByRole("button", { name: "Save status and assignment" }).click();
  await expect(page.locator(".rs-pill[data-status=resolved]").first()).toBeVisible();
  await page.getByRole("link", { name: "Check a complaint" }).click();
  await page.getByLabel("Complaint description").fill(description);
  const response = page.waitForResponse((item) => item.url().endsWith("/api/intelligence/check"));
  await page.getByRole("button", { name: "Search for similar complaints" }).click();
  expect((await response).status()).toBe(200);
  await expect(page.getByRole("heading", { name: "Similarity results" })).toBeVisible();
});


test("citizen has a usable phone layout and no staff routes", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await login(page, "/complaints", "citizen");
  await expect(page.getByRole("heading", { name: "My complaints" })).toBeVisible();
  await expect(page.getByRole("row").nth(1)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  await page.getByRole("button", { name: "Toggle navigation" }).click();
  await expect(page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Complaints", exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Clusters", exact: true })).toHaveCount(0);
  await page.goto("/admin");
  await expect(page.getByRole("heading", { name: "Access restricted" })).toBeVisible();
});

test("admin sees live accounts, master data, and audit history", async ({ page }) => {
  await login(page, "/admin", "admin");
  await expect(page.getByRole("heading", { name: "Administration", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Users", exact: true }).click();
  await expect(page.getByText("Current account")).toBeVisible();
  await page.getByRole("link", { name: "Wards", exact: true }).click();
  await expect(page.getByRole("button", { name: "Rename" }).first()).toBeVisible();
  await page.getByRole("link", { name: "Audit log", exact: true }).click();
  await expect(page.getByRole("table")).toBeVisible();
});

test("prevention alert labels explain the source of each recommended action", async ({ page }) => {
  await page.route("**/api/intelligence/alerts", (route) => route.fulfill({ json: { items: [
    { id: 1, cluster_id: 1, title: "Water connection", week: "2026-11-16", current_count: 10, baseline_count: 3, state: "open", recommended_action: "Inspect the pressure regulator.", action_source: "hypothesis" },
    { id: 2, cluster_id: 2, title: "Waste collection", week: "2026-11-16", current_count: 8, baseline_count: 2, state: "open", recommended_action: "Review the missed pickup routes.", action_source: "review" },
  ] } }));
  await login(page, "/alerts");
  await expect(page.getByRole("heading", { name: "Prevention action from the root-cause hypothesis" })).toBeVisible();
  await expect(page.getByText("Inspect the pressure regulator.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Suggested investigation" })).toBeVisible();
  await expect(page.getByText("Review the missed pickup routes.")).toBeVisible();
});
