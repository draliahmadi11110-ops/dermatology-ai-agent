import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from dermatology_agent.multiagent.contracts import ToolCall
from dermatology_agent.multiagent.memory import ProjectStore
from dermatology_agent.multiagent.tools import (
    ApprovalRequired,
    ToolPermissionError,
    ToolRegistry,
    register_project_tools,
)
from dermatology_agent.multiagent.work_tools import (
    build_docx,
    build_pdf,
    build_xlsx,
    register_work_tools,
    validate_public_https_url,
)

PUBLIC = lambda host: ["93.184.216.34"]  # noqa: E731 - example.com public IP


class Phase4WorkToolsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = ProjectStore(self.root / "memory.sqlite3")
        self.store.create_task.__self__  # keep linters quiet about fixture use
        self.workspace = self.root / "ws"
        self.registry = ToolRegistry(self.store)
        register_project_tools(self.registry, store=self.store, workspace=self.workspace)
        self.fetched: list[str] = []
        self.github_calls: list[tuple] = []

        def fetcher(url: str):
            self.fetched.append(url)
            if "duckduckgo" in url:
                body = (
                    '<a href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fpaper">'
                    "A Paper</a>"
                ).encode()
                return 200, {"content-type": "text/html"}, body
            if url.endswith("/redirect-private"):
                return 302, {"location": "https://127.0.0.1/admin"}, b""
            body = b"<html><head><title>Example Paper</title></head><body>Findings here.</body></html>"
            return 200, {"content-type": "text/html"}, body

        def github_client(method, path, payload):
            self.github_calls.append((method, path, payload))
            if path.endswith("/pulls?state=open&per_page=20"):
                return [{"number": 1, "title": "PR one", "html_url": "https://github.com/o/r/pull/1"}]
            if path.endswith("/issues?state=open&per_page=20"):
                return [{"number": 3, "title": "Issue", "html_url": "https://github.com/o/r/issues/3"}]
            if method == "GET":
                return {"full_name": "o/r", "default_branch": "main", "private": False}
            return {"number": 9, "html_url": "https://github.com/o/r/issues/9"}

        register_work_tools(
            self.registry,
            workspace=self.workspace,
            fetcher=fetcher,
            resolver=PUBLIC,
            github_client=github_client,
        )
        # Minimal task row so approvals satisfy the foreign key.
        from dermatology_agent.multiagent.agents import PlanningAgent
        from dermatology_agent.multiagent.contracts import TaskKind, TaskRequest

        request = TaskRequest(
            kind=TaskKind.RESEARCH, goal="test", privacy_acknowledged=True
        )
        plan = PlanningAgent().create_plan("task-1", TaskKind.RESEARCH)
        self.store.create_task("task-1", request, plan)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def invoke(self, agent, name, arguments, approval_id=None):
        return self.registry.invoke(
            task_id="task-1", agent_id=agent,
            call=ToolCall(name, arguments), approval_id=approval_id,
        )

    def approve_and_invoke(self, agent, name, arguments):
        approval_id = self.registry.request_approval(
            task_id="task-1", step_index=0, agent_id=agent,
            call=ToolCall(name, arguments),
        )
        self.store.decide_approval(approval_id, "approved")
        return self.invoke(agent, name, arguments, approval_id)

    # --- research / SSRF ---
    def test_research_fetch_returns_labelled_citation(self):
        result = self.invoke("research", "research.fetch", {"url": "https://example.com/paper"})
        citation = result["citations"][0]
        self.assertEqual(citation["title"], "Example Paper")
        self.assertEqual(citation["trust"], "untrusted_external_content")

    def test_research_search_returns_citations(self):
        result = self.invoke("web_researcher", "research.fetch", {"query": "keloid treatment"})
        self.assertEqual(result["citations"][0]["url"], "https://example.com/paper")

    def test_ssrf_blocks_private_http_and_credentials(self):
        for url in (
            "http://example.com/",
            "https://127.0.0.1/admin",
            "https://10.0.0.5/",
            "https://user:pass@example.com/",
            "https://example.com:8443/",
            "https://localhost/",
        ):
            with self.assertRaises(ValueError, msg=url):
                validate_public_https_url(url, resolver=PUBLIC)

    def test_ssrf_blocks_dns_to_private_and_redirect_to_private(self):
        with self.assertRaises(ValueError):
            validate_public_https_url(
                "https://evil.example/", resolver=lambda host: ["192.168.1.1"]
            )
        with self.assertRaises(ValueError):
            self.invoke(
                "research", "research.fetch",
                {"url": "https://example.com/redirect-private"},
            )

    def test_dermatology_agent_cannot_use_work_tools(self):
        with self.assertRaises(ToolPermissionError):
            self.invoke("dermatology_education", "research.fetch",
                        {"url": "https://example.com/"})

    # --- site builder ---
    def test_site_build_requires_approval_and_escapes_html(self):
        arguments = {
            "site_name": "demo-site",
            "title": "<script>alert(1)</script>",
            "sections": [{"heading": "About", "body": "Hello <b>world</b>"}],
        }
        with self.assertRaises(ApprovalRequired):
            self.invoke("site_builder", "site.build", arguments)
        result = self.approve_and_invoke("site_builder", "site.build", arguments)
        self.assertFalse(result["published"])
        index = (self.workspace / "generated-sites/demo-site/index.html").read_text()
        self.assertNotIn("<script>alert(1)</script>", index)
        self.assertIn("&lt;script&gt;", index)

    def test_site_build_rejects_bad_slug(self):
        with self.assertRaises(ValueError):
            self.registry.request_approval(
                task_id="task-1", step_index=0, agent_id="site_builder",
                call=ToolCall("site.build", {
                    "site_name": "../escape", "title": "x",
                    "sections": [{"heading": "h", "body": "b"}],
                }),
            )

    # --- code patch ---
    def test_code_patch_preview_then_approved_apply(self):
        target = self.workspace / "app.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x = 1\n")
        arguments = {"path": "app.py", "find": "x = 1", "replace": "x = 2"}
        preview = self.invoke("code_editor", "code.preview_patch", arguments)
        self.assertFalse(preview["applied"])
        self.assertIn("-x = 1", preview["diff"])
        self.assertEqual(target.read_text(), "x = 1\n")
        with self.assertRaises(ApprovalRequired):
            self.invoke("code_editor", "code.patch", arguments)
        self.approve_and_invoke("code_editor", "code.patch", arguments)
        self.assertEqual(target.read_text(), "x = 2\n")

    def test_code_patch_blocks_traversal_ci_and_secrets(self):
        for path in ("../outside.py", ".github/workflows/ci.yml", ".env",
                     "config-secret.py", "key.pem"):
            with self.assertRaises(ValueError, msg=path):
                self.invoke("code_editor", "code.preview_patch",
                            {"path": path, "find": "", "replace": "x", "create": True})

    def test_code_patch_requires_unique_find(self):
        target = self.workspace / "dup.py"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("a\na\n")
        with self.assertRaises(ValueError):
            self.invoke("code_editor", "code.preview_patch",
                        {"path": "dup.py", "find": "a", "replace": "b"})

    # --- documents ---
    def test_document_builders_produce_valid_files(self):
        docx = build_docx("Title", ["Hello"])
        with zipfile.ZipFile(__import__("io").BytesIO(docx)) as archive:
            ElementTree.fromstring(archive.read("word/document.xml"))
        xlsx = build_xlsx([["name", "count"], ["keloid", 3]])
        with zipfile.ZipFile(__import__("io").BytesIO(xlsx)) as archive:
            sheet = archive.read("xl/worksheets/sheet1.xml").decode()
            ElementTree.fromstring(sheet)
            self.assertIn("keloid", sheet)
        pdf = build_pdf("Title", ["Hello world"])
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertIn(b"%%EOF", pdf)

    def test_document_generate_approval_and_outputs_only(self):
        arguments = {
            "path": "outputs/report.docx", "title": "Report",
            "paragraphs": ["First paragraph."],
        }
        with self.assertRaises(ApprovalRequired):
            self.invoke("document_builder", "document.generate", arguments)
        result = self.approve_and_invoke("document_builder", "document.generate", arguments)
        self.assertGreater(result["bytes_written"], 0)
        self.assertTrue((self.workspace / "outputs/report.docx").exists())
        with self.assertRaises(ValueError):
            self.registry.request_approval(
                task_id="task-1", step_index=0, agent_id="document_builder",
                call=ToolCall("document.generate", {
                    "path": "elsewhere/report.docx", "title": "x",
                }),
            )

    # --- GitHub ---
    def test_github_status_read_only(self):
        result = self.invoke("github_manager", "github.status",
                             {"owner": "o", "repo": "r"})
        self.assertEqual(result["open_pull_requests"][0]["number"], 1)
        self.assertTrue(all(call[0] == "GET" for call in self.github_calls))

    def test_github_write_requires_approval_and_no_merge_action(self):
        arguments = {
            "owner": "o", "repo": "r", "action": "create_issue",
            "title": "Bug", "body": "Details",
        }
        with self.assertRaises(ApprovalRequired):
            self.invoke("github_manager", "github.write", arguments)
        result = self.approve_and_invoke("github_manager", "github.write", arguments)
        self.assertEqual(result["number"], 9)
        with self.assertRaises(ValueError):
            self.registry.request_approval(
                task_id="task-1", step_index=0, agent_id="github_manager",
                call=ToolCall("github.write", {
                    "owner": "o", "repo": "r", "action": "merge_pull_request",
                    "title": "x", "body": "y",
                }),
            )

    # --- QA ---
    def test_qa_run_tests_fixed_command(self):
        tests_dir = self.workspace / "tests"
        tests_dir.mkdir(parents=True)
        (tests_dir / "test_demo.py").write_text(
            "import unittest\n"
            "class Demo(unittest.TestCase):\n"
            "    def test_ok(self):\n"
            "        self.assertTrue(True)\n"
        )
        with self.assertRaises(ApprovalRequired):
            self.invoke("qa_runner", "qa.run_tests", {"suite": "unittest"})
        result = self.approve_and_invoke("qa_runner", "qa.run_tests", {"suite": "unittest"})
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["tests_run"], 1)
        with self.assertRaises(ValueError):
            self.registry.request_approval(
                task_id="task-1", step_index=0, agent_id="qa_runner",
                call=ToolCall("qa.run_tests", {"suite": "rm -rf /"}),
            )

    # --- publishing / control boundaries ---
    def test_publish_without_approval_refused_and_default_publishes_nothing(self):
        arguments = {
            "target": "demo-site", "artifact_path": "generated-sites/demo-site",
            "channel": "operator-review",
        }
        with self.assertRaises(ApprovalRequired):
            self.invoke("publisher", "publish.request", arguments)
        result = self.approve_and_invoke("publisher", "publish.request", arguments)
        self.assertEqual(result["status"], "approved_recorded_not_published")

    def test_no_delete_or_merge_tools_registered(self):
        names = {tool.name for tool in self.registry.definitions()}
        self.assertFalse(any("delete" in name or "merge" in name for name in names))
        for expected in (
            "research.fetch", "site.build", "code.patch", "document.generate",
            "github.status", "github.write", "qa.run_tests", "publish.request",
        ):
            self.assertIn(expected, names)


if __name__ == "__main__":
    unittest.main()
