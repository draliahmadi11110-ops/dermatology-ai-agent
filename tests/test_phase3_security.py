import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from dermatology_agent.multiagent.agents import PlanningAgent
from dermatology_agent.multiagent.contracts import TaskKind, TaskRequest, ToolCall
from dermatology_agent.multiagent.memory import ProjectStore
from dermatology_agent.multiagent.orchestrator import MultiAgentOrchestrator
from dermatology_agent.multiagent.privacy import PrivacyViolation, validate_project_text
from dermatology_agent.multiagent.tools import (
    ToolPermissionError,
    ToolRegistry,
    register_project_tools,
)

KEY = "k" * 40


class FakeProvider:
    def __init__(self):
        self.questions = []

    def complete(self, *, system_prompt, question):
        self.questions.append((system_prompt, question))
        return "General educational information."


def make_task(store, task_id="t1"):
    request = TaskRequest(TaskKind.RESEARCH, "Goal.", privacy_acknowledged=True)
    store.create_task(task_id, request,
                      PlanningAgent().create_plan(task_id, TaskKind.RESEARCH))


class Phase3SecurityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_encrypted_memory_not_plaintext_and_roundtrips(self):
        path = self.root / "data" / "memory.sqlite3"
        store = ProjectStore(path, encryption_key=KEY)
        store.add_memory("m1", "t1", "Approved note about zebrafish.", project_id="alpha")
        self.assertNotIn(b"zebrafish", path.read_bytes())
        self.assertEqual(store.list_memory("alpha")[0]["content"],
                         "Approved note about zebrafish.")
        # Project isolation: other projects cannot see it.
        self.assertEqual(store.list_memory("beta"), [])
        self.assertEqual(store.memory_context("beta"), "")

    def test_encrypted_memory_wrong_key_and_tamper_fail(self):
        path = self.root / "data" / "memory.sqlite3"
        store = ProjectStore(path, encryption_key=KEY)
        store.add_memory("m1", "t1", "Secret project note.")
        with self.assertRaises(ValueError):
            ProjectStore(path, encryption_key="x" * 40).list_memory()
        with self.assertRaises(ValueError):
            ProjectStore(path).list_memory()
        connection = sqlite3.connect(path)
        value = connection.execute(
            "SELECT content FROM project_memory").fetchone()[0]
        tampered = value[:-4] + ("AAAA" if not value.endswith("AAAA") else "BBBB")
        connection.execute("UPDATE project_memory SET content = ?", (tampered,))
        connection.commit()
        connection.close()
        with self.assertRaises(ValueError):
            store.list_memory()

    def test_short_encryption_key_rejected(self):
        with self.assertRaises(ValueError):
            ProjectStore(self.root / "d" / "m.sqlite3", encryption_key="short")

    def test_approval_mismatch_does_not_burn_approval(self):
        store = ProjectStore(self.root / "data" / "memory.sqlite3")
        make_task(store)
        registry = ToolRegistry(store)
        register_project_tools(registry, store=store, workspace=self.root / "ws")
        approval_id = registry.request_approval(
            task_id="t1", step_index=0, agent_id="workspace_writer",
            call=ToolCall("workspace.write_file",
                          {"path": "a.md", "content": "hello"}))
        store.decide_approval(approval_id, "approved")
        with self.assertRaises(ToolPermissionError):
            registry.invoke(
                task_id="t1", agent_id="workspace_writer",
                call=ToolCall("workspace.write_file",
                              {"path": "b.md", "content": "evil"}),
                approval_id=approval_id)
        # The genuine approved operation still works exactly once.
        result = registry.execute_approved(approval_id)[1]
        self.assertEqual(result["path"], "a.md")
        with self.assertRaises(ToolPermissionError):
            registry.execute_approved(approval_id)

    def test_concurrent_approval_decisions_only_one_wins(self):
        store = ProjectStore(self.root / "data" / "memory.sqlite3")
        make_task(store)
        store.create_approval("a1", "t1", 0, "workspace.write_file",
                              "workspace_writer", {"path": "a.md", "content": "x"})
        outcomes = []

        def decide(decision):
            try:
                store.decide_approval("a1", decision)
                outcomes.append(decision)
            except ValueError:
                outcomes.append("lost")

        threads = [threading.Thread(target=decide, args=(d,))
                   for d in ("approved", "rejected")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(outcomes.count("lost"), 1)

    def test_file_write_allowlist_and_strict_arguments(self):
        store = ProjectStore(self.root / "data" / "memory.sqlite3")
        registry = ToolRegistry(store)
        register_project_tools(registry, store=store, workspace=self.root / "ws")
        for arguments in (
            {"path": "run.py", "content": "print(1)"},
            {"path": ".github/workflows/x.yml", "content": "x"},
            {"path": "a.md", "content": "x", "extra": "y"},
            {"path": "db.sqlite3", "content": "x"},
        ):
            with self.assertRaises(ValueError, msg=str(arguments)):
                registry.request_approval(
                    task_id="t", step_index=0, agent_id="workspace_writer",
                    call=ToolCall("workspace.write_file", arguments))

    def test_dermatology_task_never_receives_project_memory(self):
        store = ProjectStore(self.root / "data" / "memory.sqlite3")
        store.add_memory("m1", "prior", "Internal project note zebrafish.",
                         project_id="alpha")
        provider = FakeProvider()
        orchestrator = MultiAgentOrchestrator(
            provider=provider, store=store, workspace=str(self.root / "ws"))
        orchestrator.create_task(TaskRequest(
            TaskKind.DERMATOLOGY_EDUCATION, "What causes dry skin?",
            project_id="alpha", use_project_memory=True,
            privacy_acknowledged=True))
        self.assertTrue(provider.questions)
        for _, question in provider.questions:
            self.assertNotIn("zebrafish", question)

    def test_database_inside_workspace_rejected(self):
        store = ProjectStore(self.root / "ws" / "memory.sqlite3")
        with self.assertRaises(ValueError):
            MultiAgentOrchestrator(provider=FakeProvider(), store=store,
                                   workspace=str(self.root / "ws"))

    def test_privacy_patterns_cover_secrets_and_cards(self):
        for text in (
            "token is Bearer abcdefghijklmnopqrstuvwxyz",
            "card 4111-1111-1111-1111",
            "-----BEGIN PRIVATE KEY-----",
            "call +93 700 000 000",
        ):
            with self.assertRaises(PrivacyViolation, msg=text):
                validate_project_text(text)
        with self.assertRaises(ValueError):
            validate_project_text("bad\ud800text")


if __name__ == "__main__":
    unittest.main()
