import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))

from dermatology_agent.multiagent.contracts import ToolCall
from dermatology_agent.multiagent.dari_pdf import build_pdf_multipage, shape_arabic
from dermatology_agent.multiagent.memory import ProjectStore
from dermatology_agent.multiagent.tools import (
    ApprovalRequired,
    ToolRegistry,
    register_project_tools,
)
from dermatology_agent.multiagent.work_tools import (
    build_docx,
    build_pdf,
    build_xlsx,
    register_work_tools,
    search_scientific_sources,
)
from phase5_demo import run_demo

PUBLIC = lambda host: ["93.184.216.34"]  # noqa: E731


def json_fetcher(payloads):
    def fetcher(url):
        for marker, payload in payloads.items():
            if marker in url:
                return (
                    200,
                    {"content-type": "application/json"},
                    json.dumps(payload).encode(),
                )
        raise AssertionError(f"Unexpected URL {url}")

    return fetcher


class DariPdfTest(unittest.TestCase):
    def test_shaping_joins_letters(self):
        shaped = shape_arabic("سلام")
        # Visual order reversed; medial/final forms differ from base glyphs.
        self.assertEqual([char for _, char in shaped], list("مالس"))
        self.assertNotEqual(shaped[1][0], shaped[3][0])

    def test_dari_pdf_multipage_embedded_font_tounicode(self):
        paragraphs = ["این یک متن دری برای آزمایش است. " * 20] * 12
        pdf = build_pdf("گزارش دری", paragraphs)
        self.assertTrue(pdf.startswith(b"%PDF-1.4"))
        self.assertIn(b"/Type0", pdf)
        self.assertIn(b"/FontFile2", pdf)
        self.assertIn(b"/ToUnicode", pdf)
        self.assertGreater(pdf.count(b"/Type /Page "), 1)
        # Dari glyphs are embedded, not replaced with '?' as in Phase 4.
        self.assertNotIn(b"(????", pdf)

    def test_mixed_dari_latin_pdf(self):
        pdf = build_pdf_multipage(
            "عنوان", [("paragraph", "درمان Urticaria با antihistamine است.")]
        )
        # Latin runs use Helvetica; content streams are Flate-compressed.
        self.assertIn(b"/Helvetica", pdf)
        self.assertIn(b"/FontFile2", pdf)


class ScientificAdaptersTest(unittest.TestCase):
    def test_pubmed_adapter_citation(self):
        fetcher = json_fetcher({
            "esearch": {"esearchresult": {"idlist": ["42"]}},
            "esummary": {"result": {"42": {
                "title": "Keloid review", "pubdate": "2024 Mar",
                "fulljournalname": "J Dermatol",
                "authors": [{"name": "Smith J"}],
                "articleids": [{"idtype": "doi", "value": "10.1/abc"}],
            }}},
        })
        citations = search_scientific_sources(
            "pubmed", "keloid", resolver=PUBLIC, fetcher=fetcher
        )
        self.assertEqual(citations[0]["pmid"], "42")
        self.assertEqual(citations[0]["doi"], "10.1/abc")
        self.assertEqual(citations[0]["year"], "2024")
        self.assertEqual(citations[0]["trust"], "untrusted_external_content")

    def test_crossref_and_europepmc_adapters(self):
        crossref = json_fetcher({"api.crossref.org": {"message": {"items": [{
            "DOI": "10.2/xyz", "title": ["Acne update"],
            "author": [{"given": "Ali", "family": "Ahmadi"}],
            "published": {"date-parts": [[2025]]},
            "container-title": ["Dermatology"],
            "abstract": "<jats:p>Findings.</jats:p>",
        }]}}})
        citations = search_scientific_sources(
            "crossref", "acne", resolver=PUBLIC, fetcher=crossref
        )
        self.assertEqual(citations[0]["doi"], "10.2/xyz")
        self.assertEqual(citations[0]["authors"], ["Ali Ahmadi"])
        self.assertIn("Findings", citations[0]["snippet"])

        europe = json_fetcher({"europepmc": {"resultList": {"result": [{
            "title": "Melasma study", "pmid": "99", "doi": "10.3/m",
            "pubYear": "2023", "authorString": "Doe J, Roe K",
            "abstractText": "Abstract text.",
            "journalInfo": {"journal": {"title": "JEADV"}},
        }]}}})
        citations = search_scientific_sources(
            "europepmc", "melasma", resolver=PUBLIC, fetcher=europe
        )
        self.assertEqual(citations[0]["pmid"], "99")
        self.assertEqual(citations[0]["journal"], "JEADV")

    def test_adapter_rejects_unknown_source_and_private_dns(self):
        with self.assertRaises(ValueError):
            search_scientific_sources("google", "x", resolver=PUBLIC,
                                      fetcher=json_fetcher({}))
        with self.assertRaises(ValueError):
            search_scientific_sources(
                "crossref", "x", resolver=lambda host: ["10.0.0.1"],
                fetcher=json_fetcher({"api.crossref.org": {}}),
            )


