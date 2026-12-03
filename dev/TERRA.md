# Terra handoff — D01B: reconcile cloud schema with Git

**Current task: inventory/recover source before synchronization or database access.** D01 on origin/dev (1315ee574af3e495d581d0e9542134dd822227a1) passed GitHub CI. The owner reports a newer cloud Alembic head, 20261202_12, whereas all visible GitHub branches and the runtime readiness contract are at 20261124_10. The actual migration and source changes may exist only in the owner's checkout. Treat the existing database setup as owner-reported, not new Git work.

## 1. Preserve and inventory the current checkout first

Run these read-only Git/file commands in the owner's existing repository, before changing branches:

```powershell
git status --short
git branch --show-current
git rev-parse HEAD
git log --all --oneline -n 20
git log --all --oneline -- backend/migrations/versions
git diff --name-status
git diff --cached --name-status
Get-ChildItem backend/migrations/versions -File | Select-Object -ExpandProperty Name
git fetch origin
git branch -avv
```

Do not print remotes containing credentials, .env, environment values, passwords, connection URLs, raw dataset rows or private logs. Do not switch, stash, reset, clean, rebase, merge or overwrite local work. Fetch is allowed; preserve the working directory. Locate the actual migration with revision 20261202_12 and its full parent chain back to 20261124_10, whether committed, untracked or in another local branch. Inspect migration definitions, affected models/repositories, settings, readiness, deployment config, tests and relevant docs. Report exact paths, revision/down_revision pairs and what each change does. If the files are absent, report that rather than inventing migrations. Check source tree heads/history (no database connection required), from backend/ with the existing environment:

```powershell
..\.venv\Scripts\python.exe -m alembic -c alembic.ini heads
..\.venv\Scripts\python.exe -m alembic -c alembic.ini history
```

Run only if the local Alembic config is confirmed to use the normal non-connecting heads/history path. Do not run current/upgrade/downgrade/stamp against any cloud database.

## 2. Prepare the integration evidence

Identify the full local code change set associated with the missing migrations, plus any unrelated uncommitted changes. Provide a sanitized diff or prepare a separate local feature branch/worktree for the exact migration and required source/test files only, without modifying the owner's current worktree. Compare against origin/dev, including D01's auth validation fix, .env.example and Render semantic setting. Do not commit or publish secrets, data dumps, private holdouts, raw rows or operational identifiers. Do not push until the owner approves the reviewed candidate. If changes conflict, report the exact conflict; the lead owns integration.

Do not merely replace SUPPORTED_ALEMBIC_HEAD. A future change must align the actual migration chain, runtime metadata/required tables, config checks, Render and test expectations. Identify startup writes, including sequence initialization, ensure_conversation, policy recovery and any newer migration-related startup logic. Flag synthetic fixture insertion in production and any readiness gaps. Do not start a backend connected to the cloud production database, even just to check /readyz: initialization and login may write data.

## 3. Verification after the lead integrates the recovered source

Run D01 regression tests on a safe local synthetic environment and the current schema tests on an isolated disposable PostgreSQL database only. Historical tests are not fresh passes. Use the exact committed revision and report skips. For any cloud branch creation or write-bearing tests, get separate owner authorization; production is not a test target.

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend/tests/backend/test_m21_auth_boundary.py backend/tests/backend/test_m14_policy_management.py backend/tests/backend/test_security_reliability.py backend/tests/backend/test_settings.py
.\.venv\Scripts\python.exe -m pytest -q backend/tests
.\.venv\Scripts\python.exe -m compileall -q backend
Push-Location frontend
npm.cmd run typecheck
npm.cmd run build
Pop-Location
```

Owner-only release prerequisites: rotate any previously exposed role credentials and update private saved connections; confirm cloud region, resource usage and target database; explicitly approve isolated staging. Only after schema/source match and startup writes are reviewed, run the actual API on the approved isolated synthetic target with the private pooled application and commerce URLs configured, external inference disabled, and correct provisioned identity. Verify /healthz and /readyz, authorized imported order lookup, cross-customer denial, and published policy retrieval. Do not use raw source SQL in the application database. The source restoration and commerce import are already reported complete. Avoid new imports, deployments, provider calls and model downloads.

## 4. Return one concise report

- Local HEAD/branch, clean or dirty status, and exact migration filenames/revision chains.
- Associated code files and sanitized diff or candidate local branch/commit; note unrelated work.
- Local Alembic heads/history results and startup write findings.
- Test results only if safely executed, with exact commands and counts.
- Blockers and one recommended next action. If migration files are missing, stop schema integration and report.

Do not rotate credentials yourself, print secrets, touch the production database, run migrations there, force-push, merge main, or deploy. Keep account-specific details in the owner's private environment. The lead will review the recovered implementation before authorizing further work.
