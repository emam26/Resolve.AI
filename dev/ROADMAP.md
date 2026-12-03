# Engineering roadmap — first lead checkpoint (2026-12-03)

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
| P0 — D01 (implementation in this change; verification pending) | Restore missing safe env example; align Render with required semantic retrieval; use verified cookie/bearer identity for malformed policy requests; correct obsolete fallback documentation. | Focused auth/security/policy tests; full regression; no live calls; review diff. |
| P0 — D02 (next after D01) | Current-revision local baseline on disposable PostgreSQL and existing browser suite; verify readiness, policy indexing, auth/CSRF, ownership, handoff and refund separation. | Evidence tied to exact commit; review skips and reproducible failures; owner visual UAT. |
| P1 — D03 | Harden release reproducibility: assess browser CI, embedding availability, current model/cache memory footprint and policy index health. | Offline smoke coverage and documented resource budget; no auto model downloads or deploy. |
| P1 — D04 | Evaluate hosted feasibility, especially managed semantic retrieval on the free target, hosted cross-origin cookies, TLS, backups, explicit migrations and readiness. | Owner-approved hosting plan; synthetic staging only; no public release until verified. |
| P2 — D05 | Improve RAG quality using new authorized development labels, compare lexical/semantic results offline. | Separate retrieval and grounded-answer metrics; no protected holdouts or hosted generation; preserve fail-closed behavior. |
| Deferred | Real provider evaluation, Shopify read-only integration, real data, multi-tenancy and billing. | Separate owner approval, privacy/quota evidence and scope decision. |

## Design constraints

Retain the navy/teal UI and current API contracts. Production must not expose bundled synthetic order/policy fallback. Customer order ownership and published active policy evidence are server-enforced. Human takeover blocks autonomous replies. Refund approvals never move funds. No need for microservices, new vector database, or unrelated abstractions.

## Findings, evidence and limits

1. render.yaml did not set RESOLVEAI_POLICY_RETRIEVAL=semantic, although create_app rejects production startup without managed PostgreSQL retrieval. This change sets the required mode, but a compatible runtime embedding cache and active index still need verification.
2. README and deployment guide referred to an absent .env.example; the local-only, zero-cost template is restored.
3. The policy request validation handler accepted any nonempty bearer syntax and rejected verified cookie-only sessions on malformed inputs. Reuse _actor_for_request instead of adding another authentication path; existing CSRF enforcement and normal route authorization remain unchanged.
4. README described a lexical fallback after semantic failure, contrary to the current fail-closed answer.py behavior. Correct the documentation; no lowering of the gate.
5. Full line-by-line audit and runtime verification are not complete. The remote lead enumerated the tree, read the product/workflow/readiness/config docs and inspected primary code paths and test inventory; the isolated execution environment could not resolve github.com for a clone. The local verification handoff exists to close that gap. No assertion of new test passes or deployment readiness.

No app architecture changes, migrations, provider activation, or external deployment are included in D01.
