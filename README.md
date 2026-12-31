# Dermatology Education Agent — ایجنت آموزشی درماتولوژی (نسخهٔ ۱.۱.۰)

## خلاصه به دری

این سیستم دو بخش دارد: (۱) سرویس آموزش عمومی درماتولوژی با غربال
عبارات اضطراری، بدون تشخیص و تجویز، و با سلب مسئولیت بالینی؛
(۲) سیستم چندایجنتی کار پروژه که می‌تواند تحقیق علمی از PubMed،
Crossref و Europe PMC با ذکر منبع انجام دهد، وب‌سایت استاتیک
چندصفحه‌ای دری بسازد، کد را با پیش‌نمایش تغییرات اصلاح کند، سند
Word، PDF دری و Excel تولید کند، وضعیت GitHub را بخواند و با تأیید
انسان بنویسد، و تست و بررسی کیفیت انجام دهد. داشبورد وب دری در
نشانی `/` وضعیت ایجنت، وظایف و تأییدهای در انتظار را نشان می‌دهد.

**مدل تأیید:** هر نوشتن فایل، حافظه، GitHub و انتشار فقط پس از تأیید
صریح با کلید تأیید جدا انجام می‌شود؛ تأییدها یک‌بارمصرف و
۱۵ دقیقه‌ای‌اند. ابزار حذف، merge و هزینه وجود ندارد و انتشار به‌طور
پیش‌فرض فقط قصد تأییدشده را ثبت می‌کند و چیزی عمومی نمی‌شود.
کلیدهای واقعی فقط در `.env`/محیط باشند، نه در کد و نه در چت.

**محدودیت:** فیلترهای پزشکی heuristic و ناقص‌اند؛ سیستم برای آموزش،
تحقیق و کار پروژه است، نه تصمیم بالینی بدون نظارت پزشک. جزئیات:
[اپ موبایل (PWA)](docs/phase-8-pwa.md)، [یادداشت نسخهٔ ۱.۰.۰](docs/release-1.0.0.md) و
[تاریخچهٔ تغییرات](CHANGELOG.md).

A self-hostable HTTP service for general skin-health education, plus a Phase 2 multi-agent project workflow using an OpenAI-compatible chat-completions API. The dermatology endpoint checks a limited set of emergency phrases before contacting the model, instructs the model not to diagnose or prescribe, screens generated text for common direct diagnosis and medication patterns, and adds a clinician-care disclaimer to every response.

**This is a software reference project, not a medical device or a substitute for professional care.** It does not analyze images, provide diagnoses, recommend treatment plans, or establish a patient relationship. Both the emergency phrase screen and generated-answer filter are heuristic and incomplete; they can miss emergencies or unsafe advice, and can also reject harmless content. Do not rely on them to determine whether care is needed. Do not use this project for unsupervised patient care.

## Requirements

- Python 3.11 or newer
- An API key for an OpenAI-compatible provider to answer non-emergency questions

The application and tests use only the Python standard library.

## Run locally

```sh
export DERMATOLOGY_AGENT_API_KEY="your-provider-key"
export DERMATOLOGY_AGENT_SERVICE_API_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export DERMATOLOGY_AGENT_APPROVAL_API_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
# Optional: point to another provider that supports the OpenAI chat-completions API.
export DERMATOLOGY_AGENT_BASE_URL="https://api.openai.com/v1"
export DERMATOLOGY_AGENT_MODEL="gpt-4o-mini"

PYTHONPATH=src python -m dermatology_agent
```

The server listens on `127.0.0.1:8000` by default. Separate service and approval API keys of at least 32 characters are required at startup. Configure the bind address and port with `DERMATOLOGY_AGENT_HOST` and `DERMATOLOGY_AGENT_PORT`.

## API

`GET /health` returns process health and whether a model API key is configured. It does not make a provider request.

`POST /v1/consultations` accepts a JSON object with a single `question` string (1–4000 characters):

```sh
curl http://localhost:8000/v1/consultations \
  -H "Authorization: Bearer $DERMATOLOGY_AGENT_SERVICE_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"question":"What are common causes of dry skin?"}'
```

Successful responses include a request ID, answer, and safety level:

```json
{
  "request_id": "…",
  "response": "…",
  "safety_level": "general_information"
}
```

If a configured emergency phrase is detected, the service returns general emergency guidance without sending the question to the model. The response is marked `emergency_guidance`; the phrase screen is not a comprehensive triage system. Missing or invalid bearer tokens return `401`. Requests that need a model but have no configured provider API key return `503`. Invalid requests return `400`; oversized bodies return `413`; provider failures return `502` or `504`.

## Agent workflow

1. The API validates the request size, media type, JSON, and question length.
2. The agent checks the question against a small, explicit emergency phrase list. A match short-circuits provider access and returns emergency guidance.
3. Otherwise, the agent sends the question to the configured chat-completions endpoint with a dermatology education system prompt and an output-token limit. The model is instructed to provide general information, avoid diagnoses and medication instructions, explain uncertainty, and recommend a qualified clinician for personal concerns.
4. A heuristic output filter replaces answers matching common diagnosis or medication patterns with a generic clinician referral. This filter is not comprehensive and is not a clinical validation system.
5. The service appends a medical disclaimer and returns a request ID and safety level.

