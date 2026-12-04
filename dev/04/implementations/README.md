# Phase 04 lead implementation candidates

Base implementation: feature/terra-phase-02 at 1afc8d31ac73c8621fd6299dbbcd4c41f16967af. This time the remote lead inspected actual committed Phase 03 source, not just the checkpoint summary. The diffs are not applied or tested locally. Apply in a verified feature worktree only after reviewing differences and preserving unrelated screenshot modifications.

- 01-exact-message-identity.patch: fixes a real source-level race identified in ConversationRepository.append_message_if_state and service assistant/staff responses. The refreshed transcript may include another request's message after commit. Reuse the existing appended_message field, return the actual inserted message, avoid citation IDs when assistant insertion was rejected, and add deterministic regression tests. Extend with real PostgreSQL interleavings and audit checks.
- 02-offline-ranking-experiments.patch: adds local-only BM25 Okapi and reciprocal rank fusion, a reproducible aggregate ranking/actual-answer comparison runner, focused tests, and filters inactive published records before lexical and in-memory semantic ranking. Preserves existing lexical scoring and semantic gate. BM25/RRF are ranking candidates, NOT deployed retrievers or answer providers. Do not feed their scores into the cosine gate. Run existing regression tests and keep Phase 03 snapshot historical until a new validated measurement exists.
- VALIDATION_AND_EXPERIMENTS.md: additional actual PostgreSQL, safe test-environment and evaluation requirements. Reuse existing benchmark, condition-level evaluator and report/UI rather than rebuild them.

Retrieve patch content from origin/dev via git show or read from merged docs if safe. Use git apply --check first; manually reconcile overlapping changes rather than force. Keep app source in existing backend/frontend paths. Tests and measurements are acceptance requirements, not claimed results.

## Sequential gateway releases

- 01-exact-message-identity.patch: the source changes and deterministic interleaving tests have now been integrated into dev as part of the backend gateway upgrade. Do not reapply it.
- The admin gateway dashboard was integrated into the runtime frontend after owner merge of PR #8 (`29b6606`). The staged patch has been retired; its original source remains in Git history. Verify `frontend/src/AiGatewayMonitor.tsx`, the direct mock browser tests and real isolated browser integration test. Authorization failures clear previously rendered metrics. Do not reapply the patch.

- 02-offline-ranking-experiments.patch: integrated into runtime-independent experiment modules, with the eligibility-before-ranking correction applied to lexical and in-memory semantic retrieval. Do not reapply. CI runs the frozen public lexical/BM25 comparison, saves a versioned aggregate artifact, and keeps BM25/RRF out of the customer answer path. Cached MiniLM and real PostgreSQL comparisons remain separate evidence gates.
