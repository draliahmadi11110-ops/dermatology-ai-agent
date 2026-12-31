import http.client
import json
import struct
import tempfile
import threading
import unittest

from dermatology_agent.config import Settings
from dermatology_agent.dashboard import DASHBOARD_HTML
from dermatology_agent.http_server import BoundedThreadingHTTPServer, make_handler
from dermatology_agent.pwa import MANIFEST, SERVICE_WORKER_JS, icon_png


class PwaTests(unittest.TestCase):
    service_key = "service-key-for-pwa-tests-0123456789abcdef"
    approval_key = "approval-key-for-pwa-tests-0123456789abcde"

    @classmethod
    def setUpClass(cls) -> None:
        cls.storage = tempfile.TemporaryDirectory()
        cls.server = BoundedThreadingHTTPServer(
            ("127.0.0.1", 0),
            make_handler(
                Settings(
                    host="127.0.0.1",
                    port=0,
                    service_api_key=cls.service_key,
                    approval_api_key=cls.approval_key,
                    memory_path=f"{cls.storage.name}/memory.sqlite3",
                    workspace_path=f"{cls.storage.name}/workspace",
                )
            ),
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.storage.cleanup()

    def request(self, path):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        connection.request("GET", path)
        response = connection.getresponse()
        data = response.read()
        result = response.status, dict(response.getheaders()), data
        connection.close()
        return result

    def test_manifest_fields(self):
        self.assertEqual(MANIFEST["name"], "ایجنت درماتولوژی")
        self.assertEqual(MANIFEST["short_name"], "ایجنت درماتولوژی")
        self.assertEqual(MANIFEST["lang"], "fa-AF")
        self.assertEqual(MANIFEST["dir"], "rtl")
        self.assertEqual(MANIFEST["display"], "standalone")
        self.assertEqual(MANIFEST["start_url"], "/")
        self.assertEqual(MANIFEST["scope"], "/")
        purposes = {icon["purpose"] for icon in MANIFEST["icons"]}
        self.assertEqual(purposes, {"any", "maskable"})
        sizes = {icon["sizes"] for icon in MANIFEST["icons"]}
        self.assertIn("192x192", sizes)
        self.assertIn("512x512", sizes)

    def test_manifest_route(self):
        status, headers, body = self.request("/manifest.webmanifest")
        self.assertEqual(status, 200)
        self.assertIn("application/manifest+json", headers["Content-Type"])
        self.assertEqual(json.loads(body.decode("utf-8"))["name"], "ایجنت درماتولوژی")

    def test_icons_are_valid_pngs_with_dimensions(self):
        for path, size in (
            ("/icons/icon-192.png", 192),
            ("/icons/icon-512.png", 512),
            ("/icons/maskable-512.png", 512),
            ("/icons/apple-touch-icon.png", 180),
        ):
            status, headers, body = self.request(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(headers["Content-Type"], "image/png")
            self.assertTrue(body.startswith(b"\x89PNG\r\n\x1a\n"), path)
            width, height = struct.unpack(">II", body[16:24])
            self.assertEqual((width, height), (size, size), path)
        # Generated deterministically, maskable differs from regular.
        self.assertEqual(icon_png(192), icon_png(192))
        self.assertNotEqual(icon_png(512), icon_png(512, maskable=True))

    def test_service_worker_caches_shell_only_never_api(self):
        status, headers, body = self.request("/sw.js")
        self.assertEqual(status, 200)
        self.assertIn("javascript", headers["Content-Type"])
        self.assertEqual(headers["Cache-Control"], "no-cache")
        self.assertEqual(headers["Service-Worker-Allowed"], "/")
        script = body.decode()
        self.assertEqual(script, SERVICE_WORKER_JS)
        for shell in ("/offline", "/manifest.webmanifest", "/icons/icon-192.png"):
            self.assertIn(shell, script)
        # API paths are explicitly excluded from caching.
        self.assertIn('url.pathname.startsWith("/v2/")', script)
        self.assertIn('"/health"', script)
        self.assertNotIn("Authorization", script)
        self.assertNotIn("localStorage", script)
        # No API URL is in the precache list.
        shell_block = script.split("SHELL_URLS")[1].split("];")[0]
        self.assertNotIn("/v2/", shell_block)

    def test_offline_page_is_dari(self):
        status, headers, body = self.request("/offline")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        text = body.decode()
        self.assertIn('dir="rtl"', text)
        self.assertIn("اتصال اینترنت نیست", text)

    def test_dashboard_references_pwa_and_install_flow(self):
        status, headers, body = self.request("/")
        self.assertEqual(status, 200)
        text = body.decode()
        self.assertIn('<link rel="manifest" href="/manifest.webmanifest">', text)
        self.assertIn('name="theme-color"', text)
        self.assertIn('rel="apple-touch-icon"', text)
        self.assertIn("beforeinstallprompt", text)
        self.assertIn('navigator.serviceWorker.register("/sw.js")', text)
        self.assertIn("Add to Home Screen", text)
        csp = headers["Content-Security-Policy"]
        self.assertIn("manifest-src 'self'", csp)
        self.assertIn("worker-src 'self'", csp)
        self.assertIn("img-src 'self'", csp)
        self.assertIn("default-src 'none'", csp)
        # Install button starts hidden; keys still never persisted.
        self.assertIn('id="install" type="button" hidden', text)
        self.assertNotIn("localStorage.setItem", DASHBOARD_HTML)


if __name__ == "__main__":
    unittest.main()
