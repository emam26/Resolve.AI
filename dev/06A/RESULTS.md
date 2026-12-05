# Phase 06A — Internal operations integration regression

**Status:** Existing notes, knowledge-gap and activity-history implementations were regression-verified. This checkpoint makes no feature redesign. The new PostgreSQL check closes the missing persisted-activity/API authorization assertion.

## Verification

- Backend in-memory/API suite: `backend/tests/backend/test_phase03_internal_notes.py` and `backend/tests/backend/test_m28_activity_knowledge_gaps.py` — **14 passed**.
- Real PostgreSQL 16/pgvector persistence checks: **4 passed** across the conversation restart, staff-only note persistence, knowledge-gap pagination/restart/authorization, and new activity-history persistence/admin-only test cases. The test database was a fresh isolated container, loopback-only on port 55439, no mounted volume, migrated to Alembic `20261204_13`; Windows Python connected successfully and confirmed the `vector` extension.
- The new `test_postgres_activity_history_persists_and_is_admin_only` verifies handoff/claim activity survives creating a second service instance, customer and unauthenticated access are denied, and returned activity metadata contains no note/message content.
- Independent read-only re-review of the corrected PostgreSQL activity test found **no further findings**. The first review's requested support-agent denial and private-message sentinel assertions are both present.
- Combined focused run after the review: **20 passed**, covering the 14 operations API tests, the actual PostgreSQL activity test, and five deployment/migration checks; the PostgreSQL activity case ran against the isolated local PostgreSQL database.
- Mocked browser checks: support notes and paginated knowledge gaps, plus activity history, empty state and authorization error — **3 passed, 1 skipped**. The skipped case is the production-auth browser scenario because this run used the demo-mode mock configuration; it is not counted as a pass.
- Previous source history records 31 focused disposable-PostgreSQL integration tests after migration recovery. That historical count is not added to the four focused tests above.

## Scope and limits

- Internal notes remain staff-only and separate from customer transcripts/replies.
- Knowledge-gap pagination remains bounded and cursor-stable; stale expected-revision updates remain conflicts.
- The activity feed remains a metadata-only, bounded latest-100 view, not a complete audit export.
- No operational dataset, Neon connection, live provider, or production-auth credential was used. After verification, only the dedicated `resolveai-extended-verify-pg` container was removed. Docker had attached an anonymous data volume; that volume was intentionally left in place, and no other container or volume was touched.
- No new API shape or database migration was introduced by this checkpoint.
