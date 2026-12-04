# Active Terra handoff

**Phase 04 — RAG evaluation and PostgreSQL reliability**

The owner has simplified the remote Git workflow to main and dev only. Start from the current origin/dev; Phase 03 is integrated and the provider startup settings fix (c7928f5) is preserved in its history. GitHub CI passed for c7928f5; broader Phase 04 verification remains outstanding.

Read [04/HANDOFF.md](04/HANDOFF.md), [04/implementations/README.md](04/implementations/README.md), and [04/implementations/VALIDATION_AND_EXPERIMENTS.md](04/implementations/VALIDATION_AND_EXPERIMENTS.md).

```powershell
git status --short
git fetch origin
git log -1 --oneline origin/dev
git show origin/dev:dev/04/HANDOFF.md
```

Preserve all local commits and the four modified screenshots. If the existing Terra checkout is dirty, leave it untouched and use a separate local worktree from origin/dev, with an inventory and safe reconciliation of any Phase 04 work before proceeding. No new remote feature branches. The lead owns integration into dev and the owner merges dev-to-main PRs. Terra may publish reviewed changes to dev only with explicit owner authorization and lead coordination; otherwise deliver the local commits/diffs and results to the lead.

The owner has authorized deletion of obsolete remote branches. Do not delete any branch with unique remote commits, an open PR, or active local dependence; recheck origin/dev ancestry immediately before deletion. Report any unpushed local work and preserve it. Retire test and the lead settings feature branch once the old PR is closed and their tips are ancestors of dev; retire the old Terra remote branch only after local reconciliation. Do not delete local branches/worktrees.

Also read [04/LLM_CANDIDATE_QUALIFICATION.md](04/LLM_CANDIDATE_QUALIFICATION.md) for the lead's GPT-OSS adapter update and offline qualification-harness task. No live API calls until the owner separately approves a bounded, account-verified experiment and the lead reviews the harness.

Verify the new latency-aware customer failover checkpoint in the qualification document and focused mock/real local PostgreSQL tests. The remote lead has now implemented account rolling quotas, guarded half-open recovery, public FAQ cache/SingleFlight, telemetry and async dispatch cancellation. Read the latest implementation checkpoint in the qualification document. Local PostgreSQL, real fake-upstream ASGI cancellation and performance verification remain release gates. Owner merged backend PR #8 at 29b6606. The dashboard is now integrated into dev as the separate second release. Do not reapply the retired patch. Verify direct UI and real isolated API integration checks; no hosted model activation.

No reset/clean/stash/overwrite, cloud DB action, hosted model call, deployment or main push/merge. Deliver dev/04/RESULTS.md and reviewed commits; the remote lead reviews and authors Phase 05.

Remote continuation: read the latest Phase 04 handoff; offline ranking, browser settings isolation and the admin monitor UI are now implemented. A disposable PostgreSQL CI job can cover selected integration gates while local Terra is unavailable. Verify actual results; don't repeat integrated patches. No local worktree was modified by remote implementation.
