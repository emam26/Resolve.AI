import { expect, test } from "@playwright/test";

// Uses the real isolated browser_app backend (SQLite, no credentials or inference).
// No route fulfillment or mocked API responses.
test("real gateway API enforces roles and admin page renders disabled configuration", async ({ page, request, baseURL }) => {
  test.skip(process.env.VITE_AUTH_MODE === "production", "synthetic demo integration only");
  const url = (path: string) => new URL(path, baseURL).toString();
  const gateway = url("/api/v1/workspace/ai-gateway");
  expect((await request.get(gateway)).status()).toBe(401);
  for (const actor of ["customer_001", "support_001", "refund_approver_001"]) {
    const login = await request.post(url("/api/v1/auth/demo-login"), { data: { demo_actor_id: actor } });
    expect(login.ok()).toBeTruthy();
    const session = (await login.json()).session_id;
    const headers = { Authorization: "Bearer " + session };
    expect((await request.get(gateway, { headers })).status()).toBe(403);
    expect((await request.post(url("/api/v1/auth/logout"), { headers })).ok()).toBeTruthy();
  }
  await page.goto("/?surface=ai-gateway");
  await expect(page.getByRole("heading", { name: "Merchant admin access required" })).toBeVisible();
  const response = page.waitForResponse(r => new URL(r.url()).pathname === "/api/v1/workspace/ai-gateway" && r.status() === 200);
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
  const snapshot = await (await response).json();
  expect(snapshot.status).toBe("disabled");
  expect(snapshot.runtime).toBeNull();
  expect(snapshot.providers.map((p: { provider: string }) => p.provider)).toEqual(["groq", "gemini", "openrouter"]);
  expect(snapshot.providers.every((p: { credential_present: boolean }) => !p.credential_present)).toBeTruthy();
  await expect(page.getByText("Hosted inference disabled.", { exact: false })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Groq", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Google Gemini", exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "OpenRouter", exact: true })).toBeVisible();
  await expect(page.getByText("No provider attempts have been recorded.")).toBeVisible();
  const refreshed = page.waitForResponse(r => new URL(r.url()).pathname === "/api/v1/workspace/ai-gateway" && r.status() === 200);
  await page.getByRole("button", { name: "Refresh monitor" }).click();
  expect((await (await refreshed).json()).status).toBe("disabled");
  await page.getByRole("button", { name: "End session", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Merchant admin access required" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Groq", exact: true })).toHaveCount(0);
});
