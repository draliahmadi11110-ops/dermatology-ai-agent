# Changelog — تاریخچهٔ تغییرات

## 1.5.0 — 2026-12-31

Full line-by-line Dari translation without reduction: structured article
blocks (title, abstract, headings, every paragraph, table captions/cells,
figure captions, references unchanged in Latin), paragraph-by-paragraph
batch translation with progress and retries, no 18,000-character cap,
OA-status badge per result, and an explicit pre-download warning when
only the abstract is legally available (paywalls never bypassed).

## 1.4.0 — 2026-12-31

Full article + Dari translation download per research result in the online
PWA: open-access full text via Europe PMC / PMC OA / Unpaywall (paywalls
never bypassed; abstract document with Dari notice otherwise) and in-app
Dari translation Word download.

## 1.3.0 — 2026-12-31

Content standards: evidence classification/ranking, Vancouver citations
with DOI/PMID verification links, deduplication, recency labels, abstract
honesty (no fabricated findings), medical-safety block (red flags, drug
prompts, educational disclaimer, no patient-specific dosing), Dari
terminology glossary, structured Dari research report / open-ended exam
questions / journal-club appraisal, 20-query benchmark + content QA,
guideline source list and governance doc. Online PWA mirrors these.

## 1.2.0 — 2026-12-31

World-standards hardening: dashboard accessibility (skip link, focus,
aria-live, 44px targets, reduced motion), SECURITY/PRIVACY/CONTRIBUTING,
accessibility statement, SBOM note, Dependabot + CODEOWNERS, gap roadmap.
Online API: rate limiting, request IDs, structured error codes, health
endpoint, input limits.

## 1.1.0 — 2026-12-31

### Phase 8 — Mobile app (PWA)
- Dashboard is an installable PWA («ایجنت درماتولوژی», fa-AF RTL,
  standalone): web app manifest, generated 192/512 + maskable +
  apple-touch icons (stdlib PNG), Dari offline page, install prompt
  button and iOS Add-to-Home-Screen note.
- Service worker caches the app shell only; API responses and
  authenticated data are never cached. Install requires HTTPS
  (except localhost); the backend server is still required.
  See [docs/phase-8-pwa.md](docs/phase-8-pwa.md).

## 1.0.0 — 2026-12-31

First complete release. Phases 1–6 merged to `main`; 102 tests pass on
Python 3.11 and 3.12. No public deployment; hosting remains the owner's
decision.

### Phase 6 — Dashboard and deployment readiness
- Dari RTL / English web dashboard at `/`: agent status, recent tasks,
  pending approvals with approve/reject, project-memory metadata, tool
  list. Keys live only in tab memory; strict CSP; no external assets.
- Authenticated dashboard APIs; `docker-compose.yml` (loopback-only,
  hardened), `.env.example`, systemd example, deployment guide.

### Phase 5 — Complete agent
- Multi-page Dari PDF with embedded Noto Naskh Arabic (SIL OFL 1.1),
  RTL shaping, extractable text.
- Structured PubMed / Crossref / Europe PMC search with DOI/PMID
  citations, no API key, SSRF-guarded.
- Multi-page Dari RTL static sites; Word headings/tables/RTL;
  multi-sheet Excel; read-only GitHub issues/PR/checks; QA compile
  check; offline end-to-end demo (`examples/phase5_demo.py`).

### Phase 4 — Autonomous work tools
- Guarded HTTPS research with citations; static site builder;
  approval-gated code patching with diff preview; Word/PDF/Excel
  generation (stdlib only); GitHub status + approval-gated writes;
  fixed-command QA runs; publish-intent tool that refuses without
  explicit approval and publishes nothing by default.
- No delete tool, no merge tool, no tool that spends money.

### Phase 3 — Security and privacy audit
- Optional authenticated encryption of stored task/memory text;
  `project_id` isolation; atomic single-use approvals; agent
  file-write limits; project memory never injected into
  dermatology-education tasks; prompt-injection labeling; wider
  privacy/secret patterns; HTTP security headers; secure delete.

### Phase 2 — Multi-agent workflow
- Deterministic planner, specialist agents, task tracking, SQLite
  project memory, per-agent tool permissions, expiring single-use
  human approvals, QA gate, authenticated `/v2` APIs.

### Phase 1 — Core agent service
- Dermatology education endpoint with emergency-phrase screening,
  no-diagnosis/no-prescription instructions, heuristic output filter,
  clinician disclaimer; bearer auth; hardened Docker image; CI.
