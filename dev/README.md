# ResolveAI development coordination

This public-safe folder contains the current engineering plan and local verification handoff, not a second copy of the product code or a new application.

## Working agreement

- Product owner: scope, priorities, visual acceptance, credentials, external spending and release approval.
- Remote lead: repository analysis, architecture, implementation, code review, contracts, commits and PRs. The owner has granted standing authorization (2026-12-03) for bounded development changes, development/feature branch creation and pushes, PRs, and verified merges into dev. This is not release, spending, cloud database, or destructive-operation approval.
- Local Codex (Terra): run the exact committed code, local terminal/database/browser checks, evidence collection, and bounded assigned implementation work.

Use the existing root AGENTS.md, docs/PRODUCT_CONTEXT.md, docs/CONTRACTS.md, docs/TEAM_WORKFLOW.md and docs/DECISIONS.md. Preserve the existing synthetic-only V1 boundaries; no new framework, real merchant integration, payment execution, or live provider calls.

## Git workflow

- main: stable reviewed code; owner-approved release/merge only.
- dev: shared integration branch. Small reviewed lead changes may land here; use feature/<task> from dev for larger or independent work and PR back into dev. If main contains owner-approved changes not in dev, reconcile non-destructively before starting new work.
- test: existing historical branch, leave unchanged.
- Terra must check git status --short before switching branches. Never discard, reset, stash, or overwrite uncommitted work automatically. Use a separate worktree if the owner has unrelated changes.
- Fetch and use the precise commit named in the handoff. Never force-push. Do not work in the same files concurrently. Use a new feature branch when a local fix is needed. Send the commit/diff and results to the lead for review. Terra remote pushes require explicit owner permission in the launch prompt and are limited to the assigned feature branch; the remote lead's standing development authorization does not automatically extend to Terra. Main is not changed without owner approval.

## Source of truth

- [Engineering plan](ROADMAP.md): prioritized work and release gates.
- [Current Terra handoff](TERRA.md): pointer to the active numbered phase.
- `dev/01/`, `dev/02/`, `dev/03/`, ...: chronological phase packages. Each contains `HANDOFF.md`, optional `implementations/` (lead-authored patches/source candidates), and `RESULTS.md` after local execution. Only create a phase when real work is assigned. Preserve previous phases; do not create empty placeholder directories.
- [Existing project state](../docs/PROJECT_STATE.md): historical verification and reusable implementation index. Update after verified milestone completion; do not rewrite history or copy full logs here.
- Git and PR diffs: actual implementation and review evidence. Keep application changes in backend/ and frontend/, not this folder.

## Cost and safety

No paid or real provider calls, automatic deployment, destructive database operations, protected holdout access, or secrets in Git. Keep deterministic generation default. Use synthetic disposable data and existing tests. Report skipped/blocked checks separately from passes. Stop after two failed attempts at the same cause and report the evidence. Store local runtime logs and screenshots outside Git unless explicitly reviewed and confirmed synthetic/public-safe.
