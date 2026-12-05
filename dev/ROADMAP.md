# Engineering roadmap — schema reconciliation checkpoint (2026-12-03)

Baseline: main at cfe0e51a6c25854ab8079985f2b1bf6bedda0189 (fix(integrations): clarify unavailable Shopify access). The latest push CI was reported successful; this is not fresh local test execution. The older test branch was seven commits behind main with no unique commits. No existing product feature should be rebuilt merely because it appears in an older plan.

## Current system map

| Layer | Existing source / contracts |
|---|---|
| FastAPI API, validation, auth and policy routes | backend/app/api/app.py, backend/app/api/staff_models.py, backend/app/contracts.py |
| Customer/support/refund lifecycle | backend/app/services/in_memory.py; backend/app/db/conversations.py and refunds.py |
| Session/auth and admission | backend/app/services/auth.py; backend/app/db/auth.py; migration 20261124_10 |
| Policy management and customer memory | backend/app/db/policies.py, memory.py; backend/app/services/policy_management.py |
| Structured commerce facts | backend/app/commerce/repository.py, importer.py and typed facts boundary |
| AI/RAG | backend/app/ai/investigation.py, answer.py, generation.py, model_control.py, provider_adapters.py; backend/app/rag/ |
| Frontend | frontend/src/App.tsx, api.ts, WorkspaceSurface.tsx, ExtraSurface.tsx, DesignShell.tsx and existing CSS |
| Verification | backend/tests/, frontend/tests/e2e/, .github/workflows/ci.yml; scripts/start-local.ps1 and status-local.ps1 |

Existing docs report M23 local evidence (344 passed / 42 skipped, 108 opt-in PG checks, browser checks); main includes later M24/workspace and production hardening changes. Treat historical counts as evidence for their own revision, not current live verification. The existing CI runs offline backend tests, compileall, frontend typecheck/build; hosted behavior and local browser/PG results are separate.

## Priority queue

| Priority | Scope | Exit gate |
|---|---|---|
| P0 — D01 (GitHub CI passed; local verification pending) | Restore missing safe env example; align Render with required semantic retrieval; use verified cookie/bearer identity for malformed policy requests; correct obsolete fallback documentation. | Focused auth/security/policy tests; full regression; no live calls; review diff. |
| P0 — D01B (current task) | Recover the locally applied migration chain and dependent source changes; reconcile with dev before any hosted API startup. | Exact migration files/parents, schema contract, reviewed code diff, local Alembic head and isolated PostgreSQL checks; no stamping or downgrade. |
| P0 — D02 (after D01B) | Current-revision local baseline on disposable PostgreSQL and existing browser suite; verify readiness, policy indexing, auth/CSRF, ownership, handoff and refund separation. | Evidence tied to exact commit; review skips and reproducible failures; owner visual UAT. |
| P1 — D03 | Harden release reproducibility: assess browser CI, embedding availability, current model/cache memory footprint and policy index health. | Offline smoke coverage and documented resource budget; no auto model downloads or deploy. |
| P1 — D04 | Evaluate hosted feasibility, especially managed semantic retrieval on the free target, hosted cross-origin cookies, TLS, backups, explicit migrations and readiness. | Owner confirms region and resource limits, rotates compromised/previously exposed credentials, approves staging and verifies readiness; no public release until verified. |
| P2 — D05 | Improve RAG quality using new authorized development labels, compare lexical/semantic results offline. | Separate retrieval and grounded-answer metrics; no protected holdouts or hosted generation; preserve fail-closed behavior. |
| Deferred | Real provider evaluation, Shopify read-only integration, real data, multi-tenancy and billing. | Separate owner approval, privacy/quota evidence and scope decision. |

## Design constraints

Use the owner-approved Slate & Indigo UI and selected ResolveAI brand mark described in docs/design/brand-guidelines.md; older navy/teal references are historical and are not a direction to restore that palette. Preserve current API contracts. Production must not expose bundled synthetic order/policy fallback. Customer order ownership and published active policy evidence are server-enforced. Human takeover blocks autonomous replies. Refund approvals never move funds. No need for microservices, new vector database, or unrelated abstractions.

## Findings, evidence and limits

1. render.yaml did not set RESOLVEAI_POLICY_RETRIEVAL=semantic, although create_app rejects production startup without managed PostgreSQL retrieval. This change sets the required mode, but a compatible runtime embedding cache and active index still need verification.
2. README and deployment guide referred to an absent .env.example; the local-only, zero-cost template is restored.
3. The policy request validation handler accepted any nonempty bearer syntax and rejected verified cookie-only sessions on malformed inputs. Reuse _actor_for_request instead of adding another authentication path; existing CSRF enforcement and normal route authorization remain unchanged.
4. README described a lexical fallback after semantic failure, contrary to the current fail-closed answer.py behavior. Correct the documentation; no lowering of the gate.
5. Full line-by-line audit and runtime verification are not complete. The remote lead enumerated the tree, read the product/workflow/readiness/config docs and inspected primary code paths and test inventory; the isolated execution environment could not resolve github.com for a clone. The local verification handoff exists to close that gap. No assertion of new test passes or deployment readiness.

No app architecture changes, migrations, provider activation, or external deployment are included in D01.

## Cloud database handoff — owner-reported, not independently verified

The owner reports a provisioned Neon application database, pgvector installed, 18 policy embedding rows, a separate restored raw synthetic ecommerce source, a completed M11A import (14 table counts checked), and a successful pooled connection. The earlier 34 PostgreSQL/RAG integration tests were against a test database and do not establish production API readiness. No import needs repeating merely to establish a fresh baseline.

