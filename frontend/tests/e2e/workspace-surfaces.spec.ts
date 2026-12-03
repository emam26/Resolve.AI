import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import { randomUUID } from "node:crypto";
import { startIsolatedBackend } from "./local-backend";

const isolatedPolicyTest = test.extend<{ isolatedRequest: APIRequestContext }>({
  isolatedRequest: async ({ playwright }, use) => {
    const backend = await startIsolatedBackend();
    try {
      const request = await playwright.request.newContext({ baseURL: backend.baseURL });
      try {
        await use(request);
      } finally {
        await request.dispose();
      }
    } finally {
      await backend.stop();
    }
  },
});

const adminActor = {
  actor_id: "merchant_admin_001",
  display_name: "Demo Merchant Admin",
  role: "merchant_admin",
  customer_id: null,
  permissions: ["workspace:admin"],
};

async function installWorkspaceApi(page: Page, options: { failPolicyListUntilRetry?: boolean } = {}) {
  let policyListRetryAllowed = false;
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const fulfill = (body: unknown, status = 200) => route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(body),
    });

    if (url.pathname === "/api/v1/auth/demo-login" && request.method() === "POST") {
      return fulfill({ session_id: "admin-session", actor: adminActor });
    }
    if (url.pathname === "/api/v1/ops/summary") {
      return fulfill({
        total_conversations: 4,
        active_conversations: 2,
        waiting_conversations: 1,
        resolved_conversations: 1,
        pending_refund_reviews: 1,
        recent_activity: [{
          conversation_id: "conv_1001",
          state: "HANDOFF_QUEUED",
          order_id: "order_1001",
          customer_id: "customer_001",
          assigned_staff_id: null,
          activity_type: "message",
          last_activity_at: "2026-11-23T10:00:00Z",
        }],
      });
    }
    if (url.pathname === "/api/v1/knowledge/policies" && request.method() === "GET") {
      if (options.failPolicyListUntilRetry && !policyListRetryAllowed) {
        return fulfill({ error: { code: "service_unavailable", message: "Synthetic policy catalog unavailable.", details: {} } }, 503);
      }
      if (options.failPolicyListUntilRetry) return fulfill({ policies: [] });
      return fulfill({ policies: [{
        document_id: "delivery-policy",
        document_version: "v2",
        section: "Delayed shipments",
        release_id: "release_2026_11_01",
        status: "published",
        visibility: "public",
        text: "Contact support for an updated estimate.",
      }] });
    }
    if (url.pathname === "/api/v1/knowledge/policies/delivery-policy") {
      return fulfill({
        document_id: "delivery-policy",
        policies: [{
          document_id: "delivery-policy",
          document_version: "v2",
          section: "Delayed shipments",
          release_id: "release_2026_11_01",
          status: "published",
          visibility: "public",
          text: "Contact support for an updated estimate.",
        }],
      });
    }
    if (url.pathname === "/api/v1/knowledge/policies/delivery-policy/versions") {
      return fulfill({ versions: [] });
    }
    if (url.pathname === "/api/v1/workspace/team") {
      return fulfill({ team: [adminActor] });
    }
    if (url.pathname === "/api/v1/workspace/settings") {
      return fulfill({
        merchant_name: "ResolveAI Demo Merchant",
        policy_source: "POLICY_CORPUS",
        policy_retrieval_mode: "lexical",
        response_generation_mode: "deterministic",
        database_ready: true,
        commerce_database_configured: false,
      });
    }
    return fulfill({ error: { code: "not_found", message: "Unhandled workspace route", details: {} } }, 404);
  });
  return { allowPolicyListRetry: () => { policyListRetryAllowed = true; } };
}

