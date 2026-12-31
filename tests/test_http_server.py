import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

from dermatology_agent.config import Settings
from dermatology_agent.http_server import make_handler
from dermatology_agent.safety import DISCLAIMER, EMERGENCY_RESPONSE


class HttpServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            make_handler(Settings(host="127.0.0.1", port=0)),
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def request(self, method: str, path: str, body: bytes = b"", content_type: str = "application/json"):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        connection.request(
            method,
            path,
            body=body,
            headers={"Content-Type": content_type} if method == "POST" else {},
        )
        response = connection.getresponse()
        payload = response.read()
        connection.close()
        return response.status, json.loads(payload)

    def test_health_reports_provider_configuration(self) -> None:
        status, payload = self.request("GET", "/health")

        self.assertEqual(status, 200)
        self.assertEqual(payload, {"status": "ok", "model_configured": False})

    def test_emergency_consultation_returns_guidance_without_provider(self) -> None:
        status, payload = self.request(
            "POST",
            "/v1/consultations",
            json.dumps({"question": "I have trouble breathing"}).encode(),
        )

        self.assertEqual(status, 200)
        self.assertEqual(payload["safety_level"], "emergency_guidance")
        self.assertTrue(payload["response"].startswith(EMERGENCY_RESPONSE))
        self.assertTrue(payload["response"].endswith(DISCLAIMER))
        self.assertTrue(payload["request_id"])

    def test_general_consultation_without_provider_returns_service_unavailable(self) -> None:
        status, payload = self.request(
            "POST",
            "/v1/consultations",
            json.dumps({"question": "What causes dry skin?"}).encode(),
        )

        self.assertEqual(status, 503)
        self.assertEqual(payload["error"]["code"], "model_not_configured")

    def test_non_json_request_is_rejected(self) -> None:
        status, payload = self.request(
            "POST",
            "/v1/consultations",
            b'{"question":"rash"}',
            content_type="text/plain",
        )

        self.assertEqual(status, 415)
        self.assertEqual(payload["error"]["code"], "unsupported_media_type")

    def test_non_object_json_is_rejected(self) -> None:
        status, payload = self.request(
            "POST",
            "/v1/consultations",
            b"[]",
        )

        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "invalid_request")


if __name__ == "__main__":
    unittest.main()
