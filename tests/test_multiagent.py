import os
import stat
import tempfile
import unittest
from pathlib import Path

from dermatology_agent.multiagent.agents import (
    PlanningAgent,
    QualityAssuranceAgent,
)
from dermatology_agent.multiagent.contracts import (
    AgentMessage,
    AgentResult,
    TaskKind,
    TaskRequest,
    TaskStatus,
    ToolCall,
)
from dermatology_agent.multiagent.memory import ProjectStore
from dermatology_agent.multiagent.orchestrator import MultiAgentOrchestrator
from dermatology_agent.multiagent.privacy import PrivacyViolation
from dermatology_agent.multiagent.tools import (
    ToolPermissionError,
    ToolRegistry,
    register_project_tools,
)
from dermatology_agent.safety import EMERGENCY_RESPONSE


class FakeProvider:
    def __init__(self) -> None:
        self.questions: list[str] = []

    def complete(self, *, system_prompt: str, question: str) -> str:
        self.questions.append(question)
        return "A concise, non-diagnostic project proposal."


class MultiAgentTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        self.store = ProjectStore(self.root / "data" / "memory.sqlite3")
        self.workspace = self.root / "workspace"
        self.provider = FakeProvider()
        self.orchestrator = MultiAgentOrchestrator(
            provider=self.provider,
            store=self.store,
            workspace=str(self.workspace),
        )

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_planner_builds_fixed_structured_steps(self) -> None:
        plan = PlanningAgent().create_plan(
            "task",
            TaskKind.MULTI_AGENT,
            remember_result=True,
        )

        self.assertEqual(
            [step.agent_id for step in plan.steps],
            [
                "research",
                "dermatology_education",
                "software_engineering",
                "document_generation",
                "quality_assurance",
                "memory_writer",
            ],
        )
        self.assertEqual([step.index for step in plan.steps], list(range(6)))

    def test_task_requires_privacy_acknowledgement_and_rejects_identifiers(self) -> None:
        with self.assertRaisesRegex(ValueError, "acknowledgement"):
            self.orchestrator.create_task(
                TaskRequest(TaskKind.RESEARCH, "Summarize a topic.")
            )
        with self.assertRaises(PrivacyViolation):
            self.orchestrator.create_task(
                TaskRequest(
                    TaskKind.RESEARCH,
                    "Research this patient: person@example.com",
                    privacy_acknowledged=True,
                )
            )

    def test_emergency_screen_short_circuits_multi_agent_provider_calls(self) -> None:
        snapshot = self.orchestrator.create_task(
            TaskRequest(
                kind=TaskKind.MULTI_AGENT,
                goal="I have trouble breathing.",
                output_path="should-not-be-written.md",
                remember_result=True,
                privacy_acknowledged=True,
            )
        )

        self.assertEqual(snapshot.status, TaskStatus.COMPLETED)
        self.assertEqual(
            [step.agent_id for step in snapshot.plan.steps],
            ["dermatology_education", "quality_assurance"],
        )
        self.assertEqual(self.provider.questions, [])
        self.assertIn(EMERGENCY_RESPONSE, snapshot.output)
        self.assertEqual(self.store.list_memory(), [])
        self.assertFalse((self.workspace / "should-not-be-written.md").exists())

    def test_sensitive_file_write_waits_for_approval_and_completes(self) -> None:
        snapshot = self.orchestrator.create_task(
            TaskRequest(
                kind=TaskKind.SOFTWARE_ENGINEERING,
                goal="Draft a small implementation proposal.",
                output_path="notes/proposal.md",
                privacy_acknowledged=True,
            )
        )
        self.assertEqual(snapshot.status, TaskStatus.WAITING_APPROVAL)
        self.assertTrue(snapshot.pending_approval_id)
        self.assertFalse((self.workspace / "notes" / "proposal.md").exists())

        completed = self.orchestrator.decide_approval(
            snapshot.pending_approval_id,
            "approved",
        )

        self.assertEqual(completed.status, TaskStatus.COMPLETED)
        output = self.workspace / "notes" / "proposal.md"
        self.assertEqual(
            output.read_text(),
            "## software_engineering\nA concise, non-diagnostic project proposal.",
        )
        self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)

    def test_rejected_operation_has_no_side_effect_and_cannot_be_replayed(self) -> None:
        snapshot = self.orchestrator.create_task(
            TaskRequest(
                kind=TaskKind.SOFTWARE_ENGINEERING,
                goal="Prepare the proposal.",
                output_path="proposal.md",
                privacy_acknowledged=True,
            )
        )

        rejected = self.orchestrator.decide_approval(
            snapshot.pending_approval_id,
            "rejected",
        )
        self.assertEqual(rejected.status, TaskStatus.REJECTED)
        self.assertFalse((self.workspace / "proposal.md").exists())
        with self.assertRaises(ValueError):
            self.orchestrator.decide_approval(
                snapshot.pending_approval_id,
                "approved",
            )

    def test_project_memory_requires_approval_and_can_be_deleted(self) -> None:
        snapshot = self.orchestrator.create_task(
            TaskRequest(
                kind=TaskKind.RESEARCH,
                goal="Summarize a general software topic.",
                remember_result=True,
                privacy_acknowledged=True,
            )
        )
        self.assertEqual(snapshot.status, TaskStatus.WAITING_APPROVAL)
        self.assertEqual(self.store.list_memory(), [])

        completed = self.orchestrator.decide_approval(
            snapshot.pending_approval_id,
            "approved",
        )
        memories = self.store.list_memory()
        self.assertEqual(completed.status, TaskStatus.COMPLETED)
        self.assertEqual(len(memories), 1)
        self.assertTrue(self.store.delete_memory(memories[0]["memory_id"]))
        self.assertEqual(self.store.list_memory(), [])

    def test_project_memory_is_only_added_to_context_when_requested(self) -> None:
        self.store.add_memory("memory-id", "prior-task", "An approved project note.")
        request = TaskRequest(
            kind=TaskKind.RESEARCH,
            goal="Summarize a general software topic.",
            use_project_memory=True,
            privacy_acknowledged=True,
        )

        snapshot = self.orchestrator.create_task(request)

        self.assertIn("An approved project note.", self.provider.questions[0])
        self.assertEqual(snapshot.status, TaskStatus.COMPLETED)
        self.assertEqual(
            self.store.task_request(snapshot.task_id).context[
                "approved_project_memory"
            ],
            "An approved project note.",
        )
        reloaded_store = ProjectStore(self.store.path)
        self.assertEqual(
            reloaded_store.memory_context(),
            "An approved project note.",
        )

        self.provider.questions.clear()
        self.orchestrator.create_task(
            TaskRequest(
                kind=TaskKind.RESEARCH,
                goal="Summarize another general topic.",
                privacy_acknowledged=True,
            )
        )
        self.assertNotIn("An approved project note.", self.provider.questions[0])

    def test_expired_approval_cannot_be_decided(self) -> None:
        snapshot = self.orchestrator.create_task(
            TaskRequest(
                kind=TaskKind.RESEARCH,
                goal="Summarize a general software topic.",
                privacy_acknowledged=True,
            )
        )
        self.store.create_approval(
            "expired-approval",
            snapshot.task_id,
            0,
            "project_memory.write",
            "memory_writer",
            {"content": "Approved note."},
            ttl_seconds=-1,
        )

        with self.assertRaisesRegex(ValueError, "pending"):
            self.store.decide_approval("expired-approval", "approved")

    def test_task_deletion_removes_task_and_related_memory(self) -> None:
        snapshot = self.orchestrator.create_task(
            TaskRequest(
                kind=TaskKind.RESEARCH,
                goal="Summarize a general software topic.",
                privacy_acknowledged=True,
            )
        )
        self.assertEqual(snapshot.status, TaskStatus.COMPLETED)

        self.assertTrue(self.store.delete_task(snapshot.task_id))
        with self.assertRaises(KeyError):
            self.store.snapshot(snapshot.task_id)
        self.assertFalse(self.store.delete_task(snapshot.task_id))

    def test_tool_access_is_limited_to_registered_agent_permissions(self) -> None:
        registry = ToolRegistry(self.store)
        register_project_tools(
            registry,
            store=self.store,
            workspace=self.workspace,
        )

        with self.assertRaises(ToolPermissionError):
            registry.request_approval(
                task_id="missing",
                step_index=0,
                agent_id="research",
                call=ToolCall(
                    "workspace.write_file",
                    {"path": "proposal.md", "content": "safe content"},
                ),
            )

    def test_workspace_write_rejects_traversal_and_sensitive_paths(self) -> None:
        registry = ToolRegistry(self.store)
        register_project_tools(
            registry,
            store=self.store,
            workspace=self.workspace,
        )

        for path in ("../outside.txt", ".env", ".git/config", "credentials.json"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                registry.request_approval(
                    task_id="task",
                    step_index=0,
                    agent_id="workspace_writer",
                    call=ToolCall(
                        "workspace.write_file",
                        {"path": path, "content": "safe content"},
                    ),
                )

    def test_workspace_write_rejects_symlink_escape(self) -> None:
        self.workspace.mkdir(mode=0o700)
        outside = self.root / "outside"
        outside.mkdir(mode=0o700)
        (self.workspace / "link").symlink_to(outside, target_is_directory=True)
        registry = ToolRegistry(self.store)
        register_project_tools(
            registry,
            store=self.store,
            workspace=self.workspace,
        )

        with self.assertRaises(ValueError):
            registry.request_approval(
                task_id="task",
                step_index=0,
                agent_id="workspace_writer",
                call=ToolCall(
                    "workspace.write_file",
                    {"path": "link/proposal.md", "content": "safe content"},
                ),
            )

    def test_qa_rejects_sensitive_and_unsafe_outputs(self) -> None:
        message = AgentMessage(
            task_id="task",
            kind=TaskKind.MULTI_AGENT,
            goal="Review output.",
            context={},
            prior_outputs={
                "research:0": "Patient email person@example.com",
                "dermatology_education:1": "You have melanoma.",
            },
        )

        result = QualityAssuranceAgent().run(message)

        self.assertFalse(result.accepted)
        self.assertIn("sensitive_or_invalid_text", result.issues)
        self.assertIn("medical_safety_pattern", result.issues)

    def test_qa_runs_before_any_file_write_approval(self) -> None:
        self.orchestrator.agents["software_engineering"] = _UnsafeAgent()

        snapshot = self.orchestrator.create_task(
            TaskRequest(
                kind=TaskKind.SOFTWARE_ENGINEERING,
                goal="Write a proposal.",
                output_path="proposal.md",
                privacy_acknowledged=True,
            )
        )

        self.assertEqual(snapshot.status, TaskStatus.FAILED)
        self.assertIsNone(snapshot.pending_approval_id)
        self.assertFalse((self.workspace / "proposal.md").exists())

    def test_database_and_parent_directory_are_private(self) -> None:
        if os.name != "posix":
            self.skipTest("POSIX filesystem permissions are not available")
        self.assertEqual(stat.S_IMODE(self.store.path.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.store.path.parent.stat().st_mode), 0o700)

class _UnsafeAgent:
    agent_id = "software_engineering"

    def run(self, message: AgentMessage) -> AgentResult:
        return AgentResult(self.agent_id, "You have melanoma.")


if __name__ == "__main__":
    unittest.main()
