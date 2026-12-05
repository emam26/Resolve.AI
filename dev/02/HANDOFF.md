# Phase 02 — autonomous local implementation run

**Status:** active assignment, authorized local implementation while owner is away. **Remote lead:** GPT-6.2. **Local implementation lead:** Codex Terra. Deployment of frontend and backend is explicitly deferred. Phase 01 remains archived; this phase includes D01B, D02, D03, D05, D06 and D07. D04 (hosting) is not authorized.

## 0. Operating agreement

Read root AGENTS.md, dev/README.md, dev/ROADMAP.md, and only relevant sections of docs/PROJECT_STATE.md, docs/CONTRACTS.md and docs/TEAM_WORKFLOW.md. Use repo reuse-first, review-change and policy-rag-check guidance when applicable. Source/tests take precedence over stale documentation. Keep the existing modular monolith, API contracts, roles, owner-approved Slate & Indigo design (see docs/design/brand-guidelines.md) and synthetic V1 scope.

Implement, test, review, correct, locally commit, and proceed automatically through the milestones. Do not stop after planning or after the first completed milestone. Do not ask routine approval questions. Continue safe independent work if an earlier task is blocked. Maximum two failed attempts on the same cause, then change approach or record a blocker and move on. Finish after the defined queue, or checkpoint if tool/usage limits or an unsafe condition prevent further progress. Do not run indefinitely, create filler tasks, or promise an unattended background process.

**Boundaries:**
- Inspect the existing owner checkout BEFORE any switch. Preserve all local/dirty/untracked work. No reset, clean, auto-stash, overwrite, destructive commands, force push or main/dev merge. Use a separate local feature/terra-phase-02 worktree from origin/dev (unique suffix if needed). If existing local changes are required, inspect and copy only relevant source into that worktree.
- All runtime work must use explicit isolated SQLite memory or a verified disposable loopback PostgreSQL database. Do not copy the owner's .env or datasets. Before Python imports/tests/server launch, clear or override conflicting inherited database URLs, environment/auth/model settings, opt-in test URLs and provider flags without printing secret values. Use zero-cost mode, external inference/discovery/evaluation disabled, zero quotas. Prove target safety; skip tests if uncertain. No cloud DB connection, migration, restore, import, resource operation, credential rotation, paid/free hosted model calls, external commerce requests, payment execution, protected holdouts, or model downloads. No live data. Existing declared local packages may be installed where permitted; no major new dependency or architecture.
- Local edits, synthetic local tests and local commits are authorized. Remote pushes and PRs require explicit owner instruction in the Codex launch message; if granted, push only the reviewed public-safe feature branch, never dev/main, and do not merge. Otherwise leave local commits and report branch/SHA. Stage exact reviewed paths, never indiscriminately git add -A. No secrets, account identifiers, data dumps, raw rows, private logs or holdout files in Git. Never circumvent approvals or sandbox restrictions.
- Use targeted commands and compact output. Only delegate independent file sets if helpful, with a single read-only reviewer at a coherent checkpoint. Shared API/contract/migration changes must be serialized. Record actual evidence, not invented test results. Stop unresolved unsafe work; continue unrelated safe work.

## 1. D01B — reconcile local migration/source history (P0)

Inspect the owner's existing repository and preserve it:

```powershell
git status --short
git branch --show-current
git rev-parse HEAD
git log --all --oneline -n 20
git log --all --oneline -- backend/migrations/versions
git diff --name-status
git diff --cached --name-status
Get-ChildItem backend/migrations/versions -File | Select-Object -ExpandProperty Name
git fetch origin
git branch -avv
```

The owner reports cloud revision 20261202_12, while GitHub source currently supports 20261124_10. Locate the real intervening migration files, revision/down_revision chain, dependent models, repositories, settings, tests and readiness changes, including untracked/local-only work. Examine Alembic heads/history only through the normal non-connecting path. Compare to origin/dev. Integrate exact coherent changes into the isolated feature worktree, retaining D01's auth validation, safe env example and Render semantic setting. No fabricated migration, blind revision bump, stamp or downgrade. Do not connect to the cloud. If the migration files cannot be recovered or integration is unsafe, record the blocker and continue other independent local improvements against the existing Git baseline without claiming schema compatibility. If a disposable local PG instance is already available and positively identified, verify migrations there. No new hosted resources.