The agent is stateless: it does not retain conversation history. Application logs record HTTP methods and statuses, not client addresses, request paths, question text, or model responses. Questions are still sent to the configured model provider; review its data handling terms before sending health information.

## Phase 2 multi-agent workflow

Phase 2 adds authenticated `/v2` task, approval, and project-memory endpoints. The deterministic planner dispatches structured task messages to specialist agents, stores task plans and step status in SQLite, and runs a heuristic QA check before completing a task. Emergency phrase matches route through the dermatology safety response before any provider call, including multi-agent tasks. Research uses model knowledge, supplied task context, and (Phase 4) cited sources fetched by the guarded `research.fetch` tool. File writes and project-memory writes pause for approval and require the separate approval bearer token.

Example task request:

```sh
curl http://localhost:8000/v2/tasks \
  -H "Authorization: Bearer $DERMATOLOGY_AGENT_SERVICE_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{
    "kind":"document_generation",
    "goal":"Draft an overview of the project architecture.",
    "context":{"audience":"engineering team"},
    "output_path":"architecture.md",
    "privacy_acknowledged":true
  }'
```

Supported `kind` values are `research`, `dermatology_education`, `software_engineering`, `document_generation`, and `multi_agent`. Set `use_project_memory:true` to include recent approved project notes in the agent context, or `remember_result:true` to request a separately approved memory write. A returned `waiting_approval` status includes a `pending_approval_id`. Inspect the exact tool, path, and arguments with `GET /v2/approvals/{approval_id}` using the approval key, then approve or reject it:

```sh
curl http://localhost:8000/v2/approvals/$APPROVAL_ID \
  -H "Authorization: Bearer $DERMATOLOGY_AGENT_APPROVAL_API_KEY"

curl -X POST http://localhost:8000/v2/approvals/$APPROVAL_ID \
  -H "Authorization: Bearer $DERMATOLOGY_AGENT_APPROVAL_API_KEY" \
  -H 'Content-Type: application/json' \
  -d '{"decision":"approved"}'
```

The service key protects `GET /v2/tasks/{id}`, `DELETE /v2/tasks/{id}`, `GET /v2/memory`, and `DELETE /v2/memory/{id}`. The separate approval key protects `GET` and `POST /v2/approvals/{id}`; the GET response exposes the exact proposed tool arguments for operator review. Approval records expire after 15 minutes, are bound to one tool/agent/argument set, and cannot be replayed. Task deletion also removes its approval and memory records. `privacy_acknowledged` is required for task creation; basic pattern checks reject some obvious identifiers and credentials, but are not comprehensive privacy protection.

Task history and project memory are stored in a local SQLite database with owner-only file and directory permissions on POSIX systems. Set `DERMATOLOGY_AGENT_MEMORY_ENCRYPTION_KEY` (at least 32 characters, different from every API key) to encrypt stored goal, context, output, approval-argument and memory text at rest with authenticated encryption; ids, kinds, statuses and timestamps remain plaintext metadata, and rows written before the key was set remain plaintext until rewritten. Without that key the database text is **not encrypted**. Keep the key in a secret manager: losing it makes encrypted rows unreadable. Do not submit protected health information, personal identifiers, or secrets. Tasks and memory are scoped by `project_id` (default `default`; `GET /v2/memory?project_id=...`), and project memory is never injected into dermatology-education tasks. Access to the service and approval keys is still shared by all holders; the MVP does not provide per-user authorization, retention scheduling, or audit identities, so `project_id` is data separation, not a security boundary against key holders. Agent outputs, QA, privacy checks, and approval workflows are safeguards, not guarantees of factuality or safety. Review all outputs and sensitive operations.

## Phase 4 autonomous work tools

Phase 4 adds real work tools to the approval-gated registry: guarded HTTPS
research/source search with citations, a static website/app scaffold builder,
approval-gated code patching with diff preview, Word/PDF/Excel generation
(stdlib only), GitHub status plus approval-gated issue/PR/comment writes,
fixed-command QA test runs, and a publish-intent tool that refuses to run
without explicit human approval and publishes nothing externally by default.
There is no delete tool, no merge tool, and no tool that spends money. The
dermatology-education agent cannot use any of these tools. Full capability
and control-boundary documentation (Dari + English):
[docs/phase-4-autonomous-tools.md](docs/phase-4-autonomous-tools.md).
Optional environment settings: `DERMATOLOGY_AGENT_GITHUB_TOKEN` (approved
GitHub writes only) and `DERMATOLOGY_AGENT_RESEARCH_ALLOWED_HOSTS`.



## Phase 5 complete agent

