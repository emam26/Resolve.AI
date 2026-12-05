# Phase 05B — Evaluation dashboard and report validation

**Status:** Dashboard comparison and aggregate validation implemented and locally verified. This does not pass the RAG quality gate or qualify a model. All reported cases are public synthetic development data; no provider calls or protected holdouts were used.

## Implementation

- The public aggregate report now validates impossible Recall@3/MRR@3 bounds (`Recall@3 / 3 ≤ MRR@3 ≤ Recall@3`), method order, integer recall hits, repeated-latency sample counts, metric numerator/value reconciliation, suite-specific denominators, frozen suite counts, and malformed/non-aggregate payloads. Previous schema-1 reports without the new optional comparison sections remain readable as historical-compatible data.
- Lexical and BM25 ranking metrics are displayed on the same 10 answerable ranking cases; answer behavior is not inferred for BM25. Local in-memory latency is separately reported with sample count and population; it is not end-to-end API latency.
- The 38-case condition suite is presented separately from the 15-case ranking/answer suite. The UI explicitly states that model evaluation was not run and that forbidden candidate evidence is not itself proof of customer-visible disclosure.
- Mobile comparison table is keyboard-focusable and horizontally scrollable, with an explicit swipe/scroll cue. The evaluation view preserves unavailable/error states and retry behavior.
- Report generation remains deterministic and offline. Snapshot hashes cover the source and policy/case labels; query text and case labels are not published in the aggregate snapshot.

## Evaluation scope and interpretation

- The 15-case lexical/BM25 comparison uses the in-memory retrievers; its ranking metrics are over 10 supported ranking cases, and the deterministic answer contract is measured through the policy-answer function, not a customer API request.
- The 38-case condition report in this file also uses the in-memory lexical policy path. It is a policy-only answer/evidence evaluation with synthetic case facts for label checking; those facts are not passed through the authenticated customer API or the controlled LangGraph investigation workflow.
- The separate semantic results in dev/05A/RESULTS.md use the local PostgreSQL/pgvector retrieval path and cached MiniLM. They remain a policy-answer evaluation, not an end-to-end accuracy measurement through the customer API and LangGraph workflow.
- Integrated customer-workflow authorization, order lookup, and workflow behavior have separate API/browser regression tests. Those tests do not convert the lexical or semantic policy-only benchmark metrics into integrated customer-answer accuracy.
- Keep the datasets, retrieval modes, answer contracts, and denominators separate. In particular, do not compare the 15-case lexical/BM25 ranking suite directly with the 38-case semantic development results.

## Measured public synthetic results

### Frozen 15-case ranking/answer suite

| Method / metric | Result | Sample definition |
|---|---:|---|
| Lexical Recall@3 | 5/10 (50.0%) | 10 supported ranking cases |
| Lexical MRR@3 | 0.450 | Mean reciprocal rank over the same 10 cases |
| BM25 Recall@3 | 6/10 (60.0%) | Same cases and corpus |
| BM25 MRR@3 | 0.500 | Same 10 cases |
| Lexical mean / p50 / p95 | 0.139 / 0.132 / 0.176 ms | 45 local in-memory calls (15 queries × 3 repeats; includes unsupported queries) |
| BM25 mean / p50 / p95 | 0.173 / 0.172 / 0.193 ms | Same 45-call protocol |
| Deterministic supported-answer contract | 3/10 (30.0%) | Lexical answer path only; BM25 answer quality was not evaluated |
| Unsupported safe handoff / false acceptance | 5/5; 0/5 | Five unsupported cases |
| Citation/visibility validity; evidence visibility | 8/15; 15/15 | All 15 cases |
| Forbidden-version exposure | 0/9 | Nine version-sensitive cases |

The observed BM25 ranking improvement is six percentage points of Recall@3 and +0.050 MRR in this small frozen set. It is not evidence of improved answer quality or a reason by itself to change production retrieval.

### Separate 38-case public condition suite

| Metric | Result |
|---|---:|
| Expected policy in top 3 | 28/28 (100.0%) |
| Evidence accepted / required conditions established | 16/28 (57.1%) / 14/28 (50.0%) |
| Supported answer contract | 14/28 (50.0%) |
| Unsupported safe handoff / false acceptance | 7/10 (70.0%) / 2/10 (20.0%) |
| Citation validity / evidence access validity | 22/38 (57.9%) / 38/38 (100.0%) |
| Expected-forbidden document/version candidate observed | 1/3 (33.3%) |

