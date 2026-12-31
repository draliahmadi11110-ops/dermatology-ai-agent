# Release 1.0.0 — نسخهٔ ۱.۰.۰ (2026-12-31)

## دری

ایجنت هوش مصنوعی درماتولوژی و کار پروژه، نسخهٔ کامل ۱.۰.۰.

**چه می‌کند:** آموزش عمومی درماتولوژی با غربال عبارات اضطراری و
سلب مسئولیت بالینی؛ تحقیق علمی از PubMed، Crossref و Europe PMC با
ذکر DOI/PMID؛ ساخت وب‌سایت استاتیک چندصفحه‌ای دری؛ کدنویسی و اصلاح
خطا با پیش‌نمایش تغییرات؛ تولید سند Word، PDF دری چندصفحه‌ای و
Excel چندشیت؛ خواندن وضعیت GitHub و نوشتن فقط با تأیید؛ تست و
بررسی کیفیت؛ داشبورد وب دری برای کنترل از موبایل.

**مرزهای کنترلی:** انتشار عمومی، حذف اطلاعات، هزینه و merge بدون
تأیید صریح انسان انجام نمی‌شود؛ اصلاً ابزار حذف، merge و هزینه وجود
ندارد. کلیدها فقط در محیط/`.env` نگهداری می‌شوند، نه در کد و نه در
چت. ایجنت آموزش درماتولوژی به ابزارهای کاری دسترسی ندارد.

**اجرا:**
```sh
git clone https://github.com/draliahmadi11110-ops/dermatology-ai-agent.git
cd dermatology-ai-agent
cp .env.example .env   # کلیدهای واقعی را در .env بگذارید
set -a; . ./.env; set +a
PYTHONPATH=src python3 -m dermatology_agent
# http://127.0.0.1:8000/
```

**محدودیت صادقانه:** فیلترهای پزشکی و حریم خصوصی heuristic و ناقص‌اند؛
این سیستم برای آموزش، تحقیق و کار پروژه است، نه تصمیم‌گیری بالینی
بدون نظارت پزشک. مجوزدهی per-user وجود ندارد؛ دو کلید مرز دسترسی‌اند.
TLS و rate limiting باید در reverse proxy باشد.

## English

Complete 1.0.0 release: dermatology education service plus a
multi-agent project-work system (research with citations, static-site
building, approval-gated code patching, Word/Dari-PDF/Excel generation,
GitHub read + approval-gated writes, QA, Dari/English dashboard).
102 tests pass on Python 3.11 and 3.12; standard library only.

Control boundaries: no delete, merge, or spending tools; publishing
records an approved intent only by default; secrets live only in the
environment/`.env`. Not for unsupervised clinical decision-making.
See `CHANGELOG.md` for phases 1–6 and `docs/deployment.md` to deploy.
