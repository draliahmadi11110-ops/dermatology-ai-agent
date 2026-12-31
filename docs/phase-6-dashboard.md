# Phase 6 — Dashboard and Deployment Readiness

## دری

داشبورد وب در مسیر `/` یا `/dashboard` همین سرویس ارائه می‌شود: دری
راست‌به‌چپ با دکمهٔ تغییر به انگلیسی، موبایل‌محور، بدون هیچ فایل خارجی.
صفحه به‌خودی‌خود هیچ داده‌ای ندارد؛ وضعیت ایجنت، وظایف اخیر، تأییدهای
در انتظار (با دکمهٔ تأیید/رد)، مشخصات حافظهٔ پروژه و فهرست ابزارها از
API احرازشده خوانده می‌شوند. کلید سرویس و کلید تأیید را در صفحه وارد
می‌کنید؛ کلیدها فقط در حافظهٔ همان برگه می‌مانند و در
localStorage/sessionStorage، کوکی یا نشانی ذخیره نمی‌شوند. همهٔ متن‌های
پویا با `textContent` درج می‌شوند (بدون `innerHTML`) و صفحه با
Content-Security-Policy سخت‌گیرانه و هدرهای امنیتی ارائه می‌شود.

نقطه‌های تازهٔ API (همه با همان کلیدهای Bearer و سقف `limit` بین ۱ تا ۱۰۰):

- `GET /v2/dashboard/status` — شمارش وظایف/تأییدها/حافظه، ایجنت‌ها،
  ابزارها و وضعیت QA (داشبورد تست اجرا نمی‌کند؛ اجرای تست ابزار
  نیازمند تأیید است).
- `GET /v2/tasks?limit=50&project_id=...` — وظایف اخیر.
- `GET /v2/approvals?limit=50` — تأییدهای در انتظار (کلید تأیید).
- `GET /v2/memory/metadata?project_id=default` — فقط مشخصات حافظه،
  بدون متن.

آماده‌سازی استقرار: `docker-compose.yml` (فقط loopback، فایل‌سیستم
فقط‌خواندنی، بدون capability، سقف منابع، healthcheck)، `.env.example`
فقط با نام و placeholder، نمونهٔ systemd در
`deploy/dermatology-agent.service` و راهنمای کامل در
[deployment.md](deployment.md). انتشار عمومی و انتخاب میزبانی همچنان
تصمیم انسانی است؛ این فاز هیچ چیزی را منتشر نمی‌کند.

نقشهٔ راه: فاز ۱ هسته، ۲ چندایجنت، ۳ امنیت، ۴ ابزارهای کاری،
۵ تکمیل ایجنت، ۶ داشبورد و آماده‌سازی استقرار. گام بعدی فقط با تصمیم
مالک: اجرای CI با تأیید او، انتخاب میزبانی و انتشار.

## English

The web dashboard is served by this service at `/` or `/dashboard`:
Dari RTL with an English toggle, mobile-first, no external assets. The
page shell carries no data; agent status, recent tasks, pending
approvals (approve/reject buttons), project-memory metadata and the
tool list are read from the authenticated API. You type the service and
approval keys into the page; they live only in that tab's memory and are
never written to localStorage/sessionStorage, cookies, or the URL. All
dynamic text is inserted with `textContent` (never `innerHTML`), under a
strict Content-Security-Policy and security headers.

New API endpoints (same bearer keys, `limit` bounded to 1–100):

- `GET /v2/dashboard/status` — task/approval/memory counts, agents,
  tools, QA status (the dashboard never runs tests; test execution is
  an approval-gated tool).
- `GET /v2/tasks?limit=50&project_id=...` — recent tasks.
- `GET /v2/approvals?limit=50` — pending approvals (approval key).
- `GET /v2/memory/metadata?project_id=default` — memory metadata only,
  no content.

Deployment readiness: `docker-compose.yml` (loopback-only publish,
read-only filesystem, dropped capabilities, resource limits,
healthcheck), `.env.example` with placeholder names only, a systemd
example in `deploy/dermatology-agent.service`, and the full guide in
[deployment.md](deployment.md). Public deployment and hosting choice
remain a human decision; this phase publishes nothing.

Roadmap: Phase 1 core, 2 multi-agent, 3 security, 4 work tools,
5 complete agent, 6 dashboard + deployment readiness. Next steps need
the owner's decision: approving CI, choosing hosting, publishing.
