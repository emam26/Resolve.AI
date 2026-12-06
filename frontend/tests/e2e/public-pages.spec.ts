import { expect, test } from "@playwright/test";

test("public landing and access routes do not create sessions or call external identity services", async ({ page }) => {
  const calls: string[] = [];
  await page.route("**/api/v1/**", route => { calls.push(route.request().url()); return route.abort(); });
  await page.route("**/accounts.google.com/**", route => { calls.push(route.request().url()); return route.abort(); });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Support that understands/ })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Application surfaces" })).toHaveCount(0);
  // Public marketing never renders the internal workspace or evaluation views.
  await expect(page.getByRole("figure", { name: "ResolveAI product concept" })).toBeVisible();
  for (const text of ["ShopEase", "AI evaluations", "21 / 28", "Recent activity", "Needs attention"]) {
    await expect(page.getByText(text, { exact: true })).toHaveCount(0);
  }
  await expect(page.locator('main a[href*="surface="], main a[href="/app"]')).toHaveCount(0);
  const brand = page.locator(".pub-header .pub-brand");
  await expect(brand.locator(".pub-brand-mark img")).toHaveJSProperty("complete", true);
  await expect(brand.locator(".pub-brand-mark img")).toHaveJSProperty("naturalWidth", 1536);
  const mark = await brand.locator(".pub-brand-mark").boundingBox();
  const wordmark = await brand.locator(".pub-brand-wordmark").boundingBox();
  expect(mark && wordmark).toBeTruthy();
  expect(Math.abs(mark!.y + mark!.height / 2 - wordmark!.y - wordmark!.height / 2)).toBeLessThan(2);
  expect(mark!.width).toBeLessThanOrEqual(32);
  await page.getByRole("button", { name: "Next step" }).click();
  await expect(page.locator(".pub-step-detail h3")).toHaveText("Connect the evidence");
  await page.getByText("How can my team get started?", { exact: true }).click();
  await expect(page.getByText("Workspace access is provisioned by an administrator", { exact: false })).toBeVisible();
  await expect(page.getByRole("link", { name: "Sign up", exact: true })).toHaveCount(0);
  await expect(page.locator('a[href="/signup"]')).toHaveCount(0);
  await expect(page.locator('.pub-hero a[href="/contact"]')).toHaveText(/Let’s talk/);
  await expect(page.locator('.pub-final a[href="/contact"]')).toHaveText(/Let’s talk/);
  await page.getByRole("navigation", { name: "Public navigation" }).getByRole("link", { name: /Let’s talk/ }).click();
  await expect(page).toHaveURL(/\/contact$/);
  await expect(page.getByRole("heading", { name: "Let’s talk about your support." })).toBeVisible();
  await expect(page.getByRole("button", { name: "Create account" })).toHaveCount(0);
  await expect(page.locator("form")).toHaveCount(0);
  const contact = process.env.VITE_PUBLIC_CONTACT_EMAIL?.trim();
  if (contact) {
    await expect(page.getByRole("link", { name: /Email ResolveAI/ })).toHaveAttribute("href", `mailto:${contact}?subject=ResolveAI%20service%20enquiry`);
    await expect(page.getByText("Nothing is sent automatically.", { exact: false })).toBeVisible();
  } else {
    await expect(page.getByRole("status")).toContainText("Contact details coming soon.");
    await expect(page.locator('a[href^="mailto:"]')).toHaveCount(0);
  }
  await page.getByRole("link", { name: "Log in" }).click();
  await expect(page.getByRole("heading", { name: "Welcome back." })).toBeVisible();
  await expect(page.getByRole("link", { name: "Contact us" })).toHaveAttribute("href", "/contact");
  await expect(page.getByRole("button", { name: "Continue with Google" })).toBeDisabled();
  if (process.env.VITE_AUTH_MODE === "production") {
    await expect(page.getByLabel("Username")).toBeVisible();
    await expect(page.getByLabel("Password")).toBeVisible();
    await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeVisible();
  } else {
    await expect(page.getByRole("link", { name: "Open demo workspace" })).toHaveAttribute("href", "/?surface=overview");
  }
  await page.goto("/signup");
  await expect(page.getByRole("heading", { name: "Let’s talk about your support." })).toBeVisible();
  await expect(page.getByRole("button", { name: "Create account" })).toHaveCount(0);
  expect(calls).toEqual([]);
});

test("mobile public navigation and access screens fit 320px", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 760 });
  await page.goto("/");
  await expect(page.getByRole("navigation", { name: "Public navigation" })).not.toBeVisible();
  await page.getByRole("button", { name: "Menu", exact: true }).click();
  await page.getByRole("navigation", { name: "Public navigation" }).getByRole("link", { name: /Let’s talk/ }).click();
  await expect(page.getByRole("heading", { name: "Let’s talk about your support." })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.getByRole("link", { name: "Back to home" }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

test("legacy direct surface routes remain supported", async ({ page }) => {
  await page.goto("/?surface=widget");
  if (process.env.VITE_AUTH_MODE === "production") {
    await expect(page.getByRole("heading", { name: "Welcome back." })).toBeVisible();
  } else {
    await expect(page.getByRole("heading", { name: "ShopEase support" })).toBeVisible();
  }
  await expect(page.getByRole("navigation", { name: "Public navigation" })).toHaveCount(0);
});
