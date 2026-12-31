# Phase 4 — Autonomous work tools / ابزارهای کاری خودمختار

## خلاصه به دری

در فاز ۴ ایجنت می‌تواند کارهای واقعی انجام دهد، اما مرز کنترل انسانی حفظ شده است:

- **تحقیق و جست‌وجوی منابع** (`research.fetch`): فقط HTTPS، با حفاظت SSRF
  (آدرس‌های خصوصی/localhost، redirect به آدرس خصوصی، پورت‌های غیر ۴۴۳ و
  URL دارای رمز رد می‌شوند)، سقف حجم و زمان، و خروجی به‌صورت citation با
  برچسب «محتوای خارجی غیرقابل‌اعتماد». بدون کلید API.
- **ساخت وب‌سایت/اپ** (`site.build`): فقط با تأیید انسان، فقط داخل
  `generated-sites/`، فقط فایل استاتیک HTML/CSS و یک اسکریپت ثابتِ
  بازبینی‌شده؛ کد سرور و فایل CI ساخته نمی‌شود و متن کاربر escape می‌شود.
- **کدنویسی و اصلاح خطا** (`code.preview_patch` / `code.patch`): پیش‌نمایش
  diff بدون تأیید؛ اعمال patch فقط با تأیید، فقط داخل workspace، بدون
  `.github`، فایل‌های مخفی و فایل‌های secret.
- **تولید سند** (`document.generate`): فایل Word ‏(.docx)، Excel ‏(.xlsx) و
  PDF با کتابخانهٔ استاندارد پایتون، فقط با تأیید و فقط داخل `outputs/`.
  محدودیت صادقانه: PDF فعلی فونت WinAnsi دارد و متن دری/عربی در آن درست
  نمایش داده نمی‌شود؛ برای متن دری از Word استفاده کنید.
- **مدیریت GitHub** (`github.status` / `github.write`): وضعیت repo/PR/issue
  خواندنی است؛ ساخت issue/PR/comment فقط با تأیید و با توکنی که فقط از
  متغیر محیطی خوانده می‌شود و هرگز ذخیره یا log نمی‌شود. ابزار merge وجود ندارد.
- **تست و QA** (`qa.run_tests`): فقط فرمان‌های ثابت unittest/pytest، بدون
  shell آزاد، با timeout و محیط پاک از توکن‌ها؛ اجرا با تأیید انسان است.
- **انتشار** (`publish.request`): بدون تأیید صریح رد می‌شود. در حالت پیش‌فرض
  هیچ adapter انتشاری تنظیم نشده، پس حتی پس از تأیید فقط قصد انتشار ثبت
  می‌شود و چیزی عمومی نمی‌شود؛ انتشار واقعی با اپراتور است.
- **حذف، هزینه و دسترسی حساس**: ابزار حذف وجود ندارد؛ هیچ ابزاری پول خرج
  نمی‌کند؛ ایجنت آموزش درماتولوژی به هیچ‌یک از این ابزارها دسترسی ندارد
  (جداسازی ایمنی پزشکی حفظ شده است).

## English summary

Phase 4 registers real work tools in the existing per-agent, approval-gated
tool registry. Read-only tools (`research.fetch`, `github.status`,
`code.preview_patch`) run without approval under SSRF/path guards; every
write, GitHub write, test execution, and publish intent requires the existing
single-use human approval bound to the exact arguments.

| Capability | Tool | Approval | Boundary |
| --- | --- | --- | --- |
| Research / source search | `research.fetch` | No (read-only) | HTTPS only, public IPs only, pinned-IP TLS, redirect re-validation, 512 KB / 10 s caps, optional host allowlist, untrusted-content labelling, no API keys |
| Website/app builder | `site.build` | Yes | `generated-sites/` only, static HTML/CSS + fixed reviewed JS, escaped content, no server code, no CI files |
| Coding / bug fixes | `code.preview_patch`, `code.patch` | Preview no, apply yes | Workspace only, exact-once find, diff preview, no `.github`/hidden/secret paths |
| Word/PDF/Excel | `document.generate` | Yes | `outputs/` only, stdlib-only writers; PDF is WinAnsi (no Dari/Arabic glyphs — use Word for Dari) |
| GitHub management | `github.status`, `github.write` | Status no, writes yes | Token from environment only, never stored/logged; issue/PR/comment only; **no merge tool** |
| QA / testing | `qa.run_tests` | Yes | Fixed unittest/pytest commands, no shell, scrubbed environment, timeout |
| Publishing | `publish.request` | Yes | Refused without approval; default adapter publishes nothing externally |
| Deletion / spending | — | — | **No delete tool, no payment/cost tool exists** |

Configuration (environment only, never commit values):

- `DERMATOLOGY_AGENT_GITHUB_TOKEN` — optional; needed only for approved
  GitHub writes. Must differ from every API key.
- `DERMATOLOGY_AGENT_RESEARCH_ALLOWED_HOSTS` — optional comma-separated
  hostname allowlist restricting research fetches to those hosts/subdomains.

Reconciliation with the Phase 3 file-write restriction: the generic
`workspace.write_file` tool remains limited to `.md/.txt/.json/.csv`. Phase 4
does not widen it; instead, dedicated tools write richer file types only into
their own fenced directories (`generated-sites/`, `outputs/`) or patch
existing workspace code under stricter path rules, all approval-gated.

Roadmap status: Phase 1 core agent, Phase 2 multi-agent, Phase 3 security
fixes, and now Phase 4 autonomous work tools are each on their own unmerged
branch/PR stack. CI still requires the repository owner's **Approve and run**
in GitHub Actions (runs show `action_required`; the workflow never started).
The system remains an education/research tool, not for unsupervised clinical
decision-making.
