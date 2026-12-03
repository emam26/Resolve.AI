# Lead implementation candidates

Base: a882b5ea1d3d49a7c38fc72c9e2fe093e9ad97cc. These are actual unified source diffs authored by the remote lead, not runtime modules to import from dev/. They have not been executed in the local project. Inspect the recovered code first: skip already-implemented changes, then use git apply --check for each patch from the isolated worktree root. If a patch conflicts, integrate only its intended reviewed changes manually; never force apply or overwrite local work. Keep the application code in backend/ and frontend/.

1. 01-demo-fixture-boundary.patch — D02: guard synthetic conversation seeding and regression test.
2. 02-policy-preview.patch — D05: authorized deterministic preview endpoint, typed client, functional React component and backend tests. Apply after migration recovery and D02/D03; rebase against actual code. Complete browser, cookie-CSRF, managed provenance and negative-case coverage before acceptance. Confirm real actor IDs, response contracts, existing fixture semantics and local environment. Review all evidence modes; production legacy-only evidence must not pass the managed-preview gate.

No code is applied merely by committing these patches. Do not claim they passed tests until Terra executes and records results. D06 is intentionally specified as measured implementation, not fabricated evaluation data. Never run evaluation against cloud data or protected holdouts.
