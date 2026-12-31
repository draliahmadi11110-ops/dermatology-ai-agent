# Phase 5 — Complete Agent / ایجنت کامل

## دری

فاز ۵ محدودیت‌های صادقانهٔ فاز ۴ را کامل می‌کند، بدون merge کردن PRهای قبلی
و بدون انتشار عمومی:

- **PDF دری چندصفحه‌ای**: فونت Noto Naskh Arabic (مجوز SIL OFL 1.1) داخل
  کد جاسازی شده، حروف دری با نقشه‌های GSUB خود فونت شکل می‌گیرند، متن
  راست‌به‌چپ چیده می‌شود و با ToUnicode به متن اصلی قابل استخراج است.
  بخش‌های لاتین با Helvetica نوشته می‌شوند. محدودیت: bidi در سطح
  run است (نه UAX #9 کامل) و لیگچرهای خاص فراتر از اتصال حروف پشتیبانی
  نمی‌شوند.
- **تحقیق علمی ساخت‌یافته**: آداپترهای بدون کلید PubMed، Crossref و
  Europe PMC از طریق `research.fetch` با `source` و `limit`؛ خروجی شامل
  عنوان، نویسندگان، سال، مجله، DOI و PMID است و با برچسب «محتوای خارجی
  غیرقابل‌اعتماد» برمی‌گردد. همهٔ درخواست‌ها از همان حفاظت SSRF فاز ۴
  می‌گذرند.
- **وب‌سایت چندصفحه‌ای**: `site.build` با `pages`، زبان `fa`/`ps` با
  چیدمان RTL، ناوبری بین صفحه‌ها و فرم نمایشی غیرارسالی (`contact_form`).
  فقط داخل `generated-sites/`، بدون کد سرور و فایل CI، با تأیید انسان.
- **سندها**: Word با عنوان‌بندی، جدول و RTL دری (`sections`)؛ Excel
  چندصفحه‌ای (sheet) با سربرگ پررنگ و ثابت، پهنای ستون و نمای راست‌به‌چپ
  برای شیت‌های دری (`sheets`).
- **GitHub خواندنی**: `github.read` برای issueها، جزئیات PR و وضعیت
  checkها. نوشتن همچنان با تأیید است و ابزار merge وجود ندارد.
- **QA**: `qa.compile` بررسی کامپایل فایل‌های Python بدون اجرا و بدون
  shell؛ `qa.run_tests` مانند فاز ۴.
- **دمو سرتاسری**: `examples/phase5_demo.py` — منبع علمی ← سندهای دری
  Word/PDF/Excel ← سایت چندصفحه‌ای ← QA ← انتشار بدون تأیید رد می‌شود و
  پس از تأیید فقط ثبت می‌شود، منتشر نمی‌شود.

مرزهای کنترلی بدون تغییر: ابزار حذف، هزینه و merge وجود ندارد؛ انتشار
عمومی خودکار نیست؛ توکن‌ها فقط از محیط خوانده می‌شوند؛ ایجنت آموزش
درماتولوژی به هیچ‌کدام از ابزارهای کاری دسترسی ندارد. سیستم برای آموزش،
تحقیق و کار پروژه است، نه تصمیم بالینی بدون نظارت پزشک.

## English

Phase 5 completes the honest Phase 4 limits, without merging earlier PRs
and without publishing anything publicly:

- **Multi-page Dari PDF**: embedded Noto Naskh Arabic (SIL OFL 1.1),
  shaped with the font's own GSUB fina/init/medi maps, RTL layout, and a
  ToUnicode map so text extracts as the logical original. Latin runs use
  Helvetica. Limit: run-level bidi (not full UAX #9); ligatures beyond
  letter joining are not supported.
- **Structured scientific search**: keyless PubMed, Crossref and Europe
  PMC adapters via `research.fetch` with `source`/`limit`, returning
  title, authors, year, journal, DOI and PMID, labelled untrusted.
  All requests pass the Phase 4 SSRF protections.
- **Multi-page sites**: `site.build` with `pages`, `fa`/`ps` RTL layout,
  navigation, and a non-submitting demo form (`contact_form`).
  `generated-sites/` only, no server code or CI files, approval-gated.
- **Documents**: Word headings/tables/Dari RTL (`sections`); multi-sheet
  Excel with bold frozen headers, column widths and RTL sheet view
  (`sheets`).
- **GitHub reads**: `github.read` for issues, PR detail and check runs.
  Writes stay approval-gated; there is no merge tool.
- **QA**: `qa.compile` compile-checks Python files without executing
  them and without a shell; `qa.run_tests` as in Phase 4.
- **End-to-end demo**: `examples/phase5_demo.py` — citation → Dari
  Word/PDF/Excel → multi-page site → QA → publish refused without
  approval, recorded (not published) after approval.

Control boundaries unchanged: no delete, cost or merge tools; no
automatic public publishing; tokens only from the environment; the
dermatology-education agent cannot use any work tool. The system is for
education, research and project work, not unsupervised clinical decisions.

## Roadmap / نقشهٔ راه

- Phase 1 — Core agent / هستهٔ ایجنت (PR #1, unmerged)
- Phase 2 — Multi-agent / چندایجنتی (PR #2, unmerged)
- Phase 3 — Security & privacy / امنیت و حریم خصوصی (PR #4, unmerged)
- Phase 4 — Autonomous work tools / ابزارهای کاری خودمختار (PR #5, unmerged)
- Phase 5 — Complete agent / ایجنت کامل (this branch, unmerged)
- Next, only with Dr's approval: CI approval in GitHub Actions, merge
  decisions for the PR stack, and any real publishing adapter.
