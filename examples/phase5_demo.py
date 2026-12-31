"""End-to-end Phase 5 demo (offline, mocked PubMed responses).

Flow: research citation -> Dari Word/PDF/Excel documents -> multi-page
Dari site -> QA compile+tests -> publish refused without approval, then
recorded (not published) after explicit approval.

Run: PYTHONPATH=src python examples/phase5_demo.py [output-dir]
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dermatology_agent.multiagent.agents import PlanningAgent  # noqa: E402
from dermatology_agent.multiagent.contracts import (  # noqa: E402
    TaskKind,
    TaskRequest,
    ToolCall,
)
from dermatology_agent.multiagent.memory import ProjectStore  # noqa: E402
from dermatology_agent.multiagent.tools import (  # noqa: E402
    ApprovalRequired,
    ToolRegistry,
    register_project_tools,
)
from dermatology_agent.multiagent.work_tools import register_work_tools  # noqa: E402

PUBLIC = lambda host: ["93.184.216.34"]  # noqa: E731


def _mock_fetcher(url: str):
    if "esearch" in url:
        body = {"esearchresult": {"idlist": ["12345678"]}}
    elif "esummary" in url:
        body = {"result": {"12345678": {
            "title": "Urticaria management update",
            "pubdate": "2025 Jan",
            "fulljournalname": "Journal of Dermatology",
            "authors": [{"name": "Ahmadi A"}],
            "articleids": [{"idtype": "doi", "value": "10.1000/demo"}],
        }}}
    else:
        raise ValueError(f"Unexpected demo URL: {url}")
    return 200, {"content-type": "application/json"}, json.dumps(body).encode()


def run_demo(base: Path) -> dict:
    base.mkdir(parents=True, exist_ok=True)
    base.chmod(0o700)  # project-memory database requires owner-only parent
    workspace = base / "workspace"
    store = ProjectStore(base / "memory.sqlite3")
    registry = ToolRegistry(store)
    register_project_tools(registry, store=store, workspace=workspace)
    register_work_tools(
        registry, workspace=workspace, fetcher=_mock_fetcher, resolver=PUBLIC
    )
    request = TaskRequest(
        kind=TaskKind.RESEARCH, goal="demo", privacy_acknowledged=True
    )
    store.create_task(
        "demo-task", request, PlanningAgent().create_plan("demo-task", TaskKind.RESEARCH)
    )

    def invoke(agent, name, arguments, approval_id=None):
        return registry.invoke(
            task_id="demo-task", agent_id=agent,
            call=ToolCall(name, arguments), approval_id=approval_id,
        )

    def approved(agent, name, arguments):
        approval_id = registry.request_approval(
            task_id="demo-task", step_index=0, agent_id=agent,
            call=ToolCall(name, arguments),
        )
        store.decide_approval(approval_id, "approved")
        return invoke(agent, name, arguments, approval_id)

    # 1. Research citation (read-only, no approval).
    research = invoke(
        "research", "research.fetch",
        {"query": "urticaria management", "source": "pubmed", "limit": 3},
    )
    citation = research["citations"][0]

    # 2. Documents (approval-gated): Dari Word + PDF + Excel.
    sections = [{
        "heading": "منبع علمی",
        "paragraphs": [
            f"{citation['title']} ({citation['year']}). DOI: {citation['doi']}",
            "این سند نمایشی است و برای تصمیم بالینی بدون نظارت پزشک نیست.",
        ],
        "table": [["مورد", "مقدار"], ["PMID", citation["pmid"]]],
    }]
    documents = {}
    for filename in ("report.docx", "report.pdf"):
        documents[filename] = approved(
            "document_builder", "document.generate",
            {"path": f"outputs/{filename}", "title": "گزارش تحقیق کهیر",
             "paragraphs": ["خلاصهٔ منبع علمی دربارهٔ کهیر."],
             "sections": sections},
        )
    documents["report.xlsx"] = approved(
        "document_builder", "document.generate",
        {"path": "outputs/report.xlsx", "title": "منابع",
         "sheets": [{"name": "منابع", "rows": [
             ["عنوان", "سال", "DOI"],
             [citation["title"], citation["year"], citation["doi"]],
         ]}]},
    )

    # 3. Multi-page Dari site (approval-gated, not published).
    site = approved(
        "site_builder", "site.build",
        {"site_name": "urticaria-demo", "title": "کهیر — آموزش بیمار",
         "lang": "fa", "contact_form": True,
         "sections": [{"heading": "کهیر چیست؟",
                       "body": "کهیر با خارش و برجستگی‌های گذرا مشخص می‌شود."}],
         "pages": [{"slug": "treatment", "title": "درمان",
                    "sections": [{"heading": "درمان",
                                  "body": "درمان باید با نظر پزشک باشد."}]}]},
    )

    # 4. QA: compile check on generated workspace code + fixed test command.
    tests_dir = workspace / "tests"
    tests_dir.mkdir(parents=True, exist_ok=True)
    (tests_dir / "test_demo.py").write_text(
        "import unittest\n"
        "class Demo(unittest.TestCase):\n"
        "    def test_ok(self):\n"
        "        self.assertTrue(True)\n"
    )
    compile_result = approved("qa_runner", "qa.compile", {})
    test_result = approved("qa_runner", "qa.run_tests", {"suite": "unittest"})

    # 5. Publish: refused without approval; recorded only after approval.
    publish_args = {
        "target": "urticaria-demo",
        "artifact_path": "generated-sites/urticaria-demo",
        "channel": "operator-review",
    }
    try:
        invoke("publisher", "publish.request", publish_args)
        publish_refused = False
    except ApprovalRequired:
        publish_refused = True
    publish_result = approved("publisher", "publish.request", publish_args)

    return {
        "citation": citation,
        "documents": documents,
        "site_files": site["files"],
        "qa_compile_passed": compile_result["passed"],
        "qa_tests_passed": test_result["passed"],
        "publish_refused_without_approval": publish_refused,
        "publish_status": publish_result["status"],
    }


if __name__ == "__main__":
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
        tempfile.mkdtemp(prefix="phase5-demo-")
    )
    output.mkdir(parents=True, exist_ok=True)
    print(json.dumps(run_demo(output), ensure_ascii=False, indent=2))
    print(f"Demo workspace: {output}")
