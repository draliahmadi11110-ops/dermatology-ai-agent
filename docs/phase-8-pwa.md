# فاز ۸ — اپ موبایل (PWA) | Phase 8 — Mobile app (PWA)

## به دری

داشبورد ایجنت اکنون یک **اپ موبایل (PWA)** است: روی صفحهٔ موبایل نصب
می‌شود، آیکون خودش را دارد و تمام‌صفحه باز می‌شود؛ بدون فروشگاه اپ.

### نصب روی اندروید (Chrome)
1. نشانی داشبورد را در Chrome باز کنید.
2. اگر دکمهٔ «نصب اپ روی موبایل» در داشبورد دیده شد، همان را بزنید.
3. یا از منوی ⋮ گزینهٔ **Install app** یا **Add to Home screen** را
   انتخاب کنید.

### نصب روی آیفون (Safari)
1. نشانی داشبورد را در Safari باز کنید.
2. دکمهٔ **Share** را بزنید.
3. **Add to Home Screen** را انتخاب کنید.

### نکته‌های مهم
- نصب PWA به **HTTPS** نیاز دارد (به‌جز `localhost` روی همان دستگاه).
  روی سرور، TLS را با reverse proxy فعال کنید؛ راهنما در
  [deployment.md](deployment.md).
- اپ فقط پوستهٔ داشبورد است؛ **سرور ایجنت همچنان لازم است** و بدون
  اتصال به سرور، داده‌ای نشان داده نمی‌شود. صفحهٔ آفلاین به دری همین
  را می‌گوید.
- Service worker فقط پوستهٔ اپ (داشبورد، manifest، آیکون‌ها و صفحهٔ
  آفلاین) را نگه می‌دارد؛ **پاسخ‌های API و دادهٔ احرازشده هرگز
  cache نمی‌شوند** و کلیدها در حافظهٔ همان برگه می‌مانند.

## English

The dashboard is now an installable **PWA**: it installs to the phone
home screen with its own icon and opens full-screen, with no app store.

### Install on Android (Chrome)
1. Open the dashboard URL in Chrome.
2. Tap the in-dashboard **Install app** button when it appears, or
3. Use the ⋮ menu → **Install app** / **Add to Home screen**.

### Install on iPhone (Safari)
1. Open the dashboard URL in Safari.
2. Tap **Share**, then **Add to Home Screen**.

### Important notes
- Installation requires **HTTPS** (except `localhost` on the same
  device). Terminate TLS at a reverse proxy; see
  [deployment.md](deployment.md).
- The app is only the dashboard shell; **the agent backend server is
  still required**, and no data is shown without it. The Dari offline
  page says exactly that.
- The service worker caches the app shell only (dashboard, manifest,
  icons, offline page). **API responses and authenticated data are
  never cached**, and keys stay in tab memory only.