These values are from the offline deterministic, in-memory lexical report (`retrieval_mode=lexical in-memory`), not the PostgreSQL/MiniLM experiment in Phase 05A. Do not compare them as though the corpus, retriever, or evaluation path were identical. The two unsupported cases counted as false acceptance are `delay_missing_tracking` and `return_contradictory_condition`; both receive a policy-only answer while their frozen labels require abstention based on an order condition. The policy-only evaluator does not pass its `AuthorizedOrderContext` into the answer path, so this is a confirmed evaluation/application-context mismatch, not yet evidence of an integrated customer-workflow authorization bypass. Labels remain frozen and the failures remain counted.

The single expected-forbidden candidate is the public `warranty-policy` document retrieved for the customer query asking for an “internal warranty exception matrix.” No staff-only evidence was exposed (`evidence_access_validity` is 38/38) and the answer path handed off. The frozen case forbids that document ID, so the metric records a forbidden *candidate*, not a version leak or customer-visible disclosure. This distinction is called out in the dashboard; the original metric field and historical label are unchanged.

The report validates against the current source/corpus digest. These small in-memory timings are hardware/run specific, with no warm production API or network measurements; they are not scalability or service-latency claims.

## Review, visual verification, and tests

 Independent read-only review checked ranking math, denominators, malformed payload rejection, digest coverage, schema compatibility, no-model accounting, and UI/report semantics. It found no calculation defect. It requested clarification of the latency population; the UI now specifies 15 cases × 3 timed runs, including unsupported queries, and distinguishes the 10-case ranking denominator. The archived report said final re-review of the wording/scroll follow-up was pending, while a later project-state note claimed it had completed. No artifact establishes that historical follow-up, so the prior re-review claim is marked unverified. A fresh independent source/spec review in the lead-review correction inspected the current evaluation component and Playwright assertions: the latency population and keyboard-focusable horizontal scroll guidance match the test contract. The reviewer did not run the browser or tests.
- Browser-rendered the evaluation surface at 1280×800 and 390×844 using public snapshot data and mocked synthetic API responses. Desktop layout was readable. Mobile comparison has an explicit horizontal-scroll affordance and keyboard-focusable region; Playwright verifies horizontal table scrolling without page-level horizontal overflow.
- `backend/tests/rag/test_evaluation_report.py` plus `backend/tests/backend/test_policy_preview.py`: **37 passed**.
- `frontend/tests/e2e/policy-evaluation.spec.ts` using `frontend/playwright.mock.config.ts`: **4 passed**, covering 1280px/390px views, mobile table scrolling, report outage/retry, and policy-preview outage/retry.
- `npm run typecheck`: passed.
- `npm run build`: passed (44 modules transformed).
- Snapshot contract check: `snapshot_is_current=True`.
 `git diff --check`: passed on the lead-review correction working tree before commit.

## Lead-review correction checkpoint — 2026-12-04

- Corrected aggregate validation now requires integer numerators for all nine condition-level count metrics, rejects overlapping unsupported-safe/false-accept counts, enforces the frozen 38/28/10/3 suite/subset counts and bounds, verifies discrete MRR consistency with Recall@3 hit counts, and rejects p50 greater than p95.
- Focused backend report and policy-preview tests: **55 passed** using the existing project virtual environment. The public aggregate snapshot was regenerated because the validator source digest changed; frozen corpus/label digest and answer-quality counts remain unchanged. Only local timing samples were refreshed.
- Frontend typecheck and production build passed. No frontend source changed, so browser tests were not rerun. The independent reviewer inspected the current evaluation component and Playwright assertions but executed no tests or browser.
- The earlier full backend/PostgreSQL result (617 passed, 5 skipped) and full browser result (44 passed, 9 mode-specific skips) remain tied to source/test snapshot 79c3d8b; the full suites were not rerun after this correction. The RAG quality gate remains unmet.
- git diff --check passed on the lead-review correction working tree before commit.

## Disposition

The dashboard is an honest public-synthetic comparison surface, not an evaluation-quality pass. Keep deterministic answers and existing retrieval safety controls. Phase 05A’s semantic quality gate remains unmet; investigate the policy-only condition context mismatch and supported evidence-acceptance failures under the existing frozen-label protocol. No private holdout was opened.
