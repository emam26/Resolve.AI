# V1 contracts — lead-owned provisional handshake

**Status: draft, not a frozen OpenAPI specification.** Before a cross-component parallel batch, the lead freezes only the endpoints and response models that batch needs. Keep one source of truth; do not allow workers to invent divergent schemas. Business data below is synthetic.

## Backend/API principles
- Suggested prefix `/api/v1`, consistent structured error responses and role-appropriate responses.
- Authenticate actors server-side. Private order lookup requires verified customer-session ownership OR authorized staff access linked to the case. No raw order ID as sole proof. Nonexistent/foreign records should not leak existence to customers.
- Tool calls go through typed services. Customer-facing model never decides refund eligibility, authorization, or approval state.
- Use stable IDs and timestamps. Define fields once using Pydantic and generated/derived TypeScript types when practical; avoid hand-maintained duplicate shapes.

## First thin-slice endpoints (freeze these first)
- `POST /api/v1/auth/demo-login` — **demo only**, returns established synthetic actor/session; production credential verification is not implied. Role/customer relationship is checked server-side.
- `GET /api/v1/me` — authenticated actor details and role grants.
- `GET /api/v1/orders/{order_id}` — actor-scoped order summary with order status, payment status and shipment status; never another customer's order.
- `POST /api/v1/conversations` — begin a widget conversation.
- `POST /api/v1/conversations/{id}/messages` — append a message and return accepted state, tool/policy evidence where appropriate, and handoff state. The server determines the author; client cannot impersonate staff.
- `GET /api/v1/conversations/{id}` — authorized transcript and state.

**Lead must write exact request/response JSON and denial/error contracts before delegating these paths.** Do not build all endpoints upfront. If streaming isn't necessary, use normal HTTP responses in V1.

### M0 frozen contract: demo identity and order investigation

This contract is the minimum handshake for the first implementation milestone. It is intentionally HTTP/JSON-shaped even before the FastAPI application exists. All IDs and records are synthetic.

#### Authentication

`POST /api/v1/auth/demo-login`

Request:

```json
{
  "demo_actor_id": "customer_001"
}
```

The server accepts only a configured synthetic demo actor ID. The client does not submit a role or customer relationship.

Success `200 OK`:

```json
{
  "session_id": "demo-session-customer_001",
  "actor": {
    "actor_id": "customer_001",
    "display_name": "Demo Customer",
    "role": "customer",
    "customer_id": "customer_001",
    "permissions": ["orders:read:self"]
  }
}
```

Invalid or unknown demo actor `422 Unprocessable Entity`:

```json
{
  "error": {
    "code": "invalid_demo_actor",
    "message": "The requested demo actor is not available.",
    "details": {}
  }
}
```

#### Current actor

`GET /api/v1/me`

Authentication: `Authorization: Bearer demo-session-customer_001`

Success `200 OK`:

```json
{
  "actor_id": "customer_001",
  "display_name": "Demo Customer",
  "role": "customer",
  "customer_id": "customer_001",
  "permissions": ["orders:read:self"]
}
```

Missing or invalid session `401 Unauthorized`:

```json
{
  "error": {
    "code": "unauthenticated",
    "message": "Authentication is required.",
    "details": {}
  }
}
```

#### Customer-scoped order summary

`GET /api/v1/orders/{order_id}`

Authentication: `Authorization: Bearer demo-session-customer_001`

Success `200 OK`:

```json
{
  "order_id": "order_1001",
  "status": "delayed",
  "payment_status": "paid",
  "shipment_status": "delayed",
  "estimated_delivery_date": "2026-11-08"
}
```

Missing or foreign order `404 Not Found` (existence-hiding contract):

```json
{
  "error": {
    "code": "order_not_found",
    "message": "The requested order was not found.",
    "details": {}
  }
}
```

The first implementation may support only customer self-access. Staff access linked to an authorized case is a later milestone and must not be inferred from a client-supplied role or order ID.

#### M0 model constraints

- `role` is one of `customer`, `support_agent`, `refund_approver`, or `merchant_admin`.
- M0 order `status` is one of `processing`, `in_transit`, `delayed`, `delivered`, or `cancelled`.
- M0 `payment_status` is one of `pending`, `paid`, or `failed`; no refund transaction is represented.
- M0 `shipment_status` is one of `not_shipped`, `in_transit`, `delayed`, or `delivered`.
- `estimated_delivery_date` is an ISO date or `null`.
- The shared error envelope is `{ "error": { "code": string, "message": string, "details": object } }`.

