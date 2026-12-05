# Phase 04 — Local implementation and verification results

## Phase 04 acceptance checkpoint — 2026-12-04

**Verified source revision:** `8a20a34929eea5ffb2dc6821d9489e7be03db1fa` on private local branch `codex/phase04-integration`. **Phase 04 status: READY_FOR_LEAD_REVIEW.** This is a local acceptance checkpoint, not a RAG release pass or V1 production-readiness claim. No remote push, merge, deployment, hosted inference, or cloud change occurred.

### Desktop/mobile visual acceptance

Inspected the running synthetic FastAPI browser app (`backend.tests.browser_app:create_browser_app`) and Vite UI at `http://127.0.0.1:18672/?surface=ai-gateway`, using its isolated SQLite/test configuration (backend port `18671`). At **1440×1000 desktop**, I reviewed the summary, gateway policy, all provider cards, and recent attempts. At **390×844 mobile**, I reviewed the full vertically stacked page, provider details, recent attempts, and opened the responsive navigation drawer. The mobile breadcrumb truncates the route label, while the page heading remains readable; no content or controls were clipped and no horizontal overflow was visible.

Verified refresh updated the snapshot timestamp; navigation to Overview and back worked; ending the synthetic admin session returned to the “Merchant admin access required” gate. The dashboard accurately shows hosted inference disabled, providers unconfigured/unverified, no capacity evidence, no provider attempts, and no latency measurements. **No confirmed visual or functional defect was found, so no UI source was changed.** The temporary viewport override was reset and the synthetic session was ended. Screenshots were inspected live but not saved as new artifacts.

### Carried-forward verification at this code revision

- Full PostgreSQL-enabled backend regression: **577 passed, 6 skipped, 1 warning**. The six skips are one separately configured gateway-URL suite, one importer requiring explicit source/archive inputs, and four tests requiring the separately named M16 database. The five dedicated PostgreSQL grant tests passed, covering concurrent one-time consumption, lifetime budget, rollback/replay, and lock-wait expiry. Alembic head: `20261204_13`.
- Frontend typecheck and production build passed. Gateway Playwright checks: demo **3 passed / 4 mode-specific skips**; production-mock mode **4 passed / 3 mode-specific skips**; real local demo API/browser integration **1 passed**. The real browser integration used synthetic demo auth and SQLite, not hosted authentication.
- The saved public-synthetic Phase 04 artifact (`resolveai-merged-phase04.json`, created 2026-12-04) contains 38 cases (28 supported, 10 unsupported), frozen label digest `72a124e0d03faa5b7c3de8f5a4f79e1b3b61e8eb8436e6df47783265f0d837ce`, corpus digest `6e95de4e41cff1a41f6cd2c76bef06fcfe9f4e756a946e6c19272a796f9d6379`, and locally cached MiniLM with no hosted calls. Semantic raw Recall@3 **28/28 (1.000)**, MRR@3 **0.9583**, retrieval p50 **52.007 ms**, p95 **55.922 ms**. The actual deterministic answer contract was **20/28 (71.43%)**; citation/access contract validity **30/38 (78.95%)**; evidence access **38/38**; unsupported safe handoff **10/10**, false acceptance **0/10**, wrong-version exposure **0**.
- The eight supported misses are: six rank-1 cases (`estimate_promise`, `split_order`, `return_exceptions`, `refund_conditions`, `refund_verification`, `warranty_remedy`) below the unchanged `0.60` semantic gate (reported scores `0.50985–0.58355`); `return_preapproval`, whose expected policy ranks third and is safely handed off rather than answered from a higher-ranked unrelated refund policy; and `missing_scan`, where evidence is accepted but the answer/citation does not satisfy the expected section/condition contract. The saved report does not retain the exact returned answer for each case; that limitation remains explicit. No threshold was changed.
- Historical 15-case lexical baseline remains separate: Recall@3 **5/10**, MRR **0.45**, supported-answer **3/10**, unsupported safe **5/5**; BM25 Recall@3 **6/10**, MRR **0.50**. It is not directly comparable to the 38-case set.
- The independent read-only reviewer’s final Phase 04 review found no actionable finding after the evaluation-integrity and safety fixes. It did not independently run its own PostgreSQL suite. No protected holdout was accessed.

The historical integration and pre-integration notes below are preserved for traceability; older `NEEDS_REVIEW` and “visual inspection outstanding” statements are superseded by this checkpoint.

Date: 2026-12-04 (Asia/Dhaka)
Checkout: isolated `codex/phase-04-local`, based on `e415c5d529516bb2448de52b68b48e800bd366c4`.
Delivery boundary: local commits only; no push, merge, deploy, cloud mutation, protected holdout access, paid call, or live provider request.

## Outcome

