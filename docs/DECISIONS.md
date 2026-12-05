# ResolveAI durable decisions (append only for meaningful changes)

| Decision | Why | Status |
|---|---|---|
| V1 uses **synthetic company/order data**, no Shopify | No merchant connection; permits repeatable testable development | Frozen |
| One backend + one PostgreSQL + React console/widget | Less integration and operational overhead | Frozen |
| LangGraph single workflow; policy RAG + pgvector, text baseline | Demonstrate controlled AI, retrieval quality, grounded action | Frozen |
| Refund approvals do not execute funds | Human-controlled financial decisions; simulation is honest | Frozen |
| Four product roles, server-enforced permissions | Realistic separation of duties and customer privacy | Frozen |
| Navy/teal ResolveAI visuals retained | Approved UI at that earlier checkpoint; don't relitigate design | Superseded by the Slate & Indigo decision below |
| One lead + 3 on-demand coding workers + 1 independent read-only reviewer | Delegation where useful, consolidation of review | Frozen for current development |
| Reuse-first task lookup via `docs/PROJECT_STATE.md` | Prevent redo after new agent conversations, save tokens | Frozen |
| Offline mocked tests default, user runs paid external calls | Avoid accidental runtime API costs | Frozen |
| Inject policy retrieval through the existing LangGraph answer node; report retrieval mode and fall back to lexical on backend failure | Preserve one controlled workflow, keep deterministic local operation, and avoid presenting degraded retrieval as semantic success | M6 |
| Import the verified synthetic ecommerce subset into namespaced `commerce_*` tables through a narrow read-only repository | Keeps the publisher DDL out of ResolveAI, preserves existing fixtures/persistence, avoids a second permanent database, and prevents public-ID collisions | M11A |
| Keep raw/imported commerce data, generated exports/snapshots, and private evaluation holdouts outside the public repository | Public GitHub needs reproducible importer/schema code and small invented fixtures, not operational rows or answer keys; history is not rewritten retroactively | M11A privacy audit |
| Keep deterministic policy formulation as the default and make local Transformers response formulation an explicit, local-cache-only opt-in | Preserves the existing validated provider boundary, prevents model downloads or hosted calls, and fails closed to deterministic text after malformed output or timeout | M11B partial |
| Report raw semantic ranking, thresholded retrieval, and customer answer-contract outcomes separately | A similarity threshold is not a calibrated support probability; separating these metrics prevents a top-ranked policy from being misreported as a usable customer answer while retaining the conservative customer gate | M11B quality audit |
| Require low-score applicability overrides to carry internal active-version provenance | Publication and visibility alone do not prove that an injected candidate belongs to the currently authorized policy version; missing provenance must hand off, while the field remains excluded from transport citations | M16C |
| Extend structured customer answers through the existing typed facts boundary | Exact money, shipment, and imported refund-review state must come from owner-authorized database projections; combined answers require both those facts and published customer policy evidence, while missing facts hand off and no customer path gains action authority | M16-DB |
| Owner-approved Slate & Indigo branding and the selected ResolveAI mark supersede the earlier navy/teal visual direction | Keep the current application, public guidance, and docs/design/brand-guidelines.md aligned with the owner's final selection; historical navy/teal references are not restoration guidance | Frozen (2026-12-04) |

Do not record every implementation detail here; use Git commits/tests and `docs/PROJECT_STATE.md` for routine progress. A new decision entry requires the problem, chosen option, and rationale.
