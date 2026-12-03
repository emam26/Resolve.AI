# Phase 03 results — needs lead review

Starting revision `f148545` on `feature/terra-phase-02`; based on `origin/dev` at Phase 02 commit `4741d75`. The newer `origin/dev` was fetched and its Phase 03 handoff and patches inspected. It was not merged because the worktree retains pre-existing modified screenshots, which were preserved and excluded from commits. The original owner checkout was not changed.

## Implemented and committed

- `28677b5` — recovered the actual Alembic chain `20261124_10 -> 20261202_11_internal_notes -> 20261202_12_operational_activity_knowledge_gaps`, repository models, schema readiness, transactional activity hooks, and safe missing-note-sequence recovery.
- `4e07fb3` — managed-only PostgreSQL evidence eligibility before ranking and limit, production catalog isolation, exact template/evidence alignment, admin deterministic retrieval playground, and admin-only validated aggregate report plus UI. Local lexical retrieval remains available; no provider is activated.
- `1ecaf1b` — isolated browser servers, strict ports and Vite proxy; policy lifecycle test gets its own in-memory backend and real admission middleware. The production-auth mock assertion was updated to the existing policy navigation control.
- `8064929` — recovered authorized internal notes, activity feed, and knowledge-gap workflows. Gap capture uses the actual inserted message, excludes retrieval outages and uses UTC capture time. Added PostgreSQL note-persistence check.
- `601fcce` — production-preview provenance negative tests and desktop/mobile outage/ retry UI coverage. Production preview tests use mocked authentication/retrieval and SQLite; UI tests mock API responses.

## Verification

- Full backend, synthetic SQLite: `python -m pytest -q backend/tests` — **410 passed, 46 skipped**, one Alembic configuration deprecation warning. `compileall -q backend` and `pip check` passed.
- PostgreSQL 16 + pgvector, isolated loopback Docker container using tmpfs and no mounted Docker volumes: Alembic fresh upgrade to `20261202_12`, and `pytest -q backend/tests/rag/test_managed_policy.py backend/tests/rag/test_pgvector_integration.py backend/tests/backend/test_postgres_persistence.py` — **31 passed**. This includes managed ranking against legacy rows and internal-note persistence across application instances.
- A second isolated tmpfs PostgreSQL instance upgraded from `20261124_10` to `20261202_12`, restarted its PostgreSQL process, and still reported head `20261202_12`. Business-row persistence across that database process restart was not independently verified.
- Frontend typecheck and production build passed. Final full Playwright suite: **36 passed, 4 skipped**; the four production-mode tests passed separately using mocked auth endpoints. Three policy/evaluation UI tests use mocked API data. No owner visual acceptance or hosted browser verification is implied.
- Earlier first full browser run: **32 passed, 1 failed, 4 skipped**. Trace showed demo login HTTP 429 after earlier tests shared the admission window. Isolating the lifecycle backend preserved the real rate limit and yielded a passing subsequent full run. An intervening run failed because the backend worker was editing an import concurrently; final runs were performed after the worker completed.
- The first production-preview test run failed 10 cases because its global socket mock broke Windows asyncio. The fixture was corrected to mock admission/auth instead; 10 passed, independently confirmed.

## Benchmark

The same frozen public 15-case synthetic suite (10 supported, 5 unsupported) yielded lexical raw Recall@3 **0.50** (5/10), MRR **0.45** (4.5/10), supported answer-contract accuracy **0.30** (3/10), unsupported false acceptance **0/5**, citation/visibility **8/15**, and wrong-version exposure **0/9**. This matches the Phase 02 lexical baseline; no safety-preserving retrieval improvement was established or claimed. Measured 2026-12-03T10:35:36Z; source SHA-256 `14691704621ff649b96af3f2c9dbac0a3ad03cd9ee060ec4c66a0eddea1041ac`; corpus/labels SHA-256 `f49dc80d11b266863f81bfc30b65033f0c897a0f4c97c10a47ba582e6bdbe848`. The snapshot has no precise Git revision because it was measured on an uncommitted working tree; its source digest covers listed files only. No live models or protected holdouts were evaluated.

## Review and remaining gates

An independent read-only reviewer checked policy security, migration/repository code, report and UI, and service integration in bounded passes. Confirmed issues fixed: retrieved-text/template mismatch, audit actor propagation, missing note sequence after migration, misleading retrieval-outage UI, concurrent gap message linkage, outage-as-gap misclassification, and fixed gap timestamps. PostgreSQL gap interleaving, every managed-version negative case against PostgreSQL, business-row database-restart persistence, and hosted behavior remain unverified. A browser harness review noted it can inherit unlisted environment settings or a worktree `.env`; all reported runs explicitly sanitized the parent environment and this worktree had no copied private `.env`. Do not treat the harness as safe against arbitrary unsanitized environments.

The first Docker attempt was stopped because the image declared a volume; the worker removed its new container and reported a possible remaining unidentified anonymous volume, which was not deleted. Later verification used explicitly checked tmpfs storage. No unrelated containers or volumes were intentionally modified.

The four modified `docs/uat/screenshots/*.png` remain uncommitted and were not pushed. No secrets, datasets, private holdouts or screenshots were staged. No Neon, hosted model, deployment, or protected-branch action was performed. Owner-only later gates include rotating the exposed database password, confirming region and resources, approving cloud staging, and provisioning/verifying the managed policy index.

**Disposition: NEEDS_REVIEW.** Low RAG answer coverage remains, and the outstanding integration and hosted gates prevent a release-readiness claim. The remote lead should inspect these commits, reconcile Phase 03 documentation from `origin/dev`, and decide the next validation package.