Phase 04 is implemented and locally verified, but ResolveAI is not RAG-release-ready and no real model is qualified. The control-plane safety addition, gateway tests, PostgreSQL checks, benchmark integrity fixes, and browser checks passed. A final case-level trace found and fixed one wrong-policy answer by adding a narrow prerequisite-evidence check for high-impact actions. The semantic `0.60` threshold, retrieval ranking, and fallback behavior remain unchanged.

## Implemented

- Added PostgreSQL-backed, single-use synthetic-evaluation authorization. The returned capability is opaque; only its SHA-256 digest is stored. A grant is bound to one experiment, exact Groq/Gemini model allowlist, at most two models per provider, at most 48 requests, 50,000 tokens, 256 output tokens, and an expiry no longer than 24 hours. Consumption is row-locked and conditional, so concurrent replay cannot consume the same grant twice. The trusted provider factory now requires and consumes this authorization. There is no HTTP authorization endpoint.
- Added migration `20261204_13_evaluation_authorizations.py`; updated Alembic imports, code-supported head/readiness checks, and public head references. `20261204_13` was applied on the gateway, benchmark, and persistence test databases.
- Batched quota-window locks into one ordered query for reserve/complete/release operations. This reduced quota SQL statement count in the measured 12-request API scenario, while preserving the global transaction lock and stable row-lock order.
- Fixed FastAPI shutdown registration for the configured asynchronous response provider using the router lifecycle API supported by the installed FastAPI version.
- Added a frozen public synthetic development suite: 38 distinct cases (28 supported, 10 unsupported), including paraphrases, vocabulary mismatch, ambiguity, policy restrictions, old-version language, irrelevant requests, private-policy requests, prompt injection, order-specific facts, and unsupported actions. Labels and the 18-record synthetic policy corpus have canonical SHA-256 checks; benchmark execution refuses a corpus or labels that drift.
- Added a reproducible local comparison for lexical, BM25, PostgreSQL full-text, cached MiniLM/pgvector, and BM25+MiniLM reciprocal-rank fusion (RRF). The runner enforces loopback PostgreSQL and the dedicated database name `resolveai_phase04_benchmark`, sets Hugging Face offline mode, and makes no model-generation or hosted-service requests.
- Tightened condition-level evaluation: policy conditions can only be satisfied by the exact expected published document/version/section with audience-valid evidence. Condition completeness also requires that expected policy to have been retrieved. This corrects evaluation accounting; it does not change production answer acceptance.
- Added a fail-closed applicability guard for high-impact actions asked about before a prerequisite. The selected policy relation segment must contain the explicit `before` relation, the action (including normalized verb forms), and a prerequisite anchor; when the query names an object, that object must be adjacent to the action using a small explicit synonym set. Segments stop at sentence punctuation, semicolons, and line breaks. It blocks the traced wrong-policy return answer while preserving ordinary sequencing questions and the existing `0.60` score gate.

## Frozen evaluation and RAG results

The benchmark used the same local synthetic corpus and the same 38 frozen queries for every ranking method; Recall@3/MRR use the 28 supported cases. Retrieval latency is steady-state, after warm-up, 7 measurements per case. Raw ranking, actual answer contracts, evidence applicability, and unsupported safety are reported separately. The label digest is `72a124e0d03faa5b7c3de8f5a4f79e1b3b61e8eb8436e6df47783265f0d837ce`; the ordered 18-policy corpus digest is `6e95de4e41cff1a41f6cd2c76bef06fcfe9f4e756a946e6c19272a796f9d6379`.

| Method (raw ranking) | Recall@3 | MRR@3 | p50 retrieval | p95 retrieval | Raw citation/access validity | Wrong-version exposure |
|---|---:|---:|---:|---:|---:|---:|
| Lexical | 1.0000 | 0.9464 | 0.144 ms | 0.210 ms | 1.0000 | 0 |
| BM25 | 1.0000 | 0.9464 | 0.189 ms | 0.227 ms | 1.0000 | 0 |
| PostgreSQL full-text | 0.2857 | 0.2619 | 2.128 ms | 2.437 ms | 1.0000 | 0 |
| Cached MiniLM + pgvector | 1.0000 | 0.9583 | 52.012 ms | 55.835 ms | 1.0000 | 0 |
| BM25 + MiniLM RRF | 1.0000 | 0.9643 | 52.019 ms | 55.870 ms | 1.0000 | 0 |

These are ranking metrics, not answer accuracy. BM25 matched lexical ranking on this set. RRF increased MRR by about `0.006` over raw MiniLM, with no Recall@3 change, and did not establish a safe answer-acceptance contract. FTS performed materially worse and is not promoted to the customer path. No third production retriever was added.

