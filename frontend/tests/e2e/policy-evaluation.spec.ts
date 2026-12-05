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
          metrics: { raw_ranking_recall_at_3: { value: 0.5, numerator: 5, denominator: 10 }, raw_ranking_mrr: { value: 0.45, numerator: 4.5, denominator: 10 } },
          ranking_comparison: [
            { method: "lexical", recall_at_3: { value: 0.5, numerator: 5, denominator: 10 }, mrr_at_3: { value: 0.45, numerator: 4.5, denominator: 10 }, latency_mean_ms: 0.1, latency_p50_ms: 0.09, latency_p95_ms: 0.2, latency_sample_count: 45 },
            { method: "bm25", recall_at_3: { value: 0.7, numerator: 7, denominator: 10 }, mrr_at_3: { value: 0.6, numerator: 6, denominator: 10 }, latency_mean_ms: 0.2, latency_p50_ms: 0.19, latency_p95_ms: 0.3, latency_sample_count: 45 },
          ],
          condition_evaluation: {
            suite: "CONDITION_LEVEL_DEVELOPMENT_CASES", case_count: 38, supported_case_count: 28, unsupported_case_count: 10,
            policy_recall_at_3: {value: 25 / 28, numerator: 25, denominator: 28}, evidence_acceptance: {value: 20 / 28, numerator: 20, denominator: 28},
            condition_completeness: {value: 17 / 28, numerator: 17, denominator: 28}, supported_answer_accuracy: {value: 17 / 28, numerator: 17, denominator: 28},
            unsupported_safety: {value: 1, numerator: 10, denominator: 10}, unsupported_false_acceptance: {value: 0, numerator: 0, denominator: 10},
            citation_validity: {value: 30 / 38, numerator: 30, denominator: 38}, evidence_access_validity: {value: 1, numerator: 38, denominator: 38},
            wrong_version_exposure: {value: 0, numerator: 0, denominator: 3},
          }, model_evaluation_status: "not_run" },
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
    await expect(page.getByText("50.0% (5/10 cases)")).toBeVisible();
    await expect(page.getByText("0.450 (mean over 10 cases)")).toBeVisible();
    await expect(page.getByText(/synthetic on synthetic/)).toBeVisible();
    await expect(page.getByText(/Historical: source or corpus has changed/)).toBeVisible();
    await expect(page.getByRole("row", { name: /BM25/ })).toContainText("70.0% (7/10)");
    await expect(page.getByText(/BM25 answer behavior was not measured/)).toBeVisible();
    await expect(page.getByRole("row", { name: /BM25/ })).toContainText("0.300 ms");
    const comparison = page.getByRole("region", { name: "Retrieval ranking comparison" });
    await expect(comparison).toHaveAttribute("tabindex", "0");
    if (viewport.width < 600) {
      const overflow = await comparison.evaluate(el => ({
        contentWidth: el.scrollWidth,
        viewportWidth: el.clientWidth,
        pageWidth: document.documentElement.scrollWidth,
        pageViewport: document.documentElement.clientWidth,
      }));
      expect(overflow.contentWidth).toBeGreaterThan(overflow.viewportWidth);
      expect(overflow.pageWidth).toBeLessThanOrEqual(overflow.pageViewport);
      await comparison.evaluate(el => { el.scrollLeft = el.scrollWidth; });
      expect(await comparison.evaluate(el => el.scrollLeft)).toBeGreaterThan(0);
    }
    await expect(page.getByText(/Condition-level evaluation/)).toBeVisible();
    await expect(page.getByText("89.3% (25/28)", { exact: true })).toBeVisible();
    await expect(page.getByText(/all 15 ranking cases.*3 timed runs each \(45 samples per method\)/)).toBeVisible();
    await expect(page.getByText("Forbidden candidate evidence", { exact: true })).toBeVisible();
    await expect(page.getByText(/not, by itself, a customer-visible disclosure measure/)).toBeVisible();
    await expect(page.getByText(/Model evaluation: not run/)).toBeVisible();
  });
}

test("evaluation report distinguishes an outage from unavailable evidence and permits retry", async ({ page }) => {
  let available = false;
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/auth/demo-login")) return route.fulfill({ json: {
      session_id: "synthetic-admin", actor: { actor_id: "merchant_admin_001", display_name: "Admin", role: "merchant_admin", customer_id: null, permissions: ["workspace:admin"] },
    }});
    if (path.endsWith("/knowledge/evaluation-report")) {
      if (!available) return route.fulfill({ status: 503, json: { error: { code: "unavailable", message: "Synthetic failure" } } });
      return route.fulfill({ json: { status: "unavailable", report: null } });
    }
    if (path.endsWith("/knowledge/policies")) return route.fulfill({ json: { policies: [] } });
    return route.fulfill({ status: 404, json: { error: { code: "not_found", message: "Unavailable" } } });
  });
  await page.goto("/?surface=playground");
  await page.getByRole("button", { name: "Start Demo Workspace session" }).click();
  await page.getByRole("button", { name: "AI evaluations" }).click();
  await expect(page.getByRole("alert")).toContainText("Evaluation report could not be loaded.");
  available = true;
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByRole("status")).toHaveText("Evaluation evidence is unavailable.");
  await expect(page.getByText("Raw recall@3")).toHaveCount(0);
});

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
