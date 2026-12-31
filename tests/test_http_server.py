import http.client
import json
import threading
import unittest

from dermatology_agent.config import Settings
from dermatology_agent.http_server import BoundedThreadingHTTPServer, make_handler
from dermatology_agent.safety import DISCLAIMER, EMERGENCY_RESPONSE


class HttpServerTests(unittest.TestCase):
    service_api_key = "test-service-key-" + "x" * 32

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = BoundedThreadingHTTPServer(
            ("127.0.0.1", 0),
            make_handler(
                Settings(
                    host="127.0.0.1",
                    port=0,
                    service_api_key=cls.service_api_key,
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

    def request(
        self,
        method: str,
        path: str,
        body: bytes = b"",
        content_type: str = "application/json",
        authorized: bool = True,
        auth_token: str | None = None,
    ):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        headers = {"Content-Type": content_type} if method == "POST" else {}
        if method == "POST" and authorized:
            headers["Authorization"] = (
                f"Bearer {auth_token or self.service_api_key}"
            )
        connection.request(
            method,
            path,
            body=body,
            headers=headers,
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

    def test_consultation_without_authentication_is_rejected(self) -> None:
        status, payload = self.request(
            "POST",
            "/v1/consultations",
            json.dumps({"question": "I have trouble breathing"}).encode(),
            authorized=False,
        )

        self.assertEqual(status, 401)
        self.assertEqual(payload["error"]["code"], "unauthorized")

    def test_consultation_with_invalid_bearer_token_is_rejected(self) -> None:
        status, payload = self.request(
            "POST",
            "/v1/consultations",
            json.dumps({"question": "What causes dry skin?"}).encode(),
            auth_token="invalid-token",
        )

        self.assertEqual(status, 401)
        self.assertEqual(payload["error"]["code"], "unauthorized")

    def test_logs_exclude_token_question_and_query_string(self) -> None:
        sensitive_question = "Patient PHI marker: test-person-39182"
        sensitive_query = "secret-query-marker"

        with self.assertLogs("dermatology_agent.http_server", level="INFO") as captured:
            self.request(
                "POST",
                "/v1/consultations",
                json.dumps({"question": sensitive_question}).encode(),
            )
            self.request("GET", f"/health?token={sensitive_query}")

        logs = "\n".join(captured.output)
        self.assertNotIn(sensitive_question, logs)
        self.assertNotIn(self.service_api_key, logs)
        self.assertNotIn(sensitive_query, logs)

    def test_oversized_request_is_rejected(self) -> None:
        status, payload = self.request(
            "POST",
            "/v1/consultations",
            json.dumps({"question": "x" * 20_000}).encode(),
        )

        self.assertEqual(status, 413)
        self.assertEqual(payload["error"]["code"], "request_too_large")

    def test_question_over_character_limit_is_rejected(self) -> None:
        status, payload = self.request(
            "POST",
            "/v1/consultations",
            json.dumps({"question": "x" * 4_001}).encode(),
        )

        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "question_too_long")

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

    def test_malformed_json_is_rejected(self) -> None:
        status, payload = self.request(
            "POST",
            "/v1/consultations",
            b"{invalid",
        )

        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "invalid_json")


if __name__ == "__main__":
    unittest.main()
