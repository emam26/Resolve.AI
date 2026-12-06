import { expect, test } from "@playwright/test";

test("public landing and access routes do not create sessions or call external identity services", async ({ page }) => {
  const calls: string[] = [];
  await page.route("**/api/v1/**", route => { calls.push(route.request().url()); return route.abort(); });
  await page.route("**/accounts.google.com/**", route => { calls.push(route.request().url()); return route.abort(); });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: /Support that understands/ })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Application surfaces" })).toHaveCount(0);
  // The native buttons expose selected state independently of decorative previews.
  await page.locator(".pub-view-buttons").getByRole("button", { name: "Knowledge base" }).click();
  await expect(page.locator("#product .pub-preview-body h2")).toHaveText("Knowledge base");
  await page.getByRole("button", { name: "Next step" }).click();
  await expect(page.locator(".pub-step-detail h3")).toHaveText("Connect the evidence");
  await page.getByText("Can I create my own workspace?", { exact: true }).click();
  await expect(page.getByText("This version uses administrator-provisioned accounts.", { exact: false })).toBeVisible();
  await page.getByRole("navigation", { name: "Public navigation" }).getByRole("link", { name: "Sign up" }).click();
  await expect(page.getByRole("heading", { name: "Create your account." })).toBeVisible();
  await expect(page.getByRole("button", { name: "Create account" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Continue with Google" })).toBeDisabled();
  await expect(page.getByText("Google sign-in is not configured yet.")).toBeVisible();
  await page.getByRole("link", { name: "Log in" }).click();
  await expect(page.getByRole("heading", { name: "Welcome back." })).toBeVisible();
  await expect(page.getByRole("button", { name: "Continue with Google" })).toBeDisabled();
  if (process.env.VITE_AUTH_MODE === "production") {
    await expect(page.getByLabel("Username")).toBeVisible();
    await expect(page.getByLabel("Password")).toBeVisible();
    await expect(page.getByRole("button", { name: "Sign in", exact: true })).toBeVisible();
  } else {
    await expect(page.getByRole("link", { name: "Open demo workspace" })).toHaveAttribute("href", "/?surface=overview");
  }
  expect(calls).toEqual([]);
});

test("mobile public navigation and access screens fit 320px", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 760 });
  await page.goto("/");
  await expect(page.getByRole("navigation", { name: "Public navigation" })).not.toBeVisible();
  await page.getByRole("button", { name: "Menu", exact: true }).click();
  await page.getByRole("navigation", { name: "Public navigation" }).getByRole("link", { name: "Sign up" }).click();
  await expect(page.getByRole("heading", { name: "Create your account." })).toBeVisible();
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
