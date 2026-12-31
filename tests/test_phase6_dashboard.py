import http.client
import json
import re
import tempfile
import threading
import unittest
import uuid
from pathlib import Path

from dermatology_agent.config import Settings
from dermatology_agent.dashboard import DASHBOARD_HTML
from dermatology_agent.http_server import BoundedThreadingHTTPServer, make_handler
from dermatology_agent.multiagent.contracts import PlanStep, TaskKind, TaskPlan, TaskRequest
from dermatology_agent.multiagent.memory import ProjectStore

ROOT = Path(__file__).resolve().parents[1]


class DashboardTests(unittest.TestCase):
    service_key = "service-key-for-dashboard-tests-0123456789"
    approval_key = "approval-key-for-dashboard-tests-012345678"

    @classmethod
    def setUpClass(cls) -> None:
        cls.storage = tempfile.TemporaryDirectory()
        cls.memory_path = f"{cls.storage.name}/memory.sqlite3"
        store = ProjectStore(cls.memory_path)
        task_id = str(uuid.uuid4())
        plan = TaskPlan(
            task_id,
            TaskKind.DOCUMENT_GENERATION,
            (PlanStep(0, "document_generation", "Draft."),),
        )
        store.create_task(
            task_id,
            TaskRequest(
                kind=TaskKind.DOCUMENT_GENERATION,
                goal="Draft <script>alert(1)</script> overview",
                privacy_acknowledged=True,
            ),
            plan,
        )
        cls.approval_id = str(uuid.uuid4())
        store.create_approval(
            cls.approval_id,
            task_id,
            0,
            "workspace.write_file",
            "workspace_writer",
            {"path": "note.md", "content": "hello"},
        )
        store.add_memory(str(uuid.uuid4()), task_id, "remembered fact")
        cls.task_id = task_id
        cls.server = BoundedThreadingHTTPServer(
            ("127.0.0.1", 0),
            make_handler(
                Settings(
                    host="127.0.0.1",
                    port=0,
                    service_api_key=cls.service_key,
                    approval_api_key=cls.approval_key,
                    memory_path=cls.memory_path,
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

    def request(self, method, path, token=None, body=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        payload = None
        if body is not None:
            payload = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        data = response.read()
        result = response.status, dict(response.getheaders()), data
        connection.close()
        return result

    def test_dashboard_shell_has_security_headers_and_no_data(self):
        for path in ("/", "/dashboard"):
            status, headers, body = self.request("GET", path)
            self.assertEqual(status, 200)
            self.assertIn("text/html", headers["Content-Type"])
            csp = headers["Content-Security-Policy"]
            self.assertIn("default-src 'none'", csp)
            self.assertIn("connect-src 'self'", csp)
            self.assertIn("frame-ancestors 'none'", csp)
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(headers["X-Frame-Options"], "DENY")
            self.assertEqual(headers["Cache-Control"], "no-store")
            text = body.decode()
            self.assertIn('dir="rtl"', text)
            self.assertNotIn(self.service_key, text)
            self.assertNotIn("remembered fact", text)

    def test_dashboard_never_persists_tokens_or_uses_innerhtml(self):
        self.assertNotIn("localStorage.setItem", DASHBOARD_HTML)
        self.assertNotIn("sessionStorage.setItem", DASHBOARD_HTML)
        self.assertNotIn("document.cookie", DASHBOARD_HTML)
        self.assertNotIn("innerHTML", DASHBOARD_HTML)
        self.assertNotIn("http://", DASHBOARD_HTML)
        self.assertNotIn("https://", DASHBOARD_HTML)
        self.assertIn("textContent", DASHBOARD_HTML)

    def test_dashboard_apis_require_auth(self):
        for path in (
            "/v2/dashboard/status",
            "/v2/tasks",
            "/v2/memory/metadata",
            "/v2/approvals",
        ):
            status, _, _ = self.request("GET", path)
            self.assertEqual(status, 401, path)
        # Service key must not unlock the approval list and vice versa.
        status, _, _ = self.request("GET", "/v2/approvals", token=self.service_key)
        self.assertEqual(status, 401)
        status, _, _ = self.request(
            "GET", "/v2/dashboard/status", token=self.approval_key
        )
        self.assertEqual(status, 401)

    def test_status_tasks_memory_metadata(self):
        status, _, body = self.request(
            "GET", "/v2/dashboard/status", token=self.service_key
        )
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertGreaterEqual(payload["counts"]["pending_approvals"], 0)
        self.assertEqual(payload["counts"]["memory_items"], 1)
        self.assertEqual(payload["qa"]["status"], "not_run_in_service")
        tool_names = {tool["name"] for tool in payload["tools"]}
        self.assertIn("research.fetch", tool_names)
        self.assertIn("publish.request", tool_names)

        status, _, body = self.request("GET", "/v2/tasks?limit=10", token=self.service_key)
        self.assertEqual(status, 200)
        items = json.loads(body)["items"]
        self.assertEqual(items[0]["task_id"], self.task_id)
        self.assertIn("goal_preview", items[0])

        status, _, body = self.request(
            "GET", "/v2/memory/metadata?project_id=default", token=self.service_key
        )
        self.assertEqual(status, 200)
        items = json.loads(body)["items"]
        self.assertEqual(len(items), 1)
        self.assertNotIn("content", items[0])
        self.assertNotIn(b"remembered fact", body)

    def test_limit_bounds(self):
        for path in ("/v2/tasks?limit=0", "/v2/tasks?limit=101", "/v2/tasks?limit=x"):
            status, _, _ = self.request("GET", path, token=self.service_key)
            self.assertEqual(status, 400, path)

    def test_approval_list_and_reject_flow(self):
        store = ProjectStore(self.memory_path)
        approval_id = str(uuid.uuid4())
        store.create_approval(
            approval_id, self.task_id, 0, "workspace.write_file",
            "workspace_writer", {"path": "note2.md", "content": "hi"},
        )
        status, _, body = self.request(
            "GET", "/v2/approvals?limit=10", token=self.approval_key
        )
        self.assertEqual(status, 200)
        items = json.loads(body)["items"]
        self.assertIn(approval_id, [item["approval_id"] for item in items])
        self.assertEqual(items[0]["tool_name"], "workspace.write_file")

        status, _, _ = self.request(
            "POST",
            f"/v2/approvals/{approval_id}",
            token=self.approval_key,
            body={"decision": "rejected"},
        )
        self.assertEqual(status, 200)
        status, _, body = self.request("GET", "/v2/approvals", token=self.approval_key)
        remaining = [item["approval_id"] for item in json.loads(body)["items"]]
        self.assertNotIn(approval_id, remaining)

    def test_deployment_files_have_no_secrets(self):
        compose = (ROOT / "docker-compose.yml").read_text()
        self.assertIn("127.0.0.1:8000:8000", compose)
        self.assertIn("read_only: true", compose)
        self.assertIn("cap_drop:", compose)
        self.assertIn("no-new-privileges:true", compose)
        self.assertIn("healthcheck:", compose)
        env_example = (ROOT / ".env.example").read_text()
        for line in env_example.splitlines():
            if "=" in line and not line.startswith("#"):
                value = line.split("=", 1)[1]
                if "KEY" in line or "TOKEN" in line:
                    self.assertTrue(
                        value == "" or value.startswith("replace-with"),
                        line,
                    )
        secret_pattern = re.compile(
            r"ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}"
        )
        for name in ("docker-compose.yml", ".env.example",
                     "deploy/dermatology-agent.service", "docs/deployment.md"):
            self.assertIsNone(secret_pattern.search((ROOT / name).read_text()), name)
        unit = (ROOT / "deploy" / "dermatology-agent.service").read_text()
        self.assertIn("NoNewPrivileges=true", unit)
        self.assertIn("EnvironmentFile=", unit)


if __name__ == "__main__":
    unittest.main()
