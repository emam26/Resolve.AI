import { expect, test, type Page } from "@playwright/test";
import type { ActorRole, GatewayMonitorSnapshot } from "../../src/api";

const timestamp = "2026-12-03T12:00:00Z";
const admin = { actor_id: "merchant_admin_001", display_name: "Synthetic admin", role: "merchant_admin", customer_id: null, permissions: ["workspace:read"] };
const window = { scope_key: "rolling:account:groq:minute", request_limit: 10, token_limit: 5000, concurrency_limit: 1, requests_used: 2, tokens_used: 300, in_flight: 0, reset_at: timestamp };
const providers = ["groq", "gemini", "openrouter"].map((provider, index) => ({
  provider, priority: index + 1, enabled_in_config: false, credential_present: index === 0,
  verified_limits_configured: false, breaker: "unverified", models: [], windows: { minute: null, day: null },
}));
const disabled: GatewayMonitorSnapshot = {
  status: "disabled", generated_at: timestamp, dispatch_budget_seconds: 4, max_attempts: 3,
  cache_enabled: false, runtime: null, providers,
};
const configured: GatewayMonitorSnapshot = {
  ...disabled, status: "configured", cache_enabled: true,
  providers: [{
    ...providers[0], enabled_in_config: true, verified_limits_configured: true, breaker: "closed",
    windows: { minute: window, day: { ...window, request_limit: 100, token_limit: 50000 } },
    models: [{ model_id: "synthetic-model", lifecycle: "ACTIVE", health: "HEALTHY", free_eligible: true, privacy_eligible: true, evaluation_version: "synthetic-v1", cooldown_until: null }],
  }, ...providers.slice(1)],
  runtime: {
    scope: "process_since_start", since_utc: timestamp, requests: 4, accepted: 3, unaccepted: 1,
    attempts: 2, accounted_tokens: 300, unknown_usage_attempts: 1, alternate_attempts: 1,
    failover_requests: 1, failover_accepted: 1, cache_hit: 1, cache_shared: 1, cache_miss: 2, cache_bypass: 0,
    p95_gateway_ms: 820, latency_sample_count: 4,
    providers: { groq: { attempts: 2, transport_successes: 1, failures: 1, rate_limits: 1, accounted_tokens: 300, unknown_usage_attempts: 1, cancelled: 0, p95_attempt_ms: 200, latency_sample_count: 2 } },
    recent_attempts: [{ time_utc: timestamp, correlation_id: null, provider: "groq", result: "rate_limited", elapsed_ms: 200, accounted_tokens: 150, usage_known: false, ordinal: 1, recovery_probe: false }],
  },
};

async function mockApi(page: Page, role: ActorRole = "merchant_admin", reply: (count: number) => GatewayMonitorSnapshot | null | 403 = () => disabled) {
  let calls = 0;
  const actor = { ...admin, role, actor_id: "synthetic-" + role, customer_id: role === "customer" ? "synthetic-customer" : null };
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/auth/demo-login")) return route.fulfill({ json: { session_id: "synthetic-session", actor } });
    if (path.endsWith("/auth/login")) return route.fulfill({ json: { actor, csrf_token: "synthetic-csrf" } });
    if (path.endsWith("/me")) return route.fulfill({ json: actor });
    if (path.endsWith("/auth/logout")) return route.fulfill({ status: 204, body: "" });
    if (path.endsWith("/workspace/ai-gateway")) {
      const snapshot = reply(++calls);
      if (snapshot === 403) return route.fulfill({ status: 403, json: { error: { code: "forbidden", message: "Synthetic denial", details: {} } } });
      return snapshot ? route.fulfill({ json: snapshot }) : route.fulfill({ status: 503, json: { error: { code: "unavailable", message: "Synthetic failure", details: {} } } });
    }
    if (path.endsWith("/ops/summary")) return route.fulfill({ json: { total_conversations: 0, active_conversations: 0, waiting_conversations: 0, resolved_conversations: 0, pending_refund_reviews: 0, recent_activity: [] } });
    if (path.endsWith("/knowledge/policies")) return route.fulfill({ json: { policies: [] } });
    if (path.endsWith("/support/inbox")) return route.fulfill({ json: { conversations: [] } });
    if (path.endsWith("/refunds")) return route.fulfill({ json: { refunds: [] } });
    return route.fulfill({ status: 404, json: { error: { code: "not_found", message: "Synthetic route unavailable", details: {} } } });
  });
  return () => calls;
}