GitHub main, dev and test all contain migrations only through 20261124_10. The owner reports Alembic 20261202_12 on the cloud database. The code constant SUPPORTED_ALEMBIC_HEAD, exact readiness check and Render template still target 20261124_10. The actual intervening migration chain and accompanying code must be recovered from the local checkout before release. Do not fabricate migrations or edit only the expected head, stamp a revision, downgrade the database, or re-run imports to hide the mismatch.

D01 CI for commit 1315ee574af3e495d581d0e9542134dd822227a1 completed successfully (GitHub Actions run 47045526751). This does not verify the newer schema. The next handoff is D01B, then D02 on an isolated disposable test database/branch. The existing backend startup path can initialize sequence rows, ensure a synthetic conversation, and recover interrupted policy indexing; provisioned login/admission also writes state. Do not treat launching the API or logging in as a read-only probe of the cloud production branch. Review those paths against the recovered source before connecting.

Hosted release gates: verify code/schema compatibility; owner rotates any exposed database credentials and updates private saved connections; confirm intended region and available resources; explicitly authorize isolated cloud tests; verify readiness, owned/foreign order lookup and managed published policy retrieval; inspect browser auth/CSRF on actual hosted origins. Runtime model cache and active managed index require separate evidence. Keep external inference disabled and deployment off.

Actual account/project identifiers, database names, connection strings, credentials, and detailed incident records are intentionally excluded from this public repository. The owner retains those privately.

## Phase 02 — approved local implementation run (hosting deferred)

Active phase: [02/HANDOFF.md](02/HANDOFF.md). The previous handoff is archived in [01/HANDOFF.md](01/HANDOFF.md). D01 CI previously passed, but the new patches are not executed or accepted yet.

| Milestone | Scope | Gate |
|---|---|---|
| D01B | Recover and reconcile actual local migrations and source | Exact coherent source chain, no cloud access |
| D02 | Backend startup/authorization/policy safety and regression | Focused and full local tests |
| D03 | Real customer-to-resolution frontend functionality, mobile and browser QA | Actual browser evidence, static checks |
| D05 | Real deterministic retrieval playground | Lead patch, role/CSRF/evidence tests, working UI |
| D06 | Reproducible offline evaluation report and UI; justified RAG improvement | Measured public synthetic cases, no provider calls |
| D07 | Final integration/review/commits and phase results | Exact verification and blockers |
| D04 | Hosting topology, backend/frontend deployment | Deferred by owner |

The lead's implementation candidates are in [02/implementations/](02/implementations/). They are not applied to runtime source by this documentation commit. Terra may implement all authorized local milestones without per-task approval; if D01B is blocked, continue independent local work against the existing schema and clearly record the limitation. Remote publishing and production operations remain gated. Number future packages 03, 04, etc. only after phase 02 review.


## Phase 03 — stabilization and completion (active)

Phase 02 checkpoint: feature/terra-phase-02 at f148545; reviewed 1b8925e synthetic-conversation guard and report. GitHub push CI passed. Local report: 367 backend passed / 44 skipped (SQLite); browser 4/4 journey and full suite 32 passed / 1 failed / 4 skipped. Migration 11/12, service integration, preview, exporter, proxy changes remained uncommitted; remote lead cannot review their actual source yet. No PG/cloud verification. Public lexical benchmark: Recall@3 0.50, MRR 0.45, supported answer-contract accuracy 0.30, unsupported false acceptance 0 (checkpoint data, not qualified performance).

- P0: preserve dirty feature worktree, checkpoint actual recovered source, finish migration/service consistency and disposable PG verification.
- P0: managed evidence eligibility before ranking for regular/raw retrieval, exact text provenance, production managed-only catalog, preview security/functional tests.
- P1: finish existing aggregate exporter and admin evaluation UI, honest measured RAG analysis; do not tune on protected labels or compromise safety.
- P0: root-cause browser suite failure, final tests and complete integrated diff review; deliver phase 03 feature commits and results.

Read [03/HANDOFF.md](03/HANDOFF.md). Lead patches are in [03/implementations/](03/implementations/) and are not applied/tested against the local unfinished tree. Hosting remains deferred. Do not create a replacement worktree or discard Phase 02 work. Main and release state remain unchanged.


## Phase 04 — evidence-driven quality and reliability (active)

Phase 03 committed feature checkpoint 1afc8d3; GitHub push CI success (47091311662). Actual migration chain 20261124_10 -> 20261202_11 -> 20261202_12 and internal notes, operational activity, knowledge gaps, production managed-only retrieval, admin preview and validated synthetic evaluation report are now in the feature source. Terra reported 410 backend passed / 46 skipped, 31 local PG passed, 36 browser passed / 4 skipped, plus four mocked production-auth UI tests. Phase 03 report is now integrated in main and dev. Low lexical baseline unchanged; no release qualification.

- P0: exact staff/assistant message identity after concurrent commits; real PG gap/revision/note/refund/handoff races and business-row restart, migrated data persistence; managed-version negative checks.
- P1: reproducible lexical/BM25/FTS/cached MiniLM/pgvector/RRF comparison; raw ranking vs actual answer gate and condition-level evaluation; independent public development cases; only measured safe improvements.
- P0: test harness inherited configuration safety, final regression and review. Unknown Docker volume untouched; local screenshots preserved.
- Deferred: frontend/backend hosting, cloud managed-index verification, real external model qualification, full UI wiring for recovered operations APIs.

See [04/HANDOFF.md](04/HANDOFF.md) and [04/implementations/](04/implementations/). The two original Phase 04 patches are still implementation candidates. The provider settings fix at c7928f5 passed GitHub push and PR CI and is integrated into dev; broader local verification remains pending. Owner decision: direct development commits to dev, one dev-to-main milestone PR, owner-only release merge. No remote feature branches for routine work. No production deployment approved.
