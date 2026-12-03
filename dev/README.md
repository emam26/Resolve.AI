# ResolveAI development coordination

This public-safe folder contains the current engineering plan and local verification handoff, not a second copy of the product code or a new application.

## Working agreement

- Product owner: scope, priorities, visual acceptance, credentials, external spending and release approval.
- Remote lead: repository analysis, architecture, implementation, code review, contracts, commits and PRs. The owner has granted standing authorization (2026-12-03) for bounded development changes, direct commits and pushes to dev, and creation of dev-to-main release PRs. This is not release, spending, cloud database, or destructive-operation approval.
- Local Codex (Terra): run the exact committed code, local terminal/database/browser checks, evidence collection, and bounded assigned implementation work.

Use the existing root AGENTS.md, docs/PRODUCT_CONTEXT.md, docs/CONTRACTS.md, docs/TEAM_WORKFLOW.md and docs/DECISIONS.md. Preserve the existing synthetic-only V1 boundaries; no new framework, real merchant integration, payment execution, or live provider calls.

## Git workflow

- `main`: stable reviewed release baseline. Only the owner merges release PRs; never push directly.
- `dev`: the single shared development branch. The remote lead commits implementation, tests and documentation directly to dev under standing authorization. Use small coherent commits, fetch/check the current head before writing, and run CI and relevant local verification. No routine remote feature branches or intermediate PRs.
- Open one draft PR from dev to main for an active release milestone; keep it draft until release gates pass. The owner reviews and merges it. Reconcile owner-approved main commits into dev non-destructively afterward.
- Terra checks git status --short before switching branches, preserves unrelated/uncommitted owner work, and tests a precisely identified dev commit in a safe local worktree. Local-only branches/worktrees are permitted for isolation, but do not create remote feature branches. Never reset, clean, stash, overwrite, force-push, or work concurrently on the same files.
- Terra sends its local commit IDs, public-safe patch/diff and results to the lead. If the owner explicitly authorizes a dev push and the lead approves the checkpoint, reconcile the latest dev non-destructively, verify the resulting diff, then publish to dev. No competing writers or direct main pushes. Otherwise the lead integrates the patch.
- The owner authorizes retirement of obsolete remote test/feature branches after confirming zero unique remote commits, no open dependent PRs and no active local work relying on them. Do not delete local branches/worktrees or unpublished commits. The active Terra branch is retired only after Terra preserves and reconciles its local work. Historical handoffs retain their original references.

## Source of truth

- [Engineering plan](ROADMAP.md): prioritized work and release gates.
- [Current Terra handoff](TERRA.md): pointer to the active numbered phase.
- `dev/01/`, `dev/02/`, `dev/03/`, ...: chronological phase packages. Each contains `HANDOFF.md`, optional `implementations/` (lead-authored patches/source candidates), and `RESULTS.md` after local execution. Only create a phase when real work is assigned. Preserve previous phases; do not create empty placeholder directories.
- [Existing project state](../docs/PROJECT_STATE.md): historical verification and reusable implementation index. Update after verified milestone completion; do not rewrite history or copy full logs here.
- Git and PR diffs: actual implementation and review evidence. Keep application changes in backend/ and frontend/, not this folder.

## Cost and safety

No paid or real provider calls, automatic deployment, destructive database operations, protected holdout access, or secrets in Git. Keep deterministic generation default. Use synthetic disposable data and existing tests. Report skipped/blocked checks separately from passes. Stop after two failed attempts at the same cause and report the evidence. Store local runtime logs and screenshots outside Git unless explicitly reviewed and confirmed synthetic/public-safe.