test("demo gateway is hidden until an admin session; disabled state and retry are honest", async ({ page }) => {
  test.skip(process.env.VITE_AUTH_MODE === "production", "demo-mode check");
  let failRefresh = false;
  const calls = await mockApi(page, "merchant_admin", () => failRefresh ? null : disabled);
  await page.goto("/?surface=ai-gateway");
  await expect(page.getByRole("heading", { name: "Merchant admin access required" })).toBeVisible();
  await expect(page.getByRole("navigation").getByRole("button", { name: "AI Gateway", exact: true })).toHaveCount(0);
  expect(calls()).toBe(0);
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
  await expect(page.getByText("Hosted inference disabled.", { exact: false })).toBeVisible();
  await expect(page.getByRole("navigation").getByRole("button", { name: "AI Gateway", exact: true })).toBeVisible();
  await expect(page.getByText("No provider attempts have been recorded.")).toBeVisible();
  const initialCalls = calls();
  failRefresh = true;
  await page.getByRole("button", { name: "Refresh monitor" }).click();
  await expect(page.getByRole("alert")).toContainText("last successful snapshot");
  failRefresh = false;
  await page.getByRole("button", { name: "Refresh monitor" }).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByText("Hosted inference disabled.", { exact: false })).toBeVisible();
  expect(calls()).toBeGreaterThanOrEqual(initialCalls + 2);
  await page.getByRole("button", { name: "End session", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Merchant admin access required" })).toBeVisible();
  await expect(page.getByRole("navigation").getByRole("button", { name: "AI Gateway", exact: true })).toHaveCount(0);
});

test("mobile gateway renders actual supplied metrics and stays within viewport", async ({ page }) => {
  test.skip(process.env.VITE_AUTH_MODE === "production", "demo-mode check");
  await page.setViewportSize({ width: 390, height: 844 });
  await mockApi(page, "merchant_admin", () => configured);
  await page.goto("/?surface=ai-gateway");
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
  await expect(page.getByText("synthetic-model", { exact: true })).toBeVisible();
  await expect(page.getByText("820 ms", { exact: true })).toBeVisible();
  await expect(page.getByText("50.0%", { exact: true })).toBeVisible();
  await expect(page.getByText("150 (reserved)", { exact: true })).toBeVisible();
  await expect(page.getByRole("progressbar", { name: "Rolling minute requests" })).toHaveAttribute("value", "2");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});

for (const role of ["support_agent", "refund_approver", "customer", "merchant_admin"] as const) {
  test("production navigation enforces gateway role: " + role, async ({ page }) => {
    test.skip(process.env.VITE_AUTH_MODE !== "production", "production-mode check");
    const calls = await mockApi(page, role);
    await page.goto("/?surface=ai-gateway");
    await page.getByLabel("Username").fill("synthetic");
    await page.getByLabel("Password").fill("synthetic-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    if (role === "merchant_admin") {
      await expect(page.getByRole("heading", { name: "AI Gateway", exact: true })).toBeVisible();
      await expect(page.getByText("Hosted inference disabled.", { exact: false })).toBeVisible();
      await expect(page.getByRole("navigation").getByRole("button", { name: "AI Gateway", exact: true })).toBeVisible();
      expect(calls()).toBeGreaterThanOrEqual(1);
    } else {
      if (role === "customer") {
        await expect(page.getByRole("heading", { name: "ShopEase support", exact: true })).toBeVisible();
      } else {
        await expect(page.getByRole("navigation").getByRole("button", { name: "Overview", exact: true })).toHaveAttribute("aria-current", "page");
      }
      await expect(page.getByRole("button", { name: "AI Gateway", exact: true })).toHaveCount(0);
      expect(calls()).toBe(0);
    }
  });
}

test("authorization denial clears the previously displayed gateway snapshot", async ({ page }) => {
  test.skip(process.env.VITE_AUTH_MODE === "production", "demo-mode check");
  let denied = false;
  await mockApi(page, "merchant_admin", () => denied ? 403 : configured);
  await page.goto("/?surface=ai-gateway");
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
  await expect(page.getByText("synthetic-model", { exact: true })).toBeVisible();
  denied = true;
  await page.getByRole("button", { name: "Refresh monitor" }).click();
  await expect(page.getByRole("alert")).toContainText("authorization is no longer available");
  await expect(page.getByText("synthetic-model", { exact: true })).toHaveCount(0);
  await expect(page.getByText("last successful snapshot", { exact: false })).toHaveCount(0);
});
