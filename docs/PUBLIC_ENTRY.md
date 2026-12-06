# Public entry and identity readiness

The public landing uses the approved Concept 02 visual direction and the existing ResolveAI logo. The default root without a surface query is public. The existing `/?surface=...` widget and workspace links remain compatible. `/app` enters the console (or provisioned login); `/login` uses the existing credential flow in production and a clearly labeled demo entry locally; `/signup` explains the current invitation-only access policy. These routes require the host's existing SPA history fallback.

No new backend authentication endpoint, credentials, role grants, store connection, signup submission, or Google request is introduced. The Google control is disabled and self-service registration is visibly unavailable. The public landing contains only product-level capability descriptions and a conceptual resolution illustration. It does not render internal dashboards, customer records, operational metrics, evaluation figures, or administrative activity, authenticate visitors, or call an AI provider. Explicitly labeled local synthetic demo access remains available through the access pages. The public header/footer/access wordmark crops the existing transparent logo canvas without modifying the image. Existing workspace and widget role enforcement is unchanged.

Follow-up identity milestone, requiring owner review:
- Decide whether signup is invite-only staff onboarding or separate isolated merchant workspace creation. Do not attach new visitors to the existing merchant or auto-grant admin roles.
- Provision a Google Identity Services web OAuth client in Google Cloud with authorized origins/redirect configuration and consent branding. Keep secrets server-side; no external calls or credentials in this frontend milestone.
- Verify provider tokens server-side (issuer, signature, audience, expiration and applicable CSRF/nonce/replay protections); bind verified immutable Google subject to an explicitly authorized local account, never email-only automatic staff role assignment. Use existing durable session, CSRF, admission and authorization controls.
- Test disabled/unconfigured state, invalid/expired token, unlinked identity, duplicate binding, session creation/logout, role boundaries and real local/hosted login before enabling the button.

Google setup: https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid
Google backend verification: https://developers.google.com/identity/gsi/web/guides/verify-google-id-token

Local frontend checks: `npm run typecheck`, `npm run build`, and `npx playwright test --config=playwright.gateway.config.ts public-pages.spec.ts` from frontend, in demo and production builds. Full production-auth and widget regression remain required. No changes to Phase 08 RAG work.