test("workspace overview and knowledge catalog use authorized API data", async ({ page }) => {
  await installWorkspaceApi(page);
  await page.goto("/?surface=overview");
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
  await expect(page.getByRole("heading", { name: /^Welcome, .+\.$/ })).toBeVisible();
  await expect(page.locator(".crumb")).toContainText("ResolveAI");
  await expect(page.getByText("LOCAL SYNTHETIC DEMO", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "One workspace for support, knowledge, and refund review." })).toBeVisible();
  await expect(page.getByRole("button", { name: /Active conversations\s+2/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /Waiting for support\s+1/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /Refunds awaiting review\s+1/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /Published public policy versions\s+1/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "Open inbox" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Test AI" })).toHaveCount(0);
  await expect(page.getByText("Total conversations: 4", { exact: true })).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "Operations summary updated" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Needs attention" })).toBeVisible();
  await page.getByRole("button", { name: "Knowledge base" }).click();
  await expect(page.getByRole("heading", { name: "Knowledge base" })).toBeVisible();
  await expect(page.getByText("delivery-policy · v2", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /delivery-policy.*v2/ }).click();
  await expect(page.getByRole("heading", { name: "delivery-policy" })).toBeVisible();
  await expect(page.getByText("Contact support for an updated estimate.", { exact: true })).toBeVisible();
});

test("knowledge catalog errors are not shown as an empty result and can be retried", async ({ page }) => {
  const api = await installWorkspaceApi(page, { failPolicyListUntilRetry: true });
  await page.goto("/?surface=knowledge");
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();

  await expect(page.getByRole("alert")).toContainText("Synthetic policy catalog unavailable.");
  await expect(page.getByText("Policy catalog unavailable", { exact: true })).toBeVisible();
  await expect(page.getByText("No policies found", { exact: true })).toHaveCount(0);

  api.allowPolicyListRetry();
  await page.getByRole("button", { name: "Search catalog" }).click();
  await expect(page.getByText("No policies found", { exact: true })).toBeVisible();
  await expect(page.getByText("Policy catalog unavailable", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("overview metrics remain readable without page overflow across desktop and phone widths", async ({ page }) => {
  await installWorkspaceApi(page);
  await page.goto("/?surface=overview");
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
  await expect(page.getByRole("button", { name: /Published public policy versions\s+1/ })).toBeVisible();

  for (const width of [1920, 1440, 1280, 1024, 768, 390, 320]) {
    await page.setViewportSize({ width, height: width < 500 ? 844 : 900 });
    await expect(page.locator(".overview-metrics")).toBeVisible();
    await expect(page.locator(".overview-metric")).toHaveCount(4);
    const hasHorizontalOverflow = await page.evaluate(() =>
      document.documentElement.scrollWidth > window.innerWidth || document.body.scrollWidth > window.innerWidth,
    );
    expect(hasHorizontalOverflow, `unexpected horizontal page overflow at ${width}px`).toBe(false);
  }
});

test("remaining workspace surfaces stay within the viewport from desktop to narrow phones", async ({ page }) => {
  const surfaces = [
    ["tickets", "Support tickets"],
    ["orders", "Orders"],
    ["playground", "Retrieval playground"],
    ["evaluations", "AI evaluations"],
    ["onboarding", "Merchant onboarding"],
    ["integrations", "Store integration"],
    ["audit", "Audit history"],
  ] as const;

  for (const [surface, heading] of surfaces) {
    await page.goto(`/?surface=${surface}`);
    await expect(page.getByRole("heading", { name: heading, exact: true })).toBeVisible();
    for (const width of [1440, 768, 390, 320]) {
      await page.setViewportSize({ width, height: width < 500 ? 844 : 900 });
      const overflow = await page.evaluate(() => {
        const overflows = document.documentElement.scrollWidth > window.innerWidth || document.body.scrollWidth > window.innerWidth;
        const elements = overflows ? Array.from(document.querySelectorAll<HTMLElement>("body *"))
          .map((element) => ({
            tag: element.tagName.toLowerCase(),
            className: typeof element.className === "string" ? element.className : "",
            right: Math.round(element.getBoundingClientRect().right),
            width: Math.round(element.getBoundingClientRect().width),
            scrollWidth: element.scrollWidth,
          }))
          .filter((element) => element.right > window.innerWidth + 1)
          .slice(0, 5) : [];
        return { overflows, elements };
      });
      expect(overflow.overflows, `${surface} overflows horizontally at ${width}px: ${JSON.stringify(overflow.elements)}`).toBe(false);
    }
  }
});

test("store integration page states that live Shopify access is unavailable in V1", async ({ page }) => {
  await page.goto("/?surface=integrations");

  await expect(page.getByRole("heading", { name: "Store integration", exact: true })).toBeVisible();
  await expect(page.getByText(/No external store is linked\./)).toBeVisible();
  await expect(page.getByText(/Not available in V1\./)).toBeVisible();
  await expect(page.getByText("No live provider access", { exact: true })).toHaveCount(4);
  await expect(page.getByRole("button", { name: /Connect Shopify/i })).toHaveCount(0);
});

test("catalog inspection distinguishes no matches from a failed API request", async ({ page }) => {
  let catalogRequests = 0;
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const fulfill = (body: unknown, status = 200) => route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(body),
    });
    if (path === "/api/v1/auth/demo-login" && request.method() === "POST") {
      return fulfill({ session_id: "catalog-admin-session", actor: adminActor });
    }
    if (path === "/api/v1/ops/summary") {
      return fulfill({ total_conversations: 0, active_conversations: 0, waiting_conversations: 0, resolved_conversations: 0, pending_refund_reviews: 0, recent_activity: [] });
    }
    if (path === "/api/v1/knowledge/policies" && request.method() === "GET") {
      catalogRequests += 1;
      return catalogRequests === 1
        ? fulfill({ policies: [] })
        : fulfill({ error: { code: "service_unavailable", message: "Synthetic catalog unavailable.", details: {} } }, 503);
    }
    return fulfill({ error: { code: "not_found", message: "No synthetic route.", details: {} } }, 404);
  });

  await page.goto("/?surface=playground");
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
  const query = page.getByRole("textbox", { name: "Policy search query" });
  await query.fill("a policy with no matches");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "No published policy records match this search." })).toBeVisible();

  await query.fill("retry the unavailable catalog");
  await page.getByRole("button", { name: "Search", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Synthetic catalog unavailable.");
  await expect(page.getByText("No published policy records match this search.", { exact: true })).toHaveCount(0);
});

test("a failed queue refresh retains the last successful rows and matching counts", async ({ page }) => {
  const supportActor = {
    actor_id: "support_001",
    display_name: "Demo Support Agent",
    role: "support_agent",
    customer_id: null,
    permissions: ["support:read", "support:write"],
  };
  const conversation = (id: string) => ({
    conversation_id: id,
    channel: "widget",
    state: "HANDOFF_QUEUED",
    order_id: "order_1001",
    customer_id: "customer_001",
    assigned_staff_id: null,
    messages: [],
  });
  let inboxRequests = 0;
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const fulfill = (body: unknown, status = 200) => route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(body),
    });
    if (path === "/api/v1/auth/demo-login" && request.method() === "POST") {
      return fulfill({ session_id: "support-session", actor: supportActor });
    }
    if (path === "/api/v1/support/inbox" && request.method() === "GET") {
      inboxRequests += 1;
      if (inboxRequests === 1) return fulfill({ conversations: [conversation("conv_parent_snapshot")] });
      if (inboxRequests === 2) return fulfill({ conversations: [conversation("conv_last_success")] });
      return fulfill({ error: { code: "service_unavailable", message: "Synthetic queue unavailable.", details: {} } }, 503);
    }
    return fulfill({ error: { code: "not_found", message: "No synthetic route.", details: {} } }, 404);
  });

  await page.goto("/?surface=tickets");
  await page.getByRole("button", { name: "Start Demo Support session" }).click();
  await page.getByRole("button", { name: "Refresh queue" }).click();
  const queue = page.getByRole("heading", { name: "Case follow-up queue" }).locator("xpath=../../..");
  await expect(queue).toContainText("conv_last_success");
  await page.getByRole("button", { name: "Refresh queue" }).click();
  await expect(page.getByRole("alert")).toContainText("Synthetic queue unavailable.");
  await expect(queue).toContainText("conv_last_success");
  await expect(queue).not.toContainText("conv_parent_snapshot");
  await expect(queue).toContainText("last available queue snapshot");
  await expect(page.locator(".metric-value").first()).toHaveText("1");
});

