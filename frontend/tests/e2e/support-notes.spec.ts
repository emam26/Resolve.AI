import { expect, test } from "@playwright/test";

test("support notes stay separate from replies and gap conflicts remain visible", async ({ page }) => {
  let posted = "";
  await page.route("**/api/v1/**", async route => {
    const request = route.request(); const url = new URL(request.url());
    const json = (body: unknown, status = 200) => route.fulfill({status, json: body});
    if (url.pathname === "/api/v1/auth/demo-login") return json({session_id: "support-session", actor: {actor_id: "agent", display_name: "Agent", role: "support_agent", customer_id: null, permissions: []}});
    if (url.pathname === "/api/v1/support/inbox") return json({conversations: [{conversation_id: "conv_1", customer_id: "customer_1", order_id: null, channel: "widget", state: "HUMAN_ACTIVE", assigned_staff_id: "agent", messages: []}]});
    if (url.pathname.endsWith("/internal-notes")) {
      if (request.method() === "GET") return json({notes: []});
      posted = request.postDataJSON().content;
      return json({note_id: "note_1", author_staff_id: "agent", content: posted, created_at: "2026-12-01T00:00:00Z"});
    }
    if (url.pathname === "/api/v1/knowledge/gaps") return json({gaps: [{gap_id: "gap_1", conversation_id: "conv_1", customer_question: "Can I change my email?", status: "OPEN", revision: 3}], next_cursor: null});
    if (url.pathname === "/api/v1/knowledge/gaps/gap_1") {
      expect(request.postDataJSON()).toEqual({status: "REVIEWING", expected_revision: 3});
      return json({error: {code: "knowledge_gap_conflict", message: "The knowledge gap changed; refresh and retry.", details: {}}}, 409);
    }
    return json({error: {message: "Not found"}}, 404);
  });
  await page.goto("/?surface=support");
  await page.getByRole("button", {name: /Start Demo Support session/}).click();
  await page.getByRole("button", {name: /conv_1/}).click();
  const notes = page.getByRole("region", {name: "Internal notes"});
  await notes.getByLabel("Internal note", {exact: true}).fill("Private staff context");
  await notes.getByRole("button", {name: "Add internal note"}).click();
  await expect(notes.getByText("Private staff context")).toBeVisible();
  expect(posted).toBe("Private staff context");
  await expect(page.locator(".staff-transcript")).not.toContainText("Private staff context");
  const gaps = page.getByRole("region", {name: "Knowledge gaps"});
  await gaps.getByRole("button", {name: "Start review"}).click();
  await expect(gaps.getByRole("alert")).toContainText("refresh and retry");
});

test("knowledge gap pages expose the full queue and reset after status changes", async ({page}) => {
  const requests: string[] = [];
  await page.route("**/api/v1/**", async route => {
    const request = route.request(); const url = new URL(request.url());
    const json = (body: unknown) => route.fulfill({json: body});
    if (url.pathname === "/api/v1/auth/demo-login") return json({session_id: "support-session", actor: {actor_id: "agent", display_name: "Agent", role: "support_agent", customer_id: null, permissions: []}});
    if (url.pathname === "/api/v1/support/inbox") return json({conversations: []});
    if (url.pathname === "/api/v1/knowledge/gaps") {
      const before = url.searchParams.get("before"); const status = url.searchParams.get("status");
      expect(url.searchParams.get("limit")).toBe("50"); requests.push(`${status}:${before ?? "first"}`);
      if (status === "REVIEWING") return json({gaps: [], next_cursor: null});
      return json({gaps: [{gap_id: before ? "gap_51" : "gap_1", conversation_id: "conv_1", customer_question: before ? "Older question" : "Newest question", status: "OPEN", revision: 1}], next_cursor: before ? null : "gap_1"});
    }
    if (url.pathname === "/api/v1/knowledge/gaps/gap_51") return json({gap_id: "gap_51", status: "RESOLVED", revision: 2});
    return route.fulfill({status: 404, json: {error: {message: "Not found"}}});
  });
  await page.goto("/?surface=support");
  await page.getByRole("button", {name: /Start Demo Support session/}).click();
  const gaps = page.getByRole("region", {name: "Knowledge gaps"});
  await expect(gaps.getByText("More gaps are available.", {exact: false})).toBeVisible();
  await gaps.getByRole("button", {name: "Next gaps"}).click();
  await expect(gaps.getByText("Older question")).toBeVisible();
  await expect(gaps.getByRole("button", {name: "Next gaps"})).toBeDisabled();
  await gaps.getByRole("button", {name: "Previous gaps"}).click();
  await expect(gaps.getByText("Newest question")).toBeVisible();
  await gaps.getByRole("button", {name: "Next gaps"}).click();
  await gaps.getByRole("button", {name: "Resolve gap"}).click();
  await expect(gaps.getByText("Newest question")).toBeVisible();
  await gaps.getByLabel("Gap status").selectOption("REVIEWING");
  await expect(gaps.getByText("No gaps in this status.")).toBeVisible();
  expect(requests).toContain("OPEN:gap_1");
  expect(requests).toContain("REVIEWING:first");
});
