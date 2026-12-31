# World-standards gap roadmap

Honest status vs OWASP ASVS, WCAG 2.2 AA, PWA, API, privacy,
testing/CI, observability, medical safety. Full Dari report is kept
by the operator. Summary:

Done: strong bearer keys + separate approval key, CSP/security
headers + HSTS (Netlify), SSRF guards, approval gates, no
delete/merge/spend tools, rate limiting (best-effort online),
request IDs, structured error codes, health endpoint, input
limits, accessibility basics, 100+ tests on Python 3.11/3.12,
SECURITY/PRIVACY/CONTRIBUTING, Dependabot config.

Remaining, in priority order:
1. CI approval (owner click: Actions → Approve and run) and
   workflow hardening (SHA-pinned actions, persist-credentials:
   false, timeouts, secret scanning) — automation lacks the
   `workflows` permission (403).
2. Hosted backend for the full Python agent (managed TLS, WAF,
   shared rate limiting, uptime monitoring/alerts, backups/DR).
3. Per-user accounts with MFA/SSO and role-based authorization;
   audit logs shipped to a tamper-evident store.
4. Managed database encryption at rest + key management (KMS),
   tested restore.
5. Independent penetration test and WCAG 2.2 AA audit.
6. Model evaluation suite, medical governance/clinical validation,
   legal/privacy review before any patient-facing use.
