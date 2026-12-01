import { expect, test, type Page } from "@playwright/test";

const supportActor = {
  actor_id: "support_001",
  display_name: "Demo Support Agent",
  role: "support_agent",
  customer_id: null,
  permissions: ["support:read", "support:reply"],
};

const linkedCase = {
  conversation_id: "conv_orders_001",
  channel: "widget",
  state: "HANDOFF_QUEUED",
  order_id: "order_1001",
  customer_id: "customer_001",
  assigned_staff_id: null,
  messages: [],
};

type InboxReply = { body: unknown; status?: number; delayMs?: number };

async function installOrdersApi(page: Page, inboxReply: (requestNumber: number) => InboxReply) {
  let inboxRequests = 0;
  const orderLookups: string[] = [];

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
      const reply = inboxReply(++inboxRequests);
      if (reply.delayMs) await new Promise((resolve) => setTimeout(resolve, reply.delayMs));
      return fulfill(reply.body, reply.status);
    }
    const caseOrderMatch = path.match(/^\/api\/v1\/support\/conversations\/([^/]+)\/order$/);
    if (caseOrderMatch && request.method() === "GET") {
      orderLookups.push(path);
      return fulfill({
        order_id: "order_1001",
        status: "delayed",
        payment_status: "paid",
        shipment_status: "delayed",
        estimated_delivery_date: "2026-11-30",
      });
    }
    return fulfill({ error: { code: "not_found", message: "Unhandled Orders test route.", details: {} } }, 404);
  });

  return { orderLookups: () => orderLookups, inboxRequests: () => inboxRequests };
}

test("Orders waits for its initial case queue, looks up a linked order, and retains rows after refresh failure", async ({ page }) => {
  const api = await installOrdersApi(page, (requestNumber) => requestNumber === 1
    ? { body: { conversations: [linkedCase] }, delayMs: 600 }
    : { body: { error: { code: "service_unavailable", message: "Synthetic queue unavailable.", details: {} } }, status: 503 });

  await page.goto("/?surface=orders");
  await page.getByRole("button", { name: "Start Demo Support session" }).click();

  await expect(page.getByRole("status").filter({ hasText: "Loading the authorized support queue" })).toBeVisible();
  await expect(page.getByText("No linked orders are available in the loaded support queue.")).toHaveCount(0);

  const caseSelect = page.getByLabel("Select case");
  await expect(caseSelect.getByRole("option", { name: "order_1001 · conv_orders_001" })).toBeAttached();
  await caseSelect.selectOption("conv_orders_001");
  await page.getByRole("button", { name: "Find order" }).click();
  const orderDetail = page.getByRole("heading", { name: "order_1001 · order detail" }).locator("xpath=../../..");
  await expect(orderDetail).toBeVisible();
  await expect(orderDetail).toContainText("delayed");
  expect(api.orderLookups()).toEqual(["/api/v1/support/conversations/conv_orders_001/order"]);

  await page.getByRole("button", { name: "Refresh queue" }).click();
  await expect(page.getByRole("alert")).toContainText("Synthetic queue unavailable.");
  await expect(caseSelect.getByRole("option", { name: "order_1001 · conv_orders_001" })).toBeAttached();
  await expect(page.getByRole("status").filter({ hasText: "Showing the last successfully loaded queue" })).toBeVisible();
  expect(api.inboxRequests()).toBe(2);
});

test("Orders distinguishes a successfully loaded empty queue", async ({ page }) => {
  await installOrdersApi(page, () => ({ body: { conversations: [] } }));

  await page.goto("/?surface=orders");
  await page.getByRole("button", { name: "Start Demo Support session" }).click();

  await expect(page.getByRole("status").filter({ hasText: "No linked orders are available in the loaded support queue." })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("status").filter({ hasText: "Loading the authorized support queue" })).toHaveCount(0);
});

test("Orders reports an initial queue failure instead of presenting it as empty, then recovers", async ({ page }) => {
  await installOrdersApi(page, (requestNumber) => requestNumber === 1
    ? { body: { error: { code: "service_unavailable", message: "Synthetic queue unavailable.", details: {} } }, status: 503 }
    : { body: { conversations: [linkedCase] } });

  await page.goto("/?surface=orders");
  await page.getByRole("button", { name: "Start Demo Support session" }).click();

  await expect(page.getByRole("alert")).toContainText("Synthetic queue unavailable.");
  await expect(page.getByText("No linked orders are available in the loaded support queue.")).toHaveCount(0);
  await page.getByRole("button", { name: "Refresh queue" }).click();
  await expect(page.getByLabel("Select case").getByRole("option", { name: "order_1001 · conv_orders_001" })).toBeAttached();
  await expect(page.getByRole("alert")).toHaveCount(0);
});