test("onboarding steps expose the selected step and remain keyboard operable", async ({ page }) => {
  await page.goto("/?surface=onboarding");
  const steps = page.getByRole("group", { name: "Merchant onboarding steps" });
  const connectStore = steps.getByRole("button", { name: /Connect store/ });
  await expect(steps.getByRole("button", { name: /Workspace & scope/ })).toHaveAttribute("aria-current", "step");
  await connectStore.focus();
  await connectStore.press("Enter");
  await expect(connectStore).toHaveAttribute("aria-current", "step");
  await expect(page.getByRole("heading", { name: "Connect Shopify, read only" })).toBeVisible();
  await expect(page.getByRole("status").filter({ hasText: "Step 2 of 4" })).toBeVisible();
});

test("widget-only mode does not expose staff surfaces", async ({ page }) => {
  await page.goto("/?surface=widget");
  await expect(page.getByRole("button", { name: "Start Demo Customer session" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Application surfaces" })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Conversations" })).toHaveCount(0);
  await expect(page.locator('section[aria-labelledby="refund-title"]')).toHaveCount(0);
});

test("workspace surfaces read from the local API", async ({ page }) => {
  await page.goto("/?surface=overview");
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
  await expect(page.getByRole("heading", { name: /^Welcome, .+\.$/ })).toBeVisible();
  await expect(page.getByText(/^Total conversations: \d+$/)).toBeVisible();
  await page.getByRole("button", { name: "Knowledge base" }).click();
  await expect(page.getByText("delivery-policy · v2", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /delivery-policy.*v2/ }).click();
  await expect(page.getByText("A delivery investigation may be opened", { exact: false })).toBeVisible();
  await page.getByRole("navigation", { name: "Application surfaces" }).getByRole("button", { name: "Overview" }).click();
  await page.getByRole("button", { name: "Open inbox" }).click();
  await page.getByRole("button", { name: "Start Demo Support session" }).click();
  await expect(page.getByRole("button", { name: "Handoff", exact: true })).toHaveAttribute("aria-pressed", "true");
});

