# Terra handoff — D01 local verification

**Mode:** verify only first. Lead authored the changes; Terra owns local commands/browser evidence. Do not redesign, duplicate existing features, or use live services.

## 1. Synchronize safely

From your existing ResolveAI checkout, inspect git status --short, git branch --show-current, git remote -v (do not print embedded credentials), then git fetch origin. If clean, switch to dev (git switch dev, or git switch --track origin/dev if it does not exist locally), then git pull --ff-only origin dev. If dirty or diverged, preserve user changes and report; do not reset, clean, force-push or automatically stash. Alternatively create a fresh separate worktree with git worktree add --detach ../resolveai-d01-check origin/dev. Record git rev-parse HEAD and git status --short.

Read dev/README.md, dev/ROADMAP.md, root AGENTS.md, and the actual D01 diff. Check that the active environment is local synthetic only. Do not overwrite the user's .env; avoid real credentials and external calls. Use a dedicated test environment if the existing environment points at a real/shared database.

## 2. Exact verification scope

From root in PowerShell, with the existing approved .venv:

```powershell
.\.venv\Scripts\python.exe -m pytest -q backend/tests/backend/test_m21_auth_boundary.py backend/tests/backend/test_m14_policy_management.py backend/tests/backend/test_security_reliability.py backend/tests/backend/test_settings.py
.\.venv\Scripts\python.exe -m pytest -q backend/tests
.\.venv\Scripts\python.exe -m compileall -q backend
.\.venv\Scripts\python.exe -m pip check
git diff --check
Push-Location frontend
npm.cmd run typecheck
npm.cmd run build
Pop-Location
```

Linux/WSL: use .venv/bin/python and npm with the same arguments. Only install missing existing declared dependencies in an isolated local environment if needed and authorized; no unrelated packages or external model downloads.

Expected focused regression: malformed knowledge-policy create input yields 401 for no/invalid session, 403 without CSRF for a cookie session, and generic 422 for a verified provisioned admin with valid CSRF. The existing valid policy lifecycle and auth tests must still pass. Validate the tracked .env.example is local-only/zero-cost, and that render.yaml selects managed semantic retrieval with external inference false, zero quotas and auto deploy off. Do not actually deploy or run a hosted migration.

## 3. Local browser / runtime spot check

Use existing scripts/status-local.ps1 read-only first. Prefer existing Playwright tests in frontend/tests/e2e/; the runner starts local API/frontend processes and can reuse existing servers in demo mode. Verify reused servers really correspond to the checked-out revision; if not, use isolated free ports and explicit RESOLVEAI_PYTHON, RESOLVEAI_PLAYWRIGHT_API_PORT and RESOLVEAI_PLAYWRIGHT_FRONTEND_PORT. Do not stop unrelated services. Use installed system Chrome via RESOLVEAI_PLAYWRIGHT_EXECUTABLE if available. Run npm.cmd run test:e2e from frontend with VITE_AUTH_MODE=demo; separately run the existing production-auth.spec.ts in its documented production fixture mode only if configured safely. Note that intercepted routes are browser-contract evidence, not a real hosted integration. Check desktop/mobile widget and staff knowledge/inbox; capture synthetic screenshots only if a defect is found. No real merchant or provider credentials.

If PostgreSQL is available, verify only an explicitly authorized disposable test DB with the expected head 20261124_10 using existing documented migration/seed steps. Never point tests, seeders or migrations at a hosted or real merchant DB. Report unavailable PG separately.

## 4. Return one short report

- Commit SHA, working tree status, environment (local/test only).
- Each command, exit code and exact pass/fail/skip counts.
- Browser and PG outcomes, including whether real server or mocks were used.
- Any defect: reproduction, exact error (redacted), file/symbol and proposed minimal change.
- No automatic push to main, deployment, paid API requests, or credential disclosure.
- If a local fix is required, create a feature/d01-local-fix branch from dev, keep scope narrow, report diff/commit; push only when explicitly assigned/approved. Otherwise report to the lead without edits.

Stop on unsafe environment, unrelated changes, missing required credentials, or two failed attempts at the same cause. The lead will review actual evidence and choose the next bounded milestone. Only the lead invokes the repository's existing milestone notification procedure when appropriate.
