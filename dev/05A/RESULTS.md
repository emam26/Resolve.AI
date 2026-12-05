# Phase 05A — RAG answer-quality checkpoint

**Status:** Candidate implemented and independently reviewed; the retrieval quality gate remains **not met**. This is public synthetic development evidence only. No private holdout was accessed, no hosted model was called, and no threshold was lowered.

## Inputs and reproducibility

- Existing public Phase 04 benchmark: 38 frozen cases (28 supported, 10 unsupported), label SHA-256 `72a124e0d03faa5b7c3de8f5a4f79e1b3b61e8eb8436e6df47783265f0d837ce`.
- Fresh Phase 05A development set: 20 independently authored cases (12 supported, 8 unsupported), label SHA-256 `da1e377febe879fa258196e77ccb539dabf5bb9edfea859784dc21dcd58e8432`.
- Frozen public policy corpus SHA-256: `6e95de4e41cff1a41f6cd2c76bef06fcfe9f4e756a946e6c19272a796f9d6379`.
- Retrieval evaluation ran through real PostgreSQL/pgvector in the existing disposable local Phase 04 container, database `resolveai_phase04_benchmark`, with cached `sentence-transformers/all-MiniLM-L6-v2` loaded locally (`local_files_only`). No generation provider was used.
- Full regression ran against the separate local `resolveai_test` database at Alembic head `20261204_13`; no Neon or remote database was used.

## Diagnosis and candidate

The eight Phase 04 supported-answer misses were not all retrieval misses. Six expected sections ranked first but remained below the unchanged semantic acceptance threshold. `return_preapproval` had the wrong policy first and correctly hands off under the prerequisite guard. `missing_scan` was the actionable selection defect: the correct “Missing packages” section was already above threshold in the same active document/version/release, but the answer path always used the higher-scoring “Delivered but not received” section.

The candidate extends the existing answer path only:

- For explicitly multi-part questions, it can prefer a passage with greater lexical coverage of the requested focus, but only among already retrieved, published, active, visibility-matched passages from the exact same document, version, release and audience. Ties preserve semantic rank.
- A check-and-report question must have all focus terms supported by its selected passage. If not, it hands off. This specific path also refuses the existing applicability override below `0.60`; other query types keep their prior behavior.
- When selection changes, only that selected passage is given to the optional generator and the citation is remapped as `evidence-1`. The already-first focused passage is likewise isolated for check-and-report questions.
- Deterministic answer text now preserves a source sentence when a canned template omitted a material calendar/business-day qualifier. It does not invent or rename the source relation.
- Provider prompt budgeting redistributes unused passage space to the supplied answer text; total context remains within the existing budget.

An initially broader literal facet-completeness rule caused unnecessary handoffs on unrelated supported questions and was rejected. The final rule is limited to the diagnosed check-and-report case. The `0.60` default is unchanged, and no semantic-to-lexical fallback was added.

## Measured results

| Evaluation | Baseline | Candidate | Safety / citations |
|---|---:|---:|---|
| Phase 04 supported answer contract | 20/28 (71.43%) | 21/28 (75.00%) | Citation/access 30/38 → 31/38; evidence access 38/38; unsupported safety 10/10; false acceptance 0/10; wrong-version exposure 0 |
| Phase 05A fresh supported answer contract | 7/12 (58.33%) | 7/12 (58.33%) | Citation/access 15/20 (75.00%); evidence access 20/20; unsupported safety 8/8; false acceptance 0/8; wrong-version exposure 0 |
| Phase 04 condition contract | 21/28 (75.00%) | 21/28 (75.00%) | Condition completeness 75.00%; evidence acceptance 75.00%; citation validity 31/38; unsupported safety 10/10; wrong-version exposure 0 |

Raw semantic ranking was unchanged by the answer-layer candidate: Phase 04 Recall@3/MRR `1.0000/0.9583`; fresh Phase 05A Recall@3/MRR `1.0000/0.9583`. The measured warm raw retrieval latency for Phase 04 was p50 `51.98 ms`, p95 `53.72 ms` (three repeats per case). Warm end-to-end deterministic answer-path latency was measured separately: Phase 04 p50/p95 `52.35/104.24 ms` (76 samples); Phase 05A `102.13/108.08 ms` (40 samples). These short local runs are noisy, include local embedding and database work, and do not establish a general performance regression or capacity claim.

### Remaining development failures

- Phase 04: `estimate_promise`, `split_order`, `return_exceptions`, `refund_conditions`, `refund_verification`, and `warranty_remedy` still hand off below `0.60`; `return_preapproval` safely hands off because the expected policy ranks third and a different policy ranks first.
- Phase 05A: `stalled_shipment_review_conditions` (expected score `0.55893`), `custom_or_used_return_exceptions` (`0.41587`), `refund_not_guaranteed_by_request` (`0.58992`), and `warranty_alternative_remedies` (`0.51585`) remain below threshold and hand off. `missing_parcel_first_checks` has “Delivered but not received” at `0.65571`, while expected “Missing packages” is `0.51954`; final behavior hands off because accepted evidence does not cover the requested checks. The low-score expected section is not promoted.

The candidate does not meet the 90% supported-answer target on either suite. Deterministic answers remain the default. Do not tune against previously evaluated private holdouts.

## Verification and review

- Focused answer, provider-contract, frozen-case, and condition evaluation tests: **63 passed**.
- Full backend suite with real local PostgreSQL integrations enabled: **590 passed, 6 skipped, 1 warning** in 34.75 seconds. Skips: one dedicated gateway database URL (`RESOLVEAI_PHASE04_GATEWAY_TEST_URL`), one M11A import requiring separate source/target/archive inputs, and four structured PostgreSQL checks requiring the separate `resolveai_m16db` database. The warning is the existing Alembic `path_separator` deprecation.
- A bounded independent read-only subagent review completed with **no actionable findings** after fixes. It reviewed score-gate handling, exact evidence identity, generation isolation, temporal wording, fallback behavior, and context-budget allocation; focused reviewer suite: **63 passed**.
- `git diff --check` passed. No frontend code changed; Phase 04 desktop/mobile browser acceptance remains documented in `dev/04/RESULTS.md`.

## Disposition

Keep the minimal answer-path correction as a local candidate: it fixes one previously measured citation/selection error without changing access filters or safety metrics, and it converts the fresh multi-facet wrong-section answer into a safe handoff. It is not a release-quality pass. Continue with independent development cases and evaluation-dashboard work; do not access protected holdouts or activate real model answers.