class DocumentPhase5Test(unittest.TestCase):
    def test_docx_headings_table_rtl(self):
        data = build_docx(
            "عنوان دری", ["مقدمه"],
            sections=[{"heading": "بخش اول", "paragraphs": ["متن"],
                       "table": [["نام", "مقدار"], ["کهیر", "۳"]]}],
        )
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            document = archive.read("word/document.xml").decode()
            ElementTree.fromstring(document)
            self.assertIn("Heading1", document)
            self.assertIn("<w:bidi/>", document)
            self.assertIn("<w:tbl>", document)
            self.assertIn("کهیر", document)
            ElementTree.fromstring(archive.read("word/styles.xml"))

    def test_xlsx_multi_sheet_formatting_rtl(self):
        data = build_xlsx(
            [["a", 1]],
            sheets=[
                {"name": "منابع", "rows": [["عنوان", "سال"], ["کهیر", 2025]]},
                {"name": "Data", "rows": [["name", "count"], ["keloid", 3]]},
            ],
        )
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            workbook = archive.read("xl/workbook.xml").decode()
            self.assertIn("منابع", workbook)
            self.assertIn("Data", workbook)
            sheet1 = archive.read("xl/worksheets/sheet1.xml").decode()
            ElementTree.fromstring(sheet1)
            self.assertIn('rightToLeft="1"', sheet1)
            self.assertIn('state="frozen"', sheet1)
            self.assertIn('s="1"', sheet1)  # bold header style
            ElementTree.fromstring(archive.read("xl/styles.xml"))