**Deliver:** source/revision inventory, reviewed local integration diff/commit, explicit schema status.

## 2. D02 — backend safety and local baseline (P0)

Start by inspecting recovered code and reusing existing tests. Read implementations/README.md. The lead-authored patch `implementations/01-demo-fixture-boundary.patch` addresses the unconditional conv_foreign_001 insertion despite allow_demo_fixtures=False. Apply only if still needed: git apply --check, then git apply from the isolated worktree root, or integrate the minimal change manually if recovered code differs. Run the new regression. Inspect sequence initialization, policy index recovery and auth/admission writes; retain legitimate idempotent initialization. Never start the app against the cloud branch.

Inspect production policy catalog list/detail and managed retrieval for bundled-corpus or legacy-embedding leakage; the Git baseline combines bundled/managed catalog and admits legacy version_id=NULL embeddings in pgvector queries. Review against recovered schema and seed workflow. Fix reproduced catalog exposure without weakening staff authorization. For production retrieval, ensure active managed policy provenance and fail-closed behavior; do not silently discard or convert existing imported embeddings, pretend legacy rows are managed, or modify the cloud. If source compatibility is unclear, document and gate release rather than inventing migration/data conversion. Validate exact readiness, auth/CSRF, owned/foreign orders, human takeover blocking AI, refund approval separation/idempotency, publication/version visibility. Add focused regression tests for defects. Run existing opt-in PG integration only on a confirmed disposable local database; no repeated ecommerce import.

**Deliver:** code fixes, focused tests, full backend test run, PG result or blocker, local commit.

## 3. D03 — end-to-end UI implementation and browser QA (P1)

Use frontend/src/App.tsx, api.ts, WorkspaceSurface.tsx, ExtraSurface.tsx, DesignShell.tsx and existing CSS. Inspect real desktop and mobile renders using existing local browser/Playwright. Use isolated free ports and explicit RESOLVEAI_PYTHON, RESOLVEAI_PLAYWRIGHT_API_PORT, RESOLVEAI_PLAYWRIGHT_FRONTEND_PORT, VITE_API_BASE_URL as necessary. Do not reuse uncertain existing servers; launch only known synthetic local targets. Keep existing layout and design, fix real functionality rather than redesigning everything.

Prioritize customer order lookup and conversation/handoff -> staff claim/reply -> refund review/approver decision -> resolution; then knowledge lifecycle/catalog and scoped order evidence. Fix reproducible loading/empty/error/retry issues, stale responses across roles/sessions, focus/keyboard/mobile overflow and accessibility defects. Preserve server authorization and honest demo labels; do not invent analytics or real payment/store capabilities. Test actual browser journeys and add targeted coverage for fixes. Clearly distinguish route mocks from real backend integration. Owner visual acceptance remains pending; keep synthetic screenshots/traces local.

**Deliver:** functional fixes, desktop/mobile inspection, typecheck/build, relevant real-server/mocked Playwright outcomes, local commit.

## 4. D05 — implement the real retrieval playground (P1)

Lead implementation is in `implementations/02-policy-preview.patch`: actual source diff for FastAPI endpoint, typed request/response, deterministic RAG preview, React component/client and regression tests. Read and adapt it to the actual post-D02 source. Do not duplicate an equivalent newer implementation. Apply via git apply --check / git apply only if clean; otherwise manually integrate the intended changes. Existing catalog inspection remains separate from actual retrieval.

Contract: POST /api/v1/knowledge/playground, merchant_admin only, trimmed nonblank max-500-character query, fixed customer audience, standard cookie CSRF/admission and bearer identity. Reuse answer_from_published_policy and the configured retriever; never call response providers, create conversations, mutate customer memory or accept arbitrary customer/order/audience IDs. Return nullable answer, existing evidence shape, grounded, needs_handoff, retrieval_mode, deterministic generation_mode, citation_ids. No raw query persistence. Fail closed on retrieval outage, internal/unpublished/inactive/stale/legacy-only production evidence; preserve local lexical baseline. Managed preview checks current active published READY version, release and section text. Align with recovered production retrieval contract before acceptance; do not relax safety for recall.