isolatedPolicyTest("actual policy API enforces admin lifecycle and fails closed without an index updater", async ({ isolatedRequest: request }) => {
  const supportLogin = await request.post("/api/v1/auth/demo-login", {
    data: { demo_actor_id: "support_001" },
  });
  const adminLogin = await request.post("/api/v1/auth/demo-login", {
    data: { demo_actor_id: "merchant_admin_001" },
  });
  expect(supportLogin.ok()).toBeTruthy();
  expect(adminLogin.ok()).toBeTruthy();
  const supportHeaders = { Authorization: `Bearer ${(await supportLogin.json()).session_id}` };
  const adminHeaders = { Authorization: `Bearer ${(await adminLogin.json()).session_id}` };
  const documentId = `playwright-policy-${randomUUID()}`;
  const denied = await request.post("/api/v1/knowledge/policies", {
    headers: supportHeaders,
    data: {
      document_id: documentId,
      title: "Playwright policy",
      visibility: "public",
      sections: [{ section: "Window", text: "Thirty days." }],
    },
  });
  expect(denied.status()).toBe(403);
  const created = await request.post("/api/v1/knowledge/policies", {
    headers: adminHeaders,
    data: {
      document_id: documentId,
      title: "Playwright policy",
      visibility: "public",
      sections: [{ section: "Window", text: "Thirty days." }],
    },
  });
  expect(created.status()).toBe(201);
  const version = await created.json();
  const validation = await request.post(`/api/v1/knowledge/policies/${version.version_id}/validate`, { headers: adminHeaders });
  expect((await validation.json()).valid).toBeTruthy();
  const indexed = await request.post(`/api/v1/knowledge/policies/${version.version_id}/index`, { headers: adminHeaders });
  expect(indexed.status()).toBe(200);
  expect((await indexed.json()).state).toBe("FAILED");
  const publish = await request.post(`/api/v1/knowledge/policies/${version.version_id}/publish`, { headers: adminHeaders });
  expect(publish.status()).toBe(409);
  const audit = await request.get(`/api/v1/knowledge/policies/${version.version_id}/audit`, { headers: adminHeaders });
  expect(audit.ok()).toBeTruthy();
  expect((await audit.json()).events.every((event: { revision?: number | null }) => typeof event.revision === "number")).toBeTruthy();
});

