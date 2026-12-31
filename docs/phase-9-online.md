# فاز ۹ — آنلاین‌کردن داشبورد | Phase 9 online dashboard

## نسخهٔ آنلاین (Netlify)
داشبورد/PWA روی سایت جداگانهٔ Netlify منتشر شد:
https://dermatology-agent-ahmadi.netlify.app

- این نسخه **پوستهٔ داشبورد + API احراز هویت** است: نصب روی موبایل،
  ورود با کلید و نمایش وضعیت خالی با برچسب روشن.
- ایجنت کامل Python (ابزارها، حافظه، وظایف) روی سرور یا کمپیوتر
  اجرا می‌شود؛ در Netlify Function اجرا نمی‌شود.
- کلیدها را مالک در Netlify ← Site configuration ← Environment
  variables می‌گذارد: `DERMATOLOGY_AGENT_SERVICE_API_KEY` و
  `DERMATOLOGY_AGENT_APPROVAL_API_KEY` (هرکدام ۳۲ حرف یا بیشتر،
  متفاوت از هم). کلید را هرگز در چت نفرستید.
- تا وقتی کلیدها تنظیم نشده‌اند، API پاسخ `503 setup_needed` با
  راهنمای دری می‌دهد.

## ایجنت کامل روی Render (رایگان)
`render.yaml` در ریشهٔ مخزن است. در Render: New ← Blueprint ←
اتصال همین مخزن ← گذاشتن کلیدها در داشبورد Render.
سرویس رایگان پس از بی‌کاری می‌خوابد و دیسکش موقت است؛ حافظهٔ
SQLite پس از راه‌اندازی دوباره نمی‌ماند.

## نصب روی موبایل
- اندروید (Chrome): لینک را باز کنید ← دکمهٔ «نصب اپ روی موبایل»
  یا منوی ⋮ ← Install app.
- آیفون (Safari): Share ← Add to Home Screen.