class Phase5ToolsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store = ProjectStore(self.root / "memory.sqlite3")
        self.workspace = self.root / "ws"
        self.registry = ToolRegistry(self.store)
        register_project_tools(self.registry, store=self.store, workspace=self.workspace)
        self.github_calls = []

        def github_client(method, path, payload):
            self.github_calls.append((method, path))
            if "/check-runs" in path:
                return {"total_count": 1, "check_runs": [{
                    "name": "test", "status": "completed",
                    "conclusion": "success", "html_url": "https://github.com/x",
                }]}
            if "/pulls/5" in path:
                return {"number": 5, "title": "Phase 5", "state": "open",
                        "merged": False, "mergeable": True,
                        "head": {"ref": "feat/x"}, "base": {"ref": "main"},
                        "html_url": "https://github.com/o/r/pull/5",
                        "changed_files": 3, "additions": 10, "deletions": 1}
            if "/issues" in path:
                return [{"number": 2, "title": "Issue", "state": "open",
                         "html_url": "https://github.com/o/r/issues/2"}]
            return []

        register_work_tools(
            self.registry, workspace=self.workspace, resolver=PUBLIC,
            fetcher=json_fetcher({}), github_client=github_client,
        )
        from dermatology_agent.multiagent.agents import PlanningAgent
        from dermatology_agent.multiagent.contracts import TaskKind, TaskRequest

        self.store.create_task(
            "task-1",
            TaskRequest(kind=TaskKind.RESEARCH, goal="t", privacy_acknowledged=True),
            PlanningAgent().create_plan("task-1", TaskKind.RESEARCH),
        )

    def tearDown(self):
        self.tmp.cleanup()

    def invoke(self, agent, name, arguments, approval_id=None):
        return self.registry.invoke(
            task_id="task-1", agent_id=agent,
            call=ToolCall(name, arguments), approval_id=approval_id,
        )

    def approved(self, agent, name, arguments):
        approval_id = self.registry.request_approval(
            task_id="task-1", step_index=0, agent_id=agent,
            call=ToolCall(name, arguments),
        )
        self.store.decide_approval(approval_id, "approved")
        return self.invoke(agent, name, arguments, approval_id)

    def test_multipage_dari_site_with_nav_and_demo_form(self):
        arguments = {
            "site_name": "dari-site", "title": "آموزش بیمار", "lang": "fa",
            "contact_form": True,
            "sections": [{"heading": "خانه", "body": "متن <b>خانه</b>"}],
            "pages": [{"slug": "about", "title": "درباره",
                       "sections": [{"heading": "درباره", "body": "متن"}]}],
        }
        with self.assertRaises(ApprovalRequired):
            self.invoke("site_builder", "site.build", arguments)
        result = self.approved("site_builder", "site.build", arguments)
        self.assertEqual(result["pages"], 2)
        index = (self.workspace / "generated-sites/dari-site/index.html").read_text()
        self.assertIn('lang="fa" dir="rtl"', index)
        self.assertIn('href="about.html"', index)
        self.assertIn('method="dialog"', index)
        self.assertNotIn("<b>خانه</b>", index)
        self.assertTrue(
            (self.workspace / "generated-sites/dari-site/about.html").exists()
        )

    def test_github_read_issues_pull_checks(self):
        issues = self.invoke("github_manager", "github.read",
                             {"owner": "o", "repo": "r", "resource": "issues"})
        self.assertEqual(issues["items"][0]["number"], 2)
        pull = self.invoke("github_manager", "github.read",
                           {"owner": "o", "repo": "r", "resource": "pull",
                            "number": 5})
        self.assertFalse(pull["merged"])
        checks = self.invoke("github_manager", "github.read",
                             {"owner": "o", "repo": "r", "resource": "checks",
                              "ref": "feat/x"})
        self.assertEqual(checks["check_runs"][0]["conclusion"], "success")
        self.assertTrue(all(method == "GET" for method, _ in self.github_calls))

    def test_qa_compile_finds_syntax_error_without_executing(self):
        self.workspace.mkdir(parents=True, exist_ok=True)
        (self.workspace / "good.py").write_text("x = 1\n")
        (self.workspace / "bad.py").write_text("def broken(:\n")
        with self.assertRaises(ApprovalRequired):
            self.invoke("qa_runner", "qa.compile", {})
        result = self.approved("qa_runner", "qa.compile", {})
        self.assertFalse(result["passed"])
        self.assertEqual(result["files_checked"], 2)
        self.assertEqual(result["errors"][0]["path"], "bad.py")


class EndToEndDemoTest(unittest.TestCase):
    def test_demo_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_demo(Path(tmp))
            self.assertEqual(result["citation"]["doi"], "10.1000/demo")
            self.assertTrue(result["qa_compile_passed"])
            self.assertTrue(result["qa_tests_passed"])
            self.assertTrue(result["publish_refused_without_approval"])
            self.assertEqual(
                result["publish_status"], "approved_recorded_not_published"
            )
            workspace = Path(tmp) / "workspace"
            self.assertTrue((workspace / "outputs/report.pdf").exists())
            self.assertTrue((workspace / "outputs/report.docx").exists())
            self.assertTrue((workspace / "outputs/report.xlsx").exists())
            self.assertTrue(
                (workspace / "generated-sites/urticaria-demo/treatment.html").exists()
            )


if __name__ == "__main__":
    unittest.main()