| Actual supported-answer contract | Supported correct | Unsupported safe handoff | Unsupported false acceptance | Citation/access contract validity | Evidence access validity | Wrong-version exposure |
|---|---:|---:|---:|---:|---:|---:|
| Existing lexical path | 11/28 (39.29%) | 10/10 (100%) | 0/10 | 21/38 (55.26%) | 1.0000 | 0 |
| Existing semantic pgvector path with unchanged `0.60` gate | 20/28 (71.43%) | 10/10 (100%) | 0/10 | 30/38 (78.95%) | 1.0000 | 0 |

The final condition-level semantic evaluation measured expected-policy Recall@3 `21/28` (75.00%), evidence acceptance `22/28` (78.57%), condition completeness `21/28` (75.00%), supported-answer accuracy `21/28` (75.00%), citation-ID/access validity `31/38` (81.58%), evidence access `38/38`, unsupported safety `10/10`, unsupported false acceptance `0/10`, and wrong-version exposure `0`. The separate actual answer-contract run measured `20/28` supported answers (71.43%), citation/access contract validity `30/38` (78.95%), and the same unsupported and version-safety results. Citation syntax/access validity is not the same as proving that a citation is the expected policy; expected-policy correctness is included in supported-answer accuracy.

### Failure diagnosis and disposition

Seven supported condition cases still fail the answer contract. Six have the expected policy ranked first but scores below the unchanged `0.60` acceptance threshold: scores ranged from `0.50985` to `0.58355`. The remaining case, `return_preapproval`, has its expected returns policy at rank 3 with score `0.43211`; a different refund-eligibility policy ranks first at `0.64431`. Case-level tracing showed that the previous answer path returned a grounded-looking answer from that unrelated policy instead of handing off. The new guard rejects that evidence and now returns no answer/citation, triggering the normal human handoff. This changes one wrong-policy answer into a safe coverage miss; it does not increase the aggregate supported-answer score. The `delay_old_wait` and `damage_discard` cases remain correctly answerable. No unsupported false acceptance, unauthorized evidence, or wrong-version exposure was observed. Six low-score misses and the rank-three return miss remain; lowering `0.60` is not justified.

The semantic supported-answer result is below the documented later quality target of 90%. The private holdout was not accessed. The earlier 15-case and M13 metrics use different cases and are historical, not directly comparable to this new 38-case suite.

## Gateway and PostgreSQL evidence

All upstream calls in gateway verification used test-only HTTPX transports. One simulated provider 429 successfully failed over to Gemini (`1/1` successful failovers). In a 12-identical-request duplicate batch, 11 upstream requests were avoided; the combined cache-hit/shared-flight fraction for the full scenario was `12/28` (`42.86%`). Cache/model-version invalidation and concurrent API behavior were exercised. No hosted endpoint was contacted.

The real FastAPI customer API batch used 12 concurrent synthetic requests and a simulated upstream delay. The latest run recorded p50 `1,740.91 ms`, p95/p99 `2,300.37 ms`, throughput `5.21 requests/s`, and gateway-internal p95 `2,174.56 ms`. The 12-request duplicate batch recorded p50 `275.43 ms`, p95/p99 `289.06 ms`, throughput `41.15 requests/s`. In the SQLAlchemy engine instrumentation, the latest API run recorded application DB `240 statements / 699.61 ms`, registry DB `49 / 90.41 ms`, and quota DB `148 / 2,234.70 ms`.

One pre-batching 12-request run recorded `172` quota statements and quota SQL elapsed `2,225.71 ms`; the post-change runs recorded `148` statements (about 14% fewer), but quota SQL elapsed was `2,240.46 ms` and `2,234.70 ms`. API p95 varied from `2,278.42 ms` before batching to `2,280.36–2,300.37 ms` after. These small sequential runs show fewer statements, not a measured tail-latency improvement. Shared account quota-row serialization is intentionally retained to prevent concurrent budget oversubscription; CPU/RAM, long-duration capacity, and production-scale throughput were not measured.

The dedicated persistence container had only the phase-owned named volume `resolveai-phase04-pg-data`. After applying migration head `20261204_13`, a synthetic conversation and message were written through FastAPI. Only `resolveai-phase04-pg-persist` was restarted; a new FastAPI process subsequently retrieved the same conversation/message, and Alembic still reported `20261204_13 (head)`. The gateway, benchmark, and separate regression databases also reached head `20261204_13`. The benchmark and regression databases were created only inside the phase-owned local `resolveai-phase04-pg` container and remain there for reproducibility. No original database, Neon branch, CVAT container, or unrelated volume was touched.

## Browser and frontend