Phase 5 completes the Phase 4 limits: multi-page Dari PDF with embedded
Noto Naskh Arabic (SIL OFL 1.1) and RTL shaping, structured PubMed /
Crossref / Europe PMC source search with DOI/PMID citations, multi-page
Dari RTL static sites with navigation and a non-submitting demo form,
Word headings/tables/RTL and multi-sheet Excel, read-only GitHub
issues/PR/checks, and a no-execution QA compile check. An offline
end-to-end demo lives in `examples/phase5_demo.py`. Control boundaries
are unchanged: no delete/merge/cost tools, publishing only records an
approved intent by default, and the dermatology-education agent cannot
use work tools. Documentation (Dari + English):
[docs/phase-5-complete-agent.md](docs/phase-5-complete-agent.md).

## Phase 6 dashboard and deployment readiness

The service now serves a Dari RTL / English web dashboard at `/` (or
`/dashboard`): agent status, recent tasks, pending approvals with
approve/reject, project-memory metadata and the tool list, all read from
the authenticated API (`/v2/dashboard/status`, `/v2/tasks`,
`/v2/approvals`, `/v2/memory/metadata`). Keys typed into the dashboard
live only in that tab's memory — never localStorage, cookies, or the
URL — under a strict Content-Security-Policy with no external assets.
Deployment readiness ships `docker-compose.yml` (loopback-only,
read-only, dropped capabilities, resource limits, healthcheck),
`.env.example` placeholders, a systemd example, and
[docs/deployment.md](docs/deployment.md). Nothing is published publicly;
hosting and publishing remain the owner's decision. Documentation
(Dari + English): [docs/phase-6-dashboard.md](docs/phase-6-dashboard.md).

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `DERMATOLOGY_AGENT_HOST` | `127.0.0.1` | HTTP bind address |
| `DERMATOLOGY_AGENT_PORT` | `8000` | HTTP port |
| `DERMATOLOGY_AGENT_API_KEY` | unset | Provider API key; required for non-emergency answers |
| `DERMATOLOGY_AGENT_SERVICE_API_KEY` | required | Bearer token for consultation requests (at least 32 characters) |
| `DERMATOLOGY_AGENT_APPROVAL_API_KEY` | required | Separate bearer token for human approval actions (at least 32 characters) |
| `DERMATOLOGY_AGENT_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible API base URL |
| `DERMATOLOGY_AGENT_MODEL` | `gpt-4o-mini` | Chat-completions model name |
| `DERMATOLOGY_AGENT_TIMEOUT_SECONDS` | `20` | Provider request timeout (1–120 seconds) |
| `DERMATOLOGY_AGENT_MAX_REQUEST_BYTES` | `16384` | Maximum HTTP request body size |
| `DERMATOLOGY_AGENT_LOG_LEVEL` | `INFO` | Python logging level |
| `DERMATOLOGY_AGENT_MEMORY_PATH` | `./data/project-memory.sqlite3` | SQLite task and project-memory database; parent directory must be owner-only on POSIX |
| `DERMATOLOGY_AGENT_WORKSPACE_PATH` | `./workspace` | Root directory for approved agent file writes (.md/.txt/.json/.csv only; must not contain the memory database) |
| `DERMATOLOGY_AGENT_MEMORY_ENCRYPTION_KEY` | unset | Optional at-rest encryption key for stored task/memory text (at least 32 characters) |
| `DERMATOLOGY_AGENT_GITHUB_TOKEN` | unset | Optional token for approved GitHub writes; read from environment only, never stored or logged |
| `DERMATOLOGY_AGENT_RESEARCH_ALLOWED_HOSTS` | unset | Optional comma-separated hostname allowlist for research fetches |

Use HTTPS for remote provider endpoints; plain HTTP is accepted only for loopback providers. Keep provider, service, and approval keys in a secret manager or environment injection, never in source control. The server limits request workers and client read time, but it does not terminate TLS or provide rate limiting; terminate HTTPS and apply rate limits at a trusted reverse proxy before exposing it to untrusted networks. Review the provider's data handling terms before sending any task or health information.

## Tests

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
```

The test suite uses fake model providers and an in-process HTTP server; it makes no external network requests.
GitHub Actions runs this suite on Python 3.11 and 3.12 and builds the Docker image.

## Container deployment

Build and run the included container:

```sh
docker build -t dermatology-education-agent .
docker run --rm --read-only --cap-drop=ALL --security-opt=no-new-privileges \
  --pids-limit=64 --memory=256m --cpus=1 \
  -p 127.0.0.1:8000:8000 \
  --mount type=volume,src=dermatology-agent-data,dst=/data \
  --mount type=volume,src=dermatology-agent-workspace,dst=/workspace \
  -e DERMATOLOGY_AGENT_API_KEY \
  -e DERMATOLOGY_AGENT_SERVICE_API_KEY \
  -e DERMATOLOGY_AGENT_APPROVAL_API_KEY \
  dermatology-education-agent
```

Set all three API keys in the deployment platform's secret store. The image initializes `/data` and `/workspace` as owner-only directories for UID 10001, which owns the persistent named volumes on first creation. The container listens on all interfaces inside Docker, so retain both bearer-token controls, terminate HTTPS, and apply rate limits at the ingress or reverse proxy. `/health` can be used for a container health check. The image runs as a non-root user and contains no application dependencies beyond Python. For existing volumes, ensure the mounted directories are owned by UID 10001 and mode `0700`; the SQLite parent directory must not be accessible to other users.
