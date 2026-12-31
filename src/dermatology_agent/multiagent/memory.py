import json
import os
import sqlite3
import stat
import time
from pathlib import Path
from typing import Any

from .contracts import (
    PlanStep,
    StepRecord,
    StepStatus,
    TaskKind,
    TaskPlan,
    TaskRequest,
    TaskSnapshot,
    TaskStatus,
)
from .privacy import validate_project_text


class ProjectStore:
    """Private local SQLite persistence for task state and approved project notes."""

    def __init__(self, path: str | Path) -> None:
        requested_path = Path(path).expanduser()
        if os.name == "posix" and requested_path.is_symlink():
            raise PermissionError("Project memory database cannot be a symbolic link")
        self.path = requested_path.resolve()
        parent_existed = self.path.parent.exists()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == "posix":
            if not parent_existed:
                os.chmod(self.path.parent, 0o700)
            elif stat.S_IMODE(self.path.parent.stat().st_mode) & 0o077:
                raise PermissionError(
                    "Project memory directory must be accessible only by its owner"
                )
            descriptor = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
            os.close(descriptor)
            os.chmod(self.path, stat.S_IRUSR | stat.S_IWUSR)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    task_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    goal TEXT NOT NULL,
                    context_json TEXT NOT NULL,
                    request_json TEXT NOT NULL,
                    plan_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    output TEXT,
                    pending_approval_id TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS task_steps (
                    task_id TEXT NOT NULL,
                    step_index INTEGER NOT NULL,
                    agent_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    output TEXT,
                    issue TEXT,
                    PRIMARY KEY (task_id, step_index),
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id)
                );
                CREATE TABLE IF NOT EXISTS approvals (
                    approval_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    step_index INTEGER NOT NULL,
                    tool_name TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    expires_at REAL NOT NULL,
                    FOREIGN KEY (task_id) REFERENCES tasks(task_id)
                );
                CREATE TABLE IF NOT EXISTS project_memory (
                    memory_id TEXT PRIMARY KEY,
                    task_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
                """
            )

    def create_task(
        self,
        task_id: str,
        request: TaskRequest,
        plan: TaskPlan,
    ) -> None:
        now = time.time()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO tasks (
                    task_id, kind, goal, context_json, request_json, plan_json,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    request.kind.value,
                    request.goal,
                    json.dumps(request.context, sort_keys=True),
                    json.dumps(
                        {
                            "output_path": request.output_path,
                            "remember_result": request.remember_result,
                            "use_project_memory": request.use_project_memory,
                            "privacy_acknowledged": request.privacy_acknowledged,
                        },
                        sort_keys=True,
                    ),
                    json.dumps(
                        [
                            {
                                "index": step.index,
                                "agent_id": step.agent_id,
                                "responsibility": step.responsibility,
                            }
                            for step in plan.steps
                        ],
                        sort_keys=True,
                    ),
                    TaskStatus.PLANNED.value,
                    now,
                    now,
                ),
            )
            connection.executemany(
                """
                INSERT INTO task_steps (task_id, step_index, agent_id, status)
                VALUES (?, ?, ?, ?)
                """,
                [
                    (task_id, step.index, step.agent_id, StepStatus.PENDING.value)
                    for step in plan.steps
                ],
            )

    def task_request(self, task_id: str) -> TaskRequest:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        if row is None:
            raise KeyError("Task not found")
        request_options = json.loads(row["request_json"])
        return TaskRequest(
            kind=TaskKind(row["kind"]),
            goal=row["goal"],
            context=json.loads(row["context_json"]),
            **request_options,
        )

    def set_task_status(
        self,
        task_id: str,
        status: TaskStatus,
        *,
        output: str | None = None,
        pending_approval_id: str | None = None,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE tasks SET status = ?, output = COALESCE(?, output),
                    pending_approval_id = ?, updated_at = ?
                WHERE task_id = ?
                """,
                (
                    status.value,
                    output,
                    pending_approval_id,
                    time.time(),
                    task_id,
                ),
            )

    def set_step(
        self,
        task_id: str,
        step: PlanStep,
        status: StepStatus,
        *,
        output: str | None = None,
        issue: str | None = None,
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE task_steps SET status = ?, output = ?, issue = ?
                WHERE task_id = ? AND step_index = ?
                """,
                (status.value, output, issue, task_id, step.index),
            )

    def prior_outputs(self, task_id: str) -> dict[str, str]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT step_index, agent_id, output FROM task_steps
                WHERE task_id = ? AND status = ? AND output IS NOT NULL
                ORDER BY step_index
                """,
                (task_id, StepStatus.COMPLETED.value),
            ).fetchall()
        return {
            f"{row['agent_id']}:{row['step_index']}": row["output"]
            for row in rows
        }

    def create_approval(
        self,
        approval_id: str,
        task_id: str,
        step_index: int,
        tool_name: str,
        agent_id: str,
        arguments: dict[str, Any],
        *,
        ttl_seconds: int = 900,
    ) -> None:
        now = time.time()
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO approvals (
                    approval_id, task_id, step_index, tool_name, agent_id,
                    arguments_json, status, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    approval_id,
                    task_id,
                    step_index,
                    tool_name,
                    agent_id,
                    json.dumps(arguments, sort_keys=True),
                    now,
                    now + ttl_seconds,
                ),
            )

    def approval(self, approval_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
        if row is None:
            raise KeyError("Approval not found")
        result = dict(row)
        result["arguments"] = json.loads(result.pop("arguments_json"))
        return result

    def decide_approval(self, approval_id: str, decision: str) -> dict[str, Any]:
        if decision not in {"approved", "rejected"}:
            raise ValueError("Decision must be approved or rejected")
        now = time.time()
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            if row is None:
                raise KeyError("Approval not found")
            if row["status"] != "pending" or row["expires_at"] < now:
                raise ValueError("Approval is no longer pending")
            connection.execute(
                "UPDATE approvals SET status = ? WHERE approval_id = ?",
                (decision, approval_id),
            )
            connection.execute(
                "UPDATE tasks SET pending_approval_id = NULL, updated_at = ? WHERE task_id = ?",
                (now, row["task_id"]),
            )
        result = dict(row)
        result["arguments"] = json.loads(result.pop("arguments_json"))
        result["status"] = decision
        return result

    def consume_approval(self, approval_id: str) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            if row is None or row["status"] != "approved" or row["expires_at"] < time.time():
                raise ValueError("A live approved operation is required")
            changed = connection.execute(
                "UPDATE approvals SET status = 'consumed' WHERE approval_id = ? AND status = 'approved'",
                (approval_id,),
            ).rowcount
            if changed != 1:
                raise ValueError("Approval has already been consumed")
        result = dict(row)
        result["arguments"] = json.loads(result.pop("arguments_json"))
        return result

    def complete_approval(self, approval_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE approvals SET status = 'completed' WHERE approval_id = ? AND status = 'consumed'",
                (approval_id,),
            )

    def add_memory(self, memory_id: str, task_id: str, content: str) -> None:
        validate_project_text(content, max_length=8_000)
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO project_memory VALUES (?, ?, ?, ?)",
                (memory_id, task_id, content, time.time()),
            )

    def list_memory(self) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT memory_id, task_id, content, created_at
                FROM project_memory ORDER BY created_at DESC LIMIT 100
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def memory_context(self, *, max_items: int = 5, max_characters: int = 8_000) -> str:
        selected: list[str] = []
        remaining = max_characters
        for item in self.list_memory():
            content = item["content"]
            if len(selected) >= max_items:
                break
            if len(content) <= remaining:
                selected.append(content)
                remaining -= len(content)
        return "\n\n".join(selected)

    def delete_memory(self, memory_id: str) -> bool:
        with self._connect() as connection:
            changed = connection.execute(
                "DELETE FROM project_memory WHERE memory_id = ?", (memory_id,)
            ).rowcount
        return changed == 1

    def delete_task(self, task_id: str) -> bool:
        with self._connect() as connection:
            exists = connection.execute(
                "SELECT 1 FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            if exists is None:
                return False
            connection.execute("DELETE FROM project_memory WHERE task_id = ?", (task_id,))
            connection.execute("DELETE FROM approvals WHERE task_id = ?", (task_id,))
            connection.execute("DELETE FROM task_steps WHERE task_id = ?", (task_id,))
            connection.execute("DELETE FROM tasks WHERE task_id = ?", (task_id,))
        return True

    def snapshot(self, task_id: str) -> TaskSnapshot:
        with self._connect() as connection:
            task = connection.execute(
                "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            steps = connection.execute(
                "SELECT * FROM task_steps WHERE task_id = ? ORDER BY step_index",
                (task_id,),
            ).fetchall()
        if task is None:
            raise KeyError("Task not found")
        plan_steps = tuple(
            PlanStep(
                index=step["index"],
                agent_id=step["agent_id"],
                responsibility=step["responsibility"],
            )
            for step in json.loads(task["plan_json"])
        )
        return TaskSnapshot(
            task_id=task_id,
            kind=TaskKind(task["kind"]),
            status=TaskStatus(task["status"]),
            plan=TaskPlan(task_id, TaskKind(task["kind"]), plan_steps),
            steps=tuple(
                StepRecord(
                    index=row["step_index"],
                    agent_id=row["agent_id"],
                    status=StepStatus(row["status"]),
                    output=row["output"],
                    issue=row["issue"],
                )
                for row in steps
            ),
            output=task["output"],
            pending_approval_id=task["pending_approval_id"],
        )
