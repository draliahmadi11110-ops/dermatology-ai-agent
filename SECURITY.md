# Security Policy | سیاست امنیتی

## Reporting | گزارش آسیب‌پذیری
Report vulnerabilities privately to the repository owner via GitHub
(Security → Report a vulnerability, if enabled) or a private channel.
Do not open a public issue with exploit details, and never include
real keys, tokens, or patient data.

آسیب‌پذیری را خصوصی به مالک مخزن گزارش دهید؛ کلید واقعی یا دادهٔ
بیمار را هرگز در گزارش نگذارید.

## Supported versions
Only the latest release on `main` is supported.

## Security model (summary)
- Bearer API keys (32+ chars), separate approval key, constant-time
  comparison; keys are never stored in the browser or logged.
- Human approval for sensitive writes, publishing, and GitHub writes;
  no delete, merge, or spending tools.
- SSRF protections, prompt-injection labeling, medical-safety
  separation: educational/research use only, not unsupervised
  clinical decision-making.
- Known limits are documented in `docs/world-standards-roadmap.md`.
