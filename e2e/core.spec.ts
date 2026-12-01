import { randomUUID } from "node:crypto";
import { expect, test, type Page } from "../frontend/node_modules/@playwright/test/index.js";

const write = { "X-RootSignal-Request": "1" };
const officer = { email: "officer-e2e@example.test", password: "Local-E2E-Officer-42!" };

async function signIn(page: Page, credentials: typeof officer) {
  await page.getByLabel("Email", { exact: true }).fill(credentials.email);
  await page.getByLabel("Password", { exact: true }).fill(credentials.password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/complaints$/);
}

test("Chrome uses the real API and keeps roles in separate sessions", async ({ browser, page }) => {
  await page.goto("/health");
  const person = { email: `browser-api-${randomUUID()}@example.test`, password: "Local-Citizen-42!", name: "Browser Citizen" };
  const result = await page.evaluate(async ({ person, write }) => {
    const headers = { ...write, "Content-Type": "application/json" };
    const register = await fetch("/api/auth/register", { method: "POST", headers, body: JSON.stringify(person) });
    const { name: _name, ...credentials } = person;
    const login = await fetch("/api/auth/login", { method: "POST", headers, body: JSON.stringify(credentials) });
    const reference = await (await fetch("/api/reference")).json();
    const created = await fetch("/api/complaints", { method: "POST", headers, body: JSON.stringify({
      text: "Ward 5 water pressure dropped on Tuesday.",
      ward_id: reference.wards[0].id,
      department_id: reference.departments[0].id,
    }) });
    return { registered: register.status, signedIn: login.status, created: created.status, ticket: await created.json() };
  }, { person, write });
  expect([200, 201]).toContain(result.registered);
  expect(result.signedIn).toBe(200);
  expect(result.created).toBe(201);
  const path = `/api/complaints/${result.ticket.id}`;
  const staff = await browser.newContext();
  try {
    const staffPage = await staff.newPage();
    await staffPage.goto(new URL("/health", page.url()).href);
    const updated = await staffPage.evaluate(async ({ officer, path, write }) => {
      const headers = { ...write, "Content-Type": "application/json" };
      const login = await fetch("/api/auth/login", { method: "POST", headers, body: JSON.stringify(officer) });
      const update = await fetch(path, { method: "PATCH", headers, body: JSON.stringify({ status: "resolved" }) });
      return { signedIn: login.status, updated: update.status };
    }, { officer, path, write });
    expect(updated).toEqual({ signedIn: 200, updated: 200 });
  } finally {
    await staff.close();
  }
  const visible = await page.evaluate(async (path) => {
    const detail = await (await fetch(path)).json();
    const admin = await fetch("/api/admin/users");
    const me = await (await fetch("/api/auth/me")).json();
    return { status: detail.status, role: me.role, admin: admin.status };
  }, path);
  expect(visible).toEqual({ status: "resolved", role: "citizen", admin: 403 });
});

test("citizen submits a complaint and officer resolves and comments through the UI", async ({ browser, page }) => {
  const person = { email: `browser-ui-${randomUUID()}@example.test`, password: "Local-Citizen-42!" };
  const complaint = "Low water pressure near the Ward 5 playground.";
  const note = "Valve pressure restored after inspection.";
  const initial = await page.goto("/register");
  expect(initial?.status(), "Build the RootSignal frontend and point ROOTSIGNAL_E2E_DIST at its output.").toBe(200);
  await page.getByLabel("Full name").fill("Browser UI Citizen");
  await page.getByLabel("Email", { exact: true }).fill(person.email);
  await page.getByLabel("Password", { exact: true }).fill(person.password);
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page.getByRole("heading", { name: "My complaints" })).toBeVisible();
  await page.getByRole("link", { name: "New complaint" }).click();
  await page.getByLabel("Complaint description").fill(complaint);
  await page.getByLabel("Department").selectOption({ label: "Water" });
  await page.locator('select[name="ward_id"]').selectOption({ label: "Ward 5" });
  const submitted = page.waitForResponse((response) =>
    new URL(response.url()).pathname === "/api/complaints" && response.request().method() === "POST");
  await page.getByRole("button", { name: "Submit complaint" }).click();
  const created = await submitted;
  expect(created.status()).toBe(201);
  const ticketPath = `/complaints/${(await created.json()).id}`;
  await expect(page).toHaveURL(new URL(ticketPath, page.url()).href);
  await page.getByRole("navigation", { name: "Main navigation" }).getByRole("link", { name: "Complaints", exact: true }).click();
  await expect(page.getByRole("link", { name: complaint })).toHaveAttribute("href", ticketPath);
  await page.goto("/admin");
  await expect(page.getByRole("heading", { name: "Access restricted" })).toBeVisible();
  await expect(page).toHaveURL(/\/403$/);

  const staff = await browser.newContext({ baseURL: new URL(page.url()).origin });
  try {
    const staffPage = await staff.newPage();
    await staffPage.goto("/login");
    await signIn(staffPage, officer);
    await staffPage.locator('select[name="ward_id"]').selectOption({ label: "Ward 5" });
    await staffPage.getByRole("button", { name: "Apply filters" }).click();
    await staffPage.getByRole("link", { name: complaint }).click();
    await expect(staffPage).toHaveURL(new URL(ticketPath, page.url()).href);
    await staffPage.locator('select[name="status"]').selectOption("resolved");
    const saved = staffPage.waitForResponse((response) =>
      new URL(response.url()).pathname === `/api${ticketPath}` && response.request().method() === "PATCH");
    await staffPage.getByRole("button", { name: "Save status and assignment" }).click();
    expect((await saved).status()).toBe(200);
    await staffPage.getByLabel("Add a comment").fill(note);
    await staffPage.getByRole("button", { name: "Post comment" }).click();
    await expect(staffPage.getByText(note, { exact: true })).toBeVisible();
  } finally {
    await staff.close();
  }

  await page.goto(ticketPath);
  await expect(page.getByText(note, { exact: true })).toBeVisible();
  await expect(page.getByText(/^QA Officer ·/)).toBeVisible();
  const persisted = await page.request.get(`/api${ticketPath}`);
  expect((await persisted.json()).status).toBe("resolved");
});

test("dedicated server error page provides a way back", async ({ page }) => {
  await page.goto("/500");
  await expect(page.getByRole("heading", { name: "Something went wrong" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Return to dashboard" })).toHaveAttribute("href", "/");
});

test("staff sees the saved confidence and expected fix", async ({ page }) => {
  test.setTimeout(60_000);
  await page.goto("/login");
  await signIn(page, officer);
  await page.goto("/clusters");
  await expect(page.getByText("Hypothesis confidence Medium")).toBeVisible();
  await page.goto("/check");
  await page.getByLabel("Complaint description").fill("No water supply around the Ward 5 station.");
  const matched = page.waitForResponse((response) => new URL(response.url()).pathname === "/api/intelligence/check");
  await page.getByRole("button", { name: "Search for similar complaints" }).click();
  expect((await matched).status()).toBe(200);
  await expect(page.getByText("Expected fix", { exact: true })).toBeVisible();
  await expect(page.getByText("Inspect the water station pump.", { exact: true })).toBeVisible();
});