### M1 frozen contract: authenticated widget inquiry

M1 adds a deterministic transcript handshake to the M0 identity and order contract. M1 does not call an LLM or claim a grounded answer; `assistant_reply` remains `null` until M2.

#### Begin conversation

`POST /api/v1/conversations`

Authentication: `Authorization: Bearer demo-session-customer_001`

Request:

```json
{
  "channel": "widget",
  "order_id": "order_1001"
}
```

`order_id` may be `null` for a public-policy conversation. When present, the server verifies ownership before creating the conversation.

Success `201 Created`:

```json
{
  "conversation_id": "conv_1001",
  "channel": "widget",
  "state": "AI_ACTIVE",
  "order_id": "order_1001",
  "messages": []
}
```

Foreign or missing order `404 Not Found` uses the M0 `order_not_found` envelope. Missing or invalid session uses the M0 `unauthenticated` envelope.

#### Append a customer message

`POST /api/v1/conversations/{conversation_id}/messages`

Authentication: `Authorization: Bearer demo-session-customer_001`

Request:

```json
{
  "content": "Where is my order?"
}
```

Success `201 Created`:

```json
{
  "conversation_id": "conv_1001",
  "state": "AI_ACTIVE",
  "message": {
    "message_id": "msg_1001",
    "author_type": "customer",
    "content": "Where is my order?",
    "created_at": "2026-11-21T12:00:00Z"
  },
  "assistant_reply": null,
  "evidence": [],
  "handoff_reason": null
}
```

The server supplies `author_type`, identity, state, timestamps, and evidence. The client cannot submit a staff role, assistant response, citation, or handoff state. Empty content is `422 message_required`; a foreign/missing conversation is `404 conversation_not_found`.

#### Read a conversation

`GET /api/v1/conversations/{conversation_id}`

Authentication: `Authorization: Bearer demo-session-customer_001`

Success `200 OK`:

```json
{
  "conversation_id": "conv_1001",
  "channel": "widget",
  "state": "AI_ACTIVE",
  "order_id": "order_1001",
  "messages": [
    {
      "message_id": "msg_1001",
      "author_type": "customer",
      "content": "Where is my order?",
      "created_at": "2026-11-21T12:00:00Z"
    }
  ]
}
```

#### M1 conversation constraints

- `channel` is `widget`.
- `state` is initially `AI_ACTIVE`; later state transitions remain server-controlled.
- `author_type` is `customer` for M1-created messages; no client-supplied author is accepted.
- `assistant_reply`, `evidence`, and `handoff_reason` are explicit M1 response fields and remain empty/null until a later approved capability supplies them.
- M6 adds `retrieval_mode` to the append response. It is one of `not_applicable`, `lexical`, `semantic`, or `lexical_fallback`, so a lexical degradation is not presented as a semantic success.
- A customer may read and append only to conversations established for that customer session.

### M3 frozen contract: handoff, support inbox and human takeover

M3 preserves the M1 widget response shapes and adds server-authored staff
workflow routes. The only valid conversation transition path is
`AI_ACTIVE -> HANDOFF_QUEUED -> HUMAN_ACTIVE -> RESOLVED`.

- `POST /api/v1/conversations/{conversation_id}/handoff`: authenticated
  customer owner only; `AI_ACTIVE` becomes `HANDOFF_QUEUED` and returns the
  existing `ConversationSummary` shape. Invalid state returns `409`.
- `GET /api/v1/support/inbox`: `support_agent` only; returns
  `{ "conversations": [SupportConversationSummary] }` for queued or human-
  active conversations.
- `POST /api/v1/support/conversations/{conversation_id}/claim`:
  `support_agent` only; atomically claims a queued conversation and returns
  `SupportConversationSummary` in `HUMAN_ACTIVE`. A second claim returns
  `409`.
- `POST /api/v1/support/conversations/{conversation_id}/messages`:
  assigned support agent only; appends a staff-authored message in
  `HUMAN_ACTIVE`, with `assistant_reply: null`.
- `POST /api/v1/support/conversations/{conversation_id}/resolve`:
  assigned support agent only; transitions `HUMAN_ACTIVE` to `RESOLVED`.