function policyMutationResponse(status: string, revision: number) {
  return {
    version_id: "delivery-policy-v3",
    document_id: "delivery-policy",
    title: "delivery-policy",
    document_version: "v3",
    release_id: "release_2026_11_23",
    status,
    visibility: "public",
    revision,
    sections: [{ section: "Delayed shipments", text: "Contact support for a current estimate." }],
    index_state: status === "published" ? "ready" : "draft",
  };
}

async function installPolicyManagementApi(page: Page, options: { conflict?: boolean } = {}) {
  let currentStatus = "draft";
  let currentRevision = 2;
  let lastRequest: { method: string; path: string; body: Record<string, unknown> } | null = null;
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const fulfill = (body: unknown, status = 200) => route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(body),
    });
    const body = request.postDataJSON?.() ?? {};
    if (url.pathname === "/api/v1/auth/demo-login" && request.method() === "POST") return fulfill({ session_id: "admin-session", actor: adminActor });
    if (url.pathname === "/api/v1/knowledge/policies" && request.method() === "GET") {
      return fulfill({ policies: [
        { document_id: "delivery-policy", document_version: "v2", version_id: "delivery-policy-v2", title: "delivery-policy", section: "Delayed shipments", release_id: "release_2026_11_01", status: "published", visibility: "public", text: "Contact support for an earlier estimate.", revision: 4, is_active: true },
        { document_id: "delivery-policy", document_version: "v3", version_id: "delivery-policy-v3", title: "delivery-policy", section: "Delayed shipments", release_id: "release_2026_11_23", status: currentStatus, visibility: "public", text: "Contact support for a current estimate.", revision: currentRevision, is_active: currentStatus === "published" },
      ] });
    }
    if (url.pathname === "/api/v1/knowledge/policies/delivery-policy" && request.method() === "GET") {
      return fulfill({ document_id: "delivery-policy", policies: [{ document_id: "delivery-policy", document_version: "v3", version_id: "delivery-policy-v3", title: "delivery-policy", section: "Delayed shipments", release_id: "release_2026_11_23", status: currentStatus, visibility: "public", text: "Contact support for a current estimate.", revision: currentRevision, is_active: currentStatus === "published" }] });
    }
    if (url.pathname === "/api/v1/knowledge/policies/delivery-policy/versions" && request.method() === "GET") {
      return fulfill({ versions: [
        { ...policyMutationResponse("published", 4), version_id: "delivery-policy-v2", document_version: "v2", release_id: "release_2026_11_01", status: "published", sections: [{ section: "Delayed shipments", text: "Contact support for an earlier estimate." }] },
        policyMutationResponse(currentStatus, currentRevision),
      ] });
    }
    if (url.pathname === "/api/v1/knowledge/policies/delivery-policy-v3" && request.method() === "PATCH") {
      lastRequest = { method: request.method(), path: url.pathname, body };
      if (options.conflict) return fulfill({ error: { code: "revision_conflict", message: "The policy changed in another session.", details: { current_revision: 3 } } }, 409);
      currentRevision = 3;
      return fulfill(policyMutationResponse(currentStatus, currentRevision));
    }
    if (url.pathname === "/api/v1/knowledge/policies/delivery-policy-v3/validate" && request.method() === "POST") {
      return fulfill({ valid: true, errors: [], state: currentStatus.toUpperCase(), revision: currentRevision });
    }
    if (url.pathname === "/api/v1/knowledge/policies/delivery-policy-v3/index" && request.method() === "POST") {
      currentStatus = "testable";
      currentRevision = 3;
      return fulfill(policyMutationResponse(currentStatus, currentRevision));
    }
    if (url.pathname === "/api/v1/knowledge/policies/delivery-policy-v3/publish" && request.method() === "POST") {
      lastRequest = { method: request.method(), path: url.pathname, body };
      currentStatus = "published";
      currentRevision = 4;
      return fulfill(policyMutationResponse(currentStatus, currentRevision));
    }
    if (url.pathname === "/api/v1/knowledge/policies/delivery-policy/rollback" && request.method() === "POST") {
      lastRequest = { method: request.method(), path: url.pathname, body };
      currentStatus = "published";
      currentRevision = 5;
      return fulfill(policyMutationResponse(currentStatus, currentRevision));
    }
    if (url.pathname === "/api/v1/knowledge/policies/delivery-policy-v3/audit" && request.method() === "GET") {
      return fulfill({ events: [{ event_id: "audit-1", action: "publish", actor_id: "merchant_admin_001", from_status: "draft", to_status: "published", revision: 4, created_at: "2026-11-23T12:00:00Z" }] });
    }
    if (url.pathname === "/api/v1/ops/summary") return fulfill({ total_conversations: 0, active_conversations: 0, waiting_conversations: 0, resolved_conversations: 0, pending_refund_reviews: 0, recent_activity: [] });
    return fulfill({ error: { code: "not_found", message: "Unhandled policy test route", details: {} } }, 404);
  });
  return { getLastRequest: () => lastRequest };
}