- `npm run typecheck`: passed.
- `npm run build`: passed (Vite production build; 40 modules transformed).
- In PowerShell, set `$env:RESOLVEAI_PYTHON='F:\ResolveAI\.venv\Scripts\python.exe'` and run `npm run test:e2e`: 36 passed, 4 skipped. The four skips are production-auth-mode browser tests because this run intentionally used the local synthetic demo configuration, not provisioned production authentication.
- Playwright exercised real rendered local pages and API-backed synthetic workflows for the widget, overview, conversations, orders, refunds, knowledge management, policy lifecycle, mobile layout, failures/retries, and role boundaries. The four genuine screenshots at `docs/uat/screenshots/` were visually inspected. This is local synthetic evidence, not hosted or owner acceptance. The existing screenshot test rewrote those four tracked binary files in this worktree; they remain unstaged and are excluded from product commits. The original separate owner worktree was not touched.

## Verification summary

- Full backend regression with real local PostgreSQL integrations enabled after the prerequisite fix: **559 passed, 6 skipped, 1 warning**. Skips: one gateway suite requires its dedicated `RESOLVEAI_PHASE04_GATEWAY_TEST_URL`; one M11A archive/source import requires source/target/archive inputs; four M16 structured PostgreSQL checks require the separate `resolveai_m16db` database. Warning: existing Alembic `path_separator` deprecation.
- Focused PostgreSQL/pgvector/managed-policy/quota/gateway suite: **42 passed**.
- Focused answer and semantic RAG regression tests after the prerequisite fix: **32 passed**.
- Repeated the full 38-case/28-supported/10-unsupported ranking comparison against the isolated local PostgreSQL/pgvector database with the real cached `sentence-transformers/all-MiniLM-L6-v2` model (`local_files_only`, 7 latency repeats). Raw metrics and answer-contract results are recorded above; no generation or hosted service was involved.
- `compileall backend`: passed.
- `pip check`: passed, no broken requirements.
- `git diff --check`: passed.
- PostgreSQL migrations: actual local upgrades and current checks reached `20261204_13 (head)` on gateway, benchmark, and persistence databases; business conversation/message survived actual PostgreSQL container restart.

## Independent review

The independent read-only reviewer initially found two evaluation-integrity issues; both were fixed by binding policy-condition evidence to the expected published version and restricting the benchmark to its dedicated loopback database. In the answer-acceptance review, the reviewer found three P2 edge cases across iterations: line-break clause joining, common action inflections, and action/object mismatch (including return-label compounds). Each now has a regression test and narrow fail-closed handling. The final read-only review reported no actionable findings and confirmed publication/audience/active-version safeguards remain unchanged. The reviewer environment lacks SQLAlchemy/Alembic/pgvector, so it could not collect tests; test counts above are from the lead’s configured local environment.

## Real-model qualification and remaining blockers

- No live model inference, model discovery, or credential read occurred. Mocked provider tests are contract tests only and do not qualify Groq, Gemini, OpenRouter, or any other real candidate.
- The one-time authorization and durable quota checks are now implemented, but the real model qualification tranche remains closed until its documented account entitlements, historical usage reconciliation, and owner-approved live evaluation conditions are independently satisfied. No protected holdout was used.
- M17/M18 release readiness remains blocked by `21/28` (75%) condition-level supported-answer accuracy and `20/28` (71.43%) actual answer-contract accuracy against the later 90% goal. Keep deterministic answers as default; next work should use an independently authored development/calibration protocol to address the six below-threshold cases and the rank-three return case, then freeze one candidate before any fresh final holdout.
- Browser production-auth tests are still mocked/skipped in the local demo-mode suite; hosted cookie/CSRF behavior, long-duration load, resource usage, and a fully qualified real model remain unverified.
- Three phase-owned local PostgreSQL containers remain running: `resolveai-phase04-pg`, `resolveai-phase04-gateway-pg`, and `resolveai-phase04-pg-persist`; the last uses `resolveai-phase04-pg-data`. They were left intact rather than deleting or pruning database resources. No unrelated container or volume was modified.

## Local commits

| Commit | Message |
|---|---|
| `0878cc6877efa3135f11bf2d2b1fc2d8971ba13b` | `feat(ai): require durable one-time evaluation grants` |
| `a0317a4be0eaba7f215ed19a6ab71383bc3153d6` | `fix(rag): bind condition metrics to expected policy evidence` |
| `6011dea91f7eea81e46b13b544ce57770b80332f` | `test(rag): freeze phase 04 retrieval comparison` |
| `fad3f414627936f393ec444ee54d0a5303ffdfdf` | `fix(api): register response provider shutdown handler` |
| `17f6a12e3107954b6e55f3ab14a5b431060f41bc` | `fix(rag): validate prerequisite action evidence` |

The documentation/results commit is intentionally not self-referenced. No remote push, merge, or deployment was performed.