Customer and staff ownership/role checks are server-side. Resolved
conversations are read-only (`409`), and no route in M3 performs an automated
reply or external payment operation. Conversation/message storage uses the
SQLAlchemy repository with a configurable database URL; local tests use
SQLite, while PostgreSQL execution and migrations remain unverified.

### M4 frozen contract: simulated refund review

M4 records a review decision only. It never calls a payment provider and never
creates a `REFUNDED` state.

- `POST /api/v1/support/conversations/{conversation_id}/refunds`: assigned
  `support_agent` in `HUMAN_ACTIVE` creates a pending request with
  `amount_cents`, `reason`, and `idempotency_key`; the linked order must be
  owned by the conversation and the amount must be within the synthetic
  refundable limit. Repeating the same idempotency key returns the same pending
  record.
- `GET /api/v1/refunds`: `refund_approver` only; lists review records.
- `POST /api/v1/refunds/{refund_id}/approve`: a separate
  `refund_approver` transitions `PENDING_REVIEW` to
  `APPROVED_EXTERNAL_ACTION_REQUIRED` and records the approver.
- `POST /api/v1/refunds/{refund_id}/reject`: a separate
  `refund_approver` transitions `PENDING_REVIEW` to `REJECTED` and records the
  approver.

Support agents cannot approve their own requests, merchant admin is not
implicitly an approver, duplicate pending creation is idempotent, and all
invalid state/role/amount actions return an error rather than a success.

### M11A frozen contract: imported synthetic commerce boundary

M11A adds an optional, read-only `CommerceRepository` behind
`RESOLVEAI_COMMERCE_DATABASE_URL`. It is not an authentication source and it
does not change the existing conversation or refund persistence contracts.

- Imported public IDs are `commerce_order_<source-order-id>`, distinct from V1
  in-memory fixture IDs.
- `CommerceRepository.order_for_customer(public_order_id, customer_id)` joins
  the explicit server-side demo identity mapping with the imported order owner.
  A missing mapping, foreign order, or unknown ID returns no record so the API
  preserves its `404` existence-hiding behavior.
- The existing typed order-facts tool and `GET /api/v1/orders/{order_id}` use
  this boundary when configured, then preserve in-memory fixtures as a
  fallback. No model-generated SQL or source-schema query is introduced.
- Imported order totals set the maximum requestable simulated refund amount,
  still capped by the V1 local review limit. Approval remains
  `APPROVED_EXTERNAL_ACTION_REQUIRED`, never a payment execution.
- Customer-facing policy evidence remains independently filtered to published,
  public policy documents. Imported tickets or staff-only refund-review policy
  content are not customer evidence.
- Import completion records include a deterministic hash of the generated
  cases/messages/events/refunds payload. Changing scenario output cannot be
  mistaken for an unchanged import solely because aggregate row counts match.

### M2 frozen contract: published policy evidence and grounded answer

M2 introduces an internal, deterministic policy service contract. It is not a public route yet and must not call a paid model or expose draft/internal evidence to customers.

`retrieve_published_policy(query, audience, top_k=3)` returns a ranked list of:

```json
{
  "document_id": "delivery-policy",
  "document_version": "v2",
  "section": "Delayed shipments",
  "release_id": "release_2026_11_01",
  "visibility": "public",
  "score": 2.0,
  "text": "If a shipment is delayed, customers may contact support for an updated estimate."
}
```

Required filtering: `status` must be `published`; `audience="customer"` may receive only `visibility="public"`; results are ordered by deterministic descending score with stable tie-breaking; `top_k` is positive. No sufficient evidence returns an empty list.

`answer_from_published_policy(query, audience="customer")` returns:

```json
{
  "answer": "If a shipment is delayed, contact support for an updated estimate.",
  "evidence": [
    {
      "document_id": "delivery-policy",
      "document_version": "v2",
      "section": "Delayed shipments",
      "release_id": "release_2026_11_01",
      "visibility": "public",
      "score": 2.0,
      "text": "If a shipment is delayed, customers may contact support for an updated estimate."
    }
  ],
  "grounded": true,
  "needs_handoff": false
}
```

Unknown or insufficiently supported questions return `answer: null`, `evidence: []`, `grounded: false`, and `needs_handoff: true`. M2 must include a predeclared offline evaluation set covering a published public hit, a wrong/unpublished version, an internal-only policy, and an unknown-answer case. Do not rewrite labels after observing retrieval results.