test("admin can edit, publish, roll back, and inspect policy audit events", async ({ page }) => {
  const api = await installPolicyManagementApi(page);
  await page.goto("/?surface=knowledge");
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
  await page.getByRole("button", { name: /delivery-policy.*v3/ }).click();
  await expect(page.getByRole("heading", { name: "Edit draft content" })).toBeVisible();
  await page.getByLabel("Content").fill("Contact support for a current estimate and delivery investigation.");
  await page.getByRole("button", { name: "Save changes" }).click();
  await expect.poll(() => api.getLastRequest()?.body.expected_revision).toBe(2);
  await expect(page.getByRole("button", { name: "Publish version" })).toBeVisible();
  await page.getByRole("button", { name: "Publish version" }).click();
  await expect(page.getByText("published", { exact: true }).last()).toBeVisible();
  await page.getByRole("button", { name: "Validate" }).click();
  await expect(page.getByRole("status").filter({ hasText: "Validation passed" }).first()).toBeVisible();
  await page.getByRole("button", { name: "Refresh index" }).click();
  await page.getByRole("button", { name: "View audit" }).click();
  await expect(page.getByText("publish", { exact: true })).toBeVisible();
  await page.getByLabel("Rollback target").selectOption("v2");
  await page.getByRole("button", { name: "Rollback" }).click();
  await expect.poll(() => api.getLastRequest()?.body).toMatchObject({ target_version: "v2", expected_revision: 3 });
});

test("stale policy edits show a structured conflict and widget stays customer-only", async ({ page }) => {
  await page.goto("/?surface=widget");
  await expect(page.getByRole("navigation", { name: "Application surfaces" })).toHaveCount(0);
  await expect(page.getByText("Create draft", { exact: true })).toHaveCount(0);

  const managementPage = await page.context().newPage();
  await installPolicyManagementApi(managementPage, { conflict: true });
  await managementPage.goto("/?surface=knowledge");
  await managementPage.getByRole("button", { name: "Start Demo Workspace session" }).click();
  await managementPage.getByRole("button", { name: /delivery-policy.*v3/ }).click();
  await managementPage.getByLabel("Content").fill("A concurrent edit should be preserved.");
  await managementPage.getByRole("button", { name: "Save changes" }).click();
  await expect(managementPage.getByRole("alert")).toContainText("Conflict");
  await expect(managementPage.getByRole("alert")).toContainText("revision_conflict");
});
