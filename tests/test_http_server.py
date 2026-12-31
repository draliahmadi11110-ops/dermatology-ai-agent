import http.client
import json
import tempfile
import threading
import unittest
from unittest.mock import patch

from dermatology_agent.config import Settings
from dermatology_agent.http_server import BoundedThreadingHTTPServer, make_handler
from dermatology_agent.safety import DISCLAIMER, EMERGENCY_RESPONSE


class HttpServerTests(unittest.TestCase):
    service_api_key = "test-service-key-" + "x" * 32
    approval_api_key = "test-approval-key-" + "x" * 32

    @classmethod
    def setUpClass(cls) -> None:
        cls.storage = tempfile.TemporaryDirectory()
        cls.server = BoundedThreadingHTTPServer(
            ("127.0.0.1", 0),
            make_handler(
                Settings(
                    host="127.0.0.1",
                    port=0,
                    service_api_key=cls.service_api_key,
                    approval_api_key=cls.approval_api_key,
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
        elif auth_token is not None:
            headers["Authorization"] = f"Bearer {auth_token}"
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

    def test_v2_task_requires_authentication(self) -> None:
        status, payload = self.request(
            "POST",
            "/v2/tasks",
            json.dumps(
                {
                    "kind": "software_engineering",
                    "goal": "Create a proposal.",
                    "privacy_acknowledged": True,
                }
            ).encode(),
            authorized=False,
        )

        self.assertEqual(status, 401)
        self.assertEqual(payload["error"]["code"], "unauthorized")

    def test_v2_task_validates_kind_and_privacy_acknowledgement(self) -> None:
        status, payload = self.request(
            "POST",
            "/v2/tasks",
            json.dumps(
                {
                    "kind": "unknown",
                    "goal": "Create a proposal.",
                    "privacy_acknowledged": True,
                }
            ).encode(),
        )

        self.assertEqual(status, 400)
        self.assertEqual(payload["error"]["code"], "invalid_task")

    def test_v2_task_without_model_returns_service_unavailable(self) -> None:
        status, payload = self.request(
            "POST",
            "/v2/tasks",
            json.dumps(
                {
                    "kind": "research",
                    "goal": "Summarize a topic.",
                    "privacy_acknowledged": True,
                }
            ).encode(),
        )

        self.assertEqual(status, 503)
        self.assertEqual(payload["error"]["code"], "model_not_configured")
        task_id = payload["error"]["task_id"]
        status, task = self.request(
            "GET",
            f"/v2/tasks/{task_id}",
            auth_token=self.service_api_key,
        )
        self.assertEqual(status, 200)
        self.assertEqual(task["status"], "failed")


class FakeHttpProvider:
    def __init__(self, **kwargs) -> None:
        pass

    def complete(self, *, system_prompt: str, question: str) -> str:
        return "A concise, non-diagnostic project proposal."


class MultiAgentHttpTests(unittest.TestCase):
    service_api_key = "test-service-key-" + "y" * 32
    approval_api_key = "test-approval-key-" + "y" * 32

    @classmethod
    def setUpClass(cls) -> None:
        cls.storage = tempfile.TemporaryDirectory()
        settings = Settings(
            service_api_key=cls.service_api_key,
            approval_api_key=cls.approval_api_key,
            api_key="provider-test-key",
            memory_path=f"{cls.storage.name}/data/memory.sqlite3",
            workspace_path=f"{cls.storage.name}/workspace",
        )
        with patch(
            "dermatology_agent.http_server.ChatCompletionsProvider",
            FakeHttpProvider,
        ):
            cls.server = BoundedThreadingHTTPServer(
                ("127.0.0.1", 0),
                make_handler(settings),
            )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)
        cls.storage.cleanup()

    def request(self, method: str, path: str, payload=None, token: str | None = None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        connection.request(method, path, body=body, headers=headers)
        response = connection.getresponse()
        response_body = response.read()
        connection.close()
        return response.status, json.loads(response_body) if response_body else None

    def test_separate_approval_key_gates_file_write_and_replay(self) -> None:
        status, task = self.request(
            "POST",
            "/v2/tasks",
            {
                "kind": "software_engineering",
                "goal": "Draft an implementation proposal.",
                "output_path": "proposal.md",
                "privacy_acknowledged": True,
            },
            self.service_api_key,
        )
        self.assertEqual(status, 202)
        self.assertEqual(task["status"], "waiting_approval")
        approval_id = task["pending_approval_id"]

        status, _ = self.request(
            "GET",
            f"/v2/approvals/{approval_id}",
            token=self.service_api_key,
        )
        self.assertEqual(status, 401)
        status, approval = self.request(
            "GET",
            f"/v2/approvals/{approval_id}",
            token=self.approval_api_key,
        )
        self.assertEqual(status, 200)
        self.assertEqual(approval["tool_name"], "workspace.write_file")
        self.assertEqual(approval["arguments"]["path"], "proposal.md")
        self.assertEqual(
            approval["arguments"]["content"],
            "## software_engineering\nA concise, non-diagnostic project proposal.",
        )

        status, _ = self.request(
            "POST",
            f"/v2/approvals/{approval_id}",
            {"decision": "approved"},
            self.service_api_key,
        )
        self.assertEqual(status, 401)

        status, completed = self.request(
            "POST",
            f"/v2/approvals/{approval_id}",
            {"decision": "approved"},
            self.approval_api_key,
        )
        self.assertEqual(status, 200)
        self.assertEqual(completed["status"], "completed")

        status, _ = self.request(
            "POST",
            f"/v2/approvals/{approval_id}",
            {"decision": "approved"},
            self.approval_api_key,
        )
        self.assertEqual(status, 409)

        status, fetched = self.request(
            "GET",
            f"/v2/tasks/{task['task_id']}",
            token=self.service_api_key,
        )
        self.assertEqual(status, 200)
        self.assertEqual(fetched["status"], "completed")

        status, _ = self.request(
            "DELETE",
            f"/v2/tasks/{task['task_id']}",
            token=self.service_api_key,
        )
        self.assertEqual(status, 204)
        status, _ = self.request(
            "GET",
            f"/v2/tasks/{task['task_id']}",
            token=self.service_api_key,
        )
        self.assertEqual(status, 404)

    def test_project_memory_api_supports_approved_write_and_deletion(self) -> None:
        status, task = self.request(
            "POST",
            "/v2/tasks",
            {
                "kind": "research",
                "goal": "Summarize a general software topic.",
                "remember_result": True,
                "privacy_acknowledged": True,
            },
            self.service_api_key,
        )
        self.assertEqual(status, 202)
        status, completed = self.request(
            "POST",
            f"/v2/approvals/{task['pending_approval_id']}",
            {"decision": "approved"},
            self.approval_api_key,
        )
        self.assertEqual(status, 200)
        self.assertEqual(completed["status"], "completed")

        status, payload = self.request(
            "GET",
            "/v2/memory",
            token=self.service_api_key,
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(payload["items"]), 1)
        memory_id = payload["items"][0]["memory_id"]

        status, _ = self.request(
            "DELETE",
            f"/v2/memory/{memory_id}",
            token=self.service_api_key,
        )
        self.assertEqual(status, 204)
        status, payload = self.request(
            "GET",
            "/v2/memory",
            token=self.service_api_key,
        )
        self.assertEqual(status, 200)
        self.assertEqual(payload["items"], [])


if __name__ == "__main__":
    unittest.main()