## Later V1 endpoints (add when milestone needs them)
- Knowledge: document create/list -> index -> test retrieval -> publish active version -> get published release.
- Support: queue/list, conversation claim/takeover, human reply, resolve, ticket create/list/detail.
- Refunds: request from linked case, list/detail, approve/reject; review decision only. No provider refund endpoint.
- Settings: basic demo memberships/role grants as needed, enforced server-side.

## Canonical state invariants
- Conversation `AI_ACTIVE -> HANDOFF_QUEUED -> HUMAN_ACTIVE -> RESOLVED`; claims atomic, a second claim conflicts; human state prohibits AI auto-replies.
- Policy release: `DRAFT -> INDEXING -> READY_FOR_TEST -> PUBLISHED` or `FAILED`; last published release stays active if new indexing fails. Source citation includes document/version/section/release.
- Refund: `PENDING_REVIEW -> APPROVED_EXTERNAL_ACTION_REQUIRED | REJECTED`; no `REFUNDED` based on approval. Idempotent pending creation, amount constraints, actor separation and audit record.
- Provider capabilities not applicable in V1; do not add Shopify capability flags or integration routes now.

## Response/error expectations
- Relevant `401` unauthenticated, `403` forbidden, `404` missing or existence-hiding, `409` duplicate/ownership/state conflict, `422` validation; do not invent 200 success for denied actions.
- Cited answers must reference active published policy evidence, never draft or internal policies.
- Distinguish API transport success from grounded AI answer; uncertain answers can hand off.

## Rule for changes
The lead owns this document and the shared OpenAPI contract when created. Worker requests a modification; lead evaluates/updates contract and communicates the change **before** multiple workers implement it. Record any change in `docs/DECISIONS.md` if it is architectural, not merely a field correction.


## Reference UI integration (M22 local contract)

- `GET /api/v1/support/conversations/{conversation_id}/order` — authenticated support agent only. Returns the existing `OrderSummary` for the server-owned linked order, limited to a queued case or a human-active/resolved case assigned to that actor. Missing/out-of-scope case or order: 404. Unauthenticated: 401; wrong role: 403. Customer `/orders/{order_id}` remains customer-only.
- `GET /api/v1/workspace/policy-audit?limit=50` — merchant admin only; `limit` 1–100; most recent persisted policy events, existing `PolicyAuditListResponse`. 401/403 for unauthorized roles; invalid bounds: 422. Not a unified audit stream.
- `POST /api/v1/auth/login` — existing M21 provisioned account login `{username,password}`, returns `{actor,csrf_token}` with HttpOnly session cookie. Production UI uses cookie credentials, keeps only the CSRF nonce in memory and verifies `/me`. Cookie-authenticated mutations reject a missing or empty CSRF cookie or header. No session tokens are stored in localStorage.

Provisioned production sessions and admission windows use the configured
PostgreSQL database at Alembic head `20261204_13`; unavailable or unmigrated
auth state returns a safe `503` rather than falling back to demo auth.
Synthetic demo authentication remains local-only and uses the bounded
in-process test path. These additions are locally verified contracts; hosted
cross-origin cookie behavior and owner visual approval remain separate gates.

## Phase 03 policy inspection

- `POST /api/v1/knowledge/playground` — merchant admin only; customer-visible policy evidence, bounded query, deterministic output and existing CSRF/admission checks. Retrieval failures and insufficient evidence hand off. Production retrieval excludes unmanaged and stale evidence before ranking.
- `GET /api/v1/knowledge/evaluation-report` — merchant admin only; a fixed, validated aggregate synthetic report or an unavailable state. It does not run evaluations or accept paths. A source/corpus mismatch is labeled historical; it does not qualify a live model.

- `GET /api/v1/workspace/ai-gateway` — merchant admin only (401/403 otherwise); read-only provider order, credential presence booleans, verified-cap configuration indicators, eligible model/cooldown status, rolling quota windows, and process-local attempt/cache metrics when configured. Disabled/unavailable states and absent metrics remain explicit; no prompt, credential, customer record, provider discovery or live probe. The AI Gateway workspace page consumes this endpoint, clears protected snapshots on 401/403, and labels stale snapshots for temporary errors. No activation or configuration mutation control.
