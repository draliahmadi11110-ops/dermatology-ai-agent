"""Phase 8 PWA assets: manifest, icons, service worker, offline page.

Everything is generated with the standard library only; there are no
external assets. The service worker caches the app shell only (dashboard
HTML, manifest, icons, offline page) and never caches API responses or
authenticated data. Keys are never handled by the service worker.
"""

import json
import struct
import zlib
from functools import lru_cache

THEME_COLOR = "#0f2a43"
BACKGROUND_COLOR = "#0f2a43"

MANIFEST = {
    "name": "ایجنت درماتولوژی",
    "short_name": "ایجنت درماتولوژی",
    "description": (
        "داشبورد ایجنت درماتولوژی: وضعیت ایجنت، وظایف، تأییدها و "
        "حافظهٔ پروژه. Dermatology agent dashboard."
    ),
    "lang": "fa-AF",
    "dir": "rtl",
    "display": "standalone",
    "orientation": "portrait",
    "start_url": "/",
    "scope": "/",
    "theme_color": THEME_COLOR,
    "background_color": BACKGROUND_COLOR,
    "icons": [
        {
            "src": "/icons/icon-192.png",
            "sizes": "192x192",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/icons/icon-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "any",
        },
        {
            "src": "/icons/maskable-512.png",
            "sizes": "512x512",
            "type": "image/png",
            "purpose": "maskable",
        },
    ],
}

MANIFEST_JSON = json.dumps(MANIFEST, ensure_ascii=False, indent=2) + "\n"

SERVICE_WORKER_JS = """\
"use strict";
// Phase 8 service worker: cache the app shell ONLY.
// API responses (/v2/...) and authenticated data are never cached,
// and this worker never sees or stores API keys.
const CACHE_NAME = "dermatology-agent-shell-v1";
const SHELL_URLS = [
  "/",
  "/offline",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/maskable-512.png",
  "/icons/apple-touch-icon.png"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(SHELL_URLS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((names) => Promise.all(
        names.filter((name) => name !== CACHE_NAME)
             .map((name) => caches.delete(name))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  // Never cache API or health responses: network only, untouched.
  if (url.pathname.startsWith("/v2/") || url.pathname === "/health") {
    return;
  }
  if (event.request.method !== "GET" || url.origin !== self.location.origin) {
    return;
  }
  if (event.request.mode === "navigate") {
    // Network-first for navigation, offline fallback to the cached shell.
    event.respondWith(
      fetch(event.request)
        .then((response) => {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put("/", copy));
          return response;
        })
        .catch(() => caches.match("/").then(
          (cached) => cached || caches.match("/offline")
        ))
    );
    return;
  }
  if (SHELL_URLS.includes(url.pathname)) {
    event.respondWith(
      caches.match(url.pathname).then(
        (cached) => cached || fetch(event.request)
      )
    );
  }
});
"""

OFFLINE_HTML = """<!DOCTYPE html>
<html lang="fa-AF" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta name="theme-color" content="#0f2a43">
<title>آفلاین | ایجنت درماتولوژی</title>
<style>
body{margin:0;font-family:system-ui,"Noto Naskh Arabic",Tahoma,sans-serif;
background:linear-gradient(160deg,#0f2a43,#123a52);color:#fff;min-height:100vh;
display:grid;place-items:center;padding:1rem;box-sizing:border-box}
main{max-width:32rem;text-align:center}
a{color:#7fd4dc}
</style>
</head>
<body>
<main>
<h1>اتصال اینترنت نیست</h1>
<p>ایجنت درماتولوژی برای کار به سرور نیاز دارد. وقتی اتصال برگشت،
صفحه را تازه کنید.</p>
<p dir="ltr">You are offline. The dermatology agent needs its server;
reload when the connection returns.</p>
<p><a href="/">بازگشت به داشبورد</a></p>
</main>
</body>
</html>
"""


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    chunk = kind + data
    return (
        struct.pack(">I", len(data))
        + chunk
        + struct.pack(">I", zlib.crc32(chunk) & 0xFFFFFFFF)
    )


@lru_cache(maxsize=8)
def icon_png(size: int, maskable: bool = False) -> bytes:
    """Draw the app icon: teal disc with a white medical cross on navy.

    Pure standard library (zlib/struct PNG writer). Maskable icons keep
    the mark inside the central safe zone.
    """
    navy = (15, 42, 67)
    navy_light = (18, 58, 82)
    teal = (14, 124, 134)
    white = (255, 255, 255)
    gold = (242, 193, 78)
    center = size / 2
    disc_radius = size * (0.30 if maskable else 0.38)
    cross_half = disc_radius * 0.52
    cross_arm = disc_radius * 0.20
    dot_radius = size * 0.035
    dot_x = center + disc_radius * 0.72
    dot_y = center - disc_radius * 0.72

    rows = []
    for y in range(size):
        row = bytearray(b"\x00")  # filter type: none
        blend = y / max(size - 1, 1)
        bg = tuple(
            round(navy[i] + (navy_light[i] - navy[i]) * blend) for i in range(3)
        )
        for x in range(size):
            dx = x + 0.5 - center
            dy = y + 0.5 - center
            if dx * dx + dy * dy <= disc_radius * disc_radius:
                in_cross = (abs(dx) <= cross_arm and abs(dy) <= cross_half) or (
                    abs(dy) <= cross_arm and abs(dx) <= cross_half
                )
                pixel = white if in_cross else teal
            elif (x + 0.5 - dot_x) ** 2 + (y + 0.5 - dot_y) ** 2 <= (
                dot_radius * dot_radius
            ):
                pixel = gold
            else:
                pixel = bg
            row.extend(pixel)
        rows.append(bytes(row))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
        + _png_chunk(b"IEND", b"")
    )


ICON_ROUTES = {
    "/icons/icon-192.png": (192, False),
    "/icons/icon-512.png": (512, False),
    "/icons/maskable-512.png": (512, True),
    "/icons/apple-touch-icon.png": (180, False),
}
