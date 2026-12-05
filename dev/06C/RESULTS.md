# Phase 06C — Security and end-to-end hardening

**Status:** Local authentication-boundary and production-mode UI mock checks completed. This checkpoint does not verify hosted identity, cookies across origins, or deployment security.

## Implemented and verified

- Unknown usernames now incur the same password-verification operation as known usernames by using a process-local dummy scrypt hash, then are still rejected. This reduces a straightforward username-existence timing signal; it is not a claim of mathematically constant-time behavior.
- Regression test confirms password verification is attempted for an unknown user and that a positive verifier result cannot authenticate an absent account.
- Authentication boundary suite: **22 passed**.
- Production-mode mocked browser checks across provisioned-login UI, session expiry/CSRF loss, activity-history authorization and AI Gateway role navigation: **9 passed, 4 skipped**. The four skips are demo-only browser scenarios (three AI Gateway demo checks and one demo activity-history session check). Public policy reads are stubbed with a synthetic empty catalog so Vite does not proxy to an absent API process.
- Full demo-mode browser regression: **44 passed, 9 skipped** across 53 tests. All skips are production-auth/production-role scenarios intentionally selected out by demo mode. The first run exposed four test-harness failures: missing synthetic internal-note/knowledge-gap responses, unscoped alert assertions, and a shared demo-login limiter exhausted by one long suite. The fixtures now provide empty synthetic routes and scoped alerts; the Playwright-only API runner can use an explicit limit of 100 while its default factory remains 10. Rerun passed; production configuration and application limits are unchanged.
- Full backend/PostgreSQL regression after the above harness changes: **617 passed, 5 skipped, 3 warnings**. Skips are one M11A importer integration requiring explicit source/target/archive inputs and four structured PostgreSQL checks requiring the separately named `resolveai_m16db`; warnings are Alembic's existing missing `path_separator` deprecation. `compileall backend`, `pip check`, frontend typecheck/build, and `git diff --check` passed.
- Independent reviewer confirmed the dummy-scrypt path preserves absent-user rejection and does not alter production configuration. Initial findings on fail-fast migration instructions, mock role checks, and offline test scope were all fixed and re-reviewed with no remaining actionable findings.
- No credentials or actual provisioned account were used; browser routes use test fixtures. The production-mode browser check validates UI behavior only, not backend cookie or CSRF integration.

## Remaining limits

- Hosted cross-origin cookie/CSRF behavior and production-auth browser-to-PostgreSQL integration remain unverified.
- The broader end-to-end and security suites are included in the final integrated run; see the final project-state checkpoint for exact counts.
- No live provider, payment action, customer data, cloud resource, or external endpoint was used.
