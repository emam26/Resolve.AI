import { expect, test } from "@playwright/test";

for (const viewport of [{ width: 1280, height: 800 }, { width: 390, height: 844 }]) {
  test(`policy preview and aggregate results stay usable at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.route("**/api/v1/**", async route => {
      const path = new URL(route.request().url()).pathname;
      if (path.endsWith("/auth/demo-login")) return route.fulfill({ json: {
        session_id: "synthetic-admin", actor: { actor_id: "merchant_admin_001", display_name: "Admin", role: "merchant_admin", customer_id: null, permissions: ["workspace:admin"] },
      }});
      if (path.endsWith("/knowledge/playground")) return route.fulfill({ json: {
        answer: null, evidence: [], grounded: false, needs_handoff: true,
        retrieval_mode: "lexical", generation_mode: "deterministic", citation_ids: [],
      }});
      if (path.endsWith("/knowledge/evaluation-report")) return route.fulfill({ json: {
        status: "historical", report: { measurement_time_utc: "2026-12-03T00:00:00Z", suite: "synthetic", corpus: "synthetic", case_count: 15, supported_case_count: 10, retrieval_mode: "lexical in-memory", generation_mode: "deterministic", source_sha256: "synthetic", corpus_labels_sha256: "synthetic", code_revision: null,
          metrics: { raw_ranking_recall_at_3: { value: 0.5, numerator: 5, denominator: 10 } } },
      }});
      if (path.endsWith("/knowledge/policies")) return route.fulfill({ json: { policies: [] } });
      return route.fulfill({ status: 404, json: { error: { code: "not_found", message: "Unavailable" } } });
    });
    await page.goto("/?surface=playground");
    await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
    await page.getByLabel("Preview question").fill("Unsupported question");
    await page.getByRole("button", { name: "Run policy preview" }).click();
    await expect(page.getByText("No supported policy answer. Human handoff required.")).toBeVisible();
    if (viewport.width < 600) await page.getByRole("button", { name: "Open navigation" }).click();
    await page.getByRole("button", { name: "AI evaluations" }).click();
    await expect(page.getByText("Raw recall@3")).toBeVisible();
    await expect(page.getByText(/Historical: source or corpus has changed/)).toBeVisible();
  });
}

test("preview distinguishes an outage and permits retry", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/auth/demo-login")) return route.fulfill({ json: {
      session_id: "synthetic-admin", actor: { actor_id: "merchant_admin_001", display_name: "Admin", role: "merchant_admin", customer_id: null, permissions: ["workspace:admin"] },
    }});
    if (path.endsWith("/knowledge/playground")) {
      calls++;
      if (calls === 1) return route.fulfill({ status: 503, json: { error: { code: "unavailable", message: "Synthetic failure" } } });
      return route.fulfill({ json: { answer: null, evidence: [], grounded: false, needs_handoff: true, retrieval_mode: "semantic_unavailable", generation_mode: "deterministic", citation_ids: [] } });
    }
    if (path.endsWith("/knowledge/policies")) return route.fulfill({ json: { policies: [] } });
    return route.fulfill({ status: 404, json: { error: { code: "not_found", message: "Unavailable" } } });
  });
  await page.goto("/?surface=playground");
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
  await page.getByLabel("Preview question").fill("Where is my order?");
  await page.getByRole("button", { name: "Run policy preview" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.getByRole("button", { name: "Run policy preview" }).click();
  await expect(page.getByText(/Policy retrieval is unavailable/)).toBeVisible();
  await expect(page.getByText("No supported policy answer. Human handoff required.")).toHaveCount(0);
});