UI must show question input, loading/error/retry, grounded answer or handoff, retrieval/generation mode, evidence version/section/release, score labeled retrieval score (not probability), and cited evidence. Retain catalog search. Prevent stale responses on sign-out/session change. Add or complete tests for valid admin, 401/403 including malformed inputs, cookie CSRF, blank/oversized input, public/unsupported/internal/stale results, semantic failure, no external calls or conversation mutation, and actual browser preview success/handoff/retry. If real semantic runtime is unavailable, use existing fake embeddings and label live semantic verification pending.

**Deliver:** working implemented preview, focused backend + browser tests, local commit.

## 5. D06 — actual offline evaluation results and RAG improvement (P1)

Inspect existing backend/app/rag/evaluation.py, rag/benchmark.py, scripts, docs/BENCHMARKS.md and any recovered evaluation implementation. Reuse the existing public synthetic cases and metrics. Run deterministic offline evaluation. Semantic only if the compatible embedding model is already cached and local resources are safe. Do not access private/protected holdouts or call any model provider. Record the tested code revision, case count, suite/corpus identity, retrieval/generation mode and measured results; distinguish raw ranking recall/MRR, grounded-answer accuracy, unsupported false acceptance, citation/visibility and wrong-version exposure. Never invent numbers, expose answer keys, or alter frozen labels after observing results.

Implement a minimal reproducible aggregate report exporter using existing evaluators (reuse existing script if present). Connect actual reviewed aggregate evidence to the existing admin AI evaluations surface. Prefer a validated static aggregate report/API without new storage or migrations; read-only admin access, no arbitrary file paths or evaluation-on-request, no raw case text. Show report revision, suite, mode, measurement time and actual metrics; label historical/unmeasured results accurately; missing evidence stays unavailable. Do not qualify or activate hosted generation. If a measured development failure justifies a small RAG improvement, freeze new independent synthetic regression cases first and compare baseline/candidate against identical cases; reject safety regressions. No speculative threshold changes or forced improvement. If no justified change, keep baseline and report.

**Deliver:** actual offline report/export + functional evaluations display or explicit blocker, tests, measured comparison where justified, local commit.

## 6. D07 — final integration and checkpoint (P0)

Run in isolated verified local environment; use actual approved Python executable:
```powershell
python -m pytest -q backend/tests/backend/test_m21_auth_boundary.py backend/tests/backend/test_m14_policy_management.py backend/tests/backend/test_security_reliability.py backend/tests/backend/test_settings.py
python -m pytest -q backend/tests
python -m compileall -q backend
python -m pip check
git diff --check
Push-Location frontend
npm.cmd run typecheck
npm.cmd run build
npm.cmd run test:e2e
Pop-Location
```

Use existing production-auth focused Playwright fixtures separately with safe local configuration; do not infer hosted behavior. Run narrow new tests first and final full suite once on final integrated code; record exits/pass/fail/skip. PG tests only on verified disposable local target. Read-only independent review of coherent diff if available, else clearly labeled self-review; address verified findings within scope. Review auth/ownership, startup fixture boundary, managed policy visibility/versioning, fail-closed RAG, provider/quota gates, takeover/refund state and UI contract. No blanket security bypass. Update relevant docs/CONTRACTS.md and docs/PROJECT_STATE.md with actual implemented/verified status and test evidence, avoiding duplicated history. Preserve earlier records.

Write `dev/02/RESULTS.md` in the feature worktree: starting/ending SHA, branch, milestone status (implemented+verified / implemented+unverified / blocked / skipped), changed files and commits, commands + exact pass/fail/skip, real versus mocked browser/PG evidence, actual benchmark metrics and limitations, unresolved findings, recommended next action. Redact private data; no raw logs. If authorized in launch prompt, push only the reviewed feature branch and give its URL/SHA; otherwise report local commit and sanitized diff. Do not merge or deploy. Do not create phase 03; the remote lead will review phase 02 evidence and author the next numbered package.

**Owner-only gates for later deployment:** credential rotation, cloud region and resource confirmation, isolated staging authorization, actual schema/readiness/order/policy and hosted-browser verification. The earlier Neon import is not repeated. No hosted action is part of phase 02.
