import base64
import hashlib
import hmac
import json
import os
import secrets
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
from .privacy import validate_project_id, validate_project_text


class ProjectStore:
    """Private local SQLite persistence for task state and approved project notes."""

    def __init__(
        self, path: str | Path, *, encryption_key: str | None = None
    ) -> None:
        if encryption_key is not None and len(encryption_key) < 32:
            raise ValueError("Memory encryption key must contain at least 32 characters")
        self._enc_key = self._mac_key = None
        if encryption_key:
            master = hashlib.sha256(encryption_key.encode("utf-8")).digest()
            self._enc_key = hmac.new(
                master, b"dermatology-agent-memory-v1:enc", hashlib.sha256
            ).digest()
            self._mac_key = hmac.new(
                master, b"dermatology-agent-memory-v1:mac", hashlib.sha256
            ).digest()
        requested_path = Path(path).expanduser()
        if os.name == "posix" and (
            requested_path.is_symlink() or requested_path.parent.is_symlink()
        ):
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

    # -- optional field-level authenticated encryption (stdlib only) --
    # Construction: HKDF-style key separation via HMAC-SHA256, a fresh
    # 16-byte nonce per value, HMAC-SHA256 counter-mode keystream, and
    # encrypt-then-MAC. This protects stored text at rest when a key is
    # configured; ids, kinds, statuses and timestamps remain plaintext
    # metadata. Without a key, values are stored as plaintext (legacy).
    def _encrypt(self, value: str | None) -> str | None:
        if value is None or self._enc_key is None:
            return value
        nonce = secrets.token_bytes(16)
        plaintext = value.encode("utf-8")
        keystream = b"".join(
            hmac.new(
                self._enc_key, nonce + counter.to_bytes(4, "big"), hashlib.sha256
            ).digest()
            for counter in range((len(plaintext) + 31) // 32)
        )
        ciphertext = bytes(a ^ b for a, b in zip(plaintext, keystream))
        tag = hmac.new(self._mac_key, nonce + ciphertext, hashlib.sha256).digest()
        return "enc:v1:" + base64.b64encode(nonce + ciphertext + tag).decode("ascii")

    def _decrypt(self, value: str | None) -> str | None:
        if value is None or not value.startswith("enc:v1:"):
            return value
        if self._enc_key is None:
            raise ValueError("Memory encryption key is required to read this database")
        try:
            blob = base64.b64decode(value[7:], validate=True)
        except ValueError as error:
            raise ValueError("Stored encrypted value is corrupt") from error
        if len(blob) < 48:
            raise ValueError("Stored encrypted value is corrupt")
        nonce, ciphertext, tag = blob[:16], blob[16:-32], blob[-32:]
        expected = hmac.new(self._mac_key, nonce + ciphertext, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, expected):
            raise ValueError("Stored encrypted value failed authentication")
        keystream = b"".join(
            hmac.new(
                self._enc_key, nonce + counter.to_bytes(4, "big"), hashlib.sha256
            ).digest()
            for counter in range((len(ciphertext) + 31) // 32)
        )
        return bytes(a ^ b for a, b in zip(ciphertext, keystream)).decode("utf-8")

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=5)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 5000")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA secure_delete = ON")
        connection.execute("PRAGMA temp_store = MEMORY")
        connection.execute("PRAGMA journal_mode = DELETE")
        connection.execute("PRAGMA synchronous = FULL")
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
            for table in ("tasks", "project_memory"):
                columns = {
                    row[1]
                    for row in connection.execute(f"PRAGMA table_info({table})")
                }
                if "project_id" not in columns:
                    connection.execute(
                        f"ALTER TABLE {table} ADD COLUMN project_id "
                        "TEXT NOT NULL DEFAULT 'default'"
                    )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_memory_project "
                "ON project_memory(project_id, created_at)"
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
                    status, created_at, updated_at, project_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    request.kind.value,
                    self._encrypt(request.goal),
                    self._encrypt(json.dumps(request.context, sort_keys=True)),
                    self._encrypt(json.dumps(
                        {
                            "output_path": request.output_path,
                            "remember_result": request.remember_result,
                            "use_project_memory": request.use_project_memory,
                            "privacy_acknowledged": request.privacy_acknowledged,
                        },
                        sort_keys=True,
                    )),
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
                    validate_project_id(request.project_id),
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
        request_options = json.loads(self._decrypt(row["request_json"]))
        return TaskRequest(
            kind=TaskKind(row["kind"]),
            goal=self._decrypt(row["goal"]),
            context=json.loads(self._decrypt(row["context_json"])),
            project_id=row["project_id"],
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
                    self._encrypt(output),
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
                (status.value, self._encrypt(output), self._encrypt(issue), task_id, step.index),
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
            f"{row['agent_id']}:{row['step_index']}": self._decrypt(row["output"])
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
                    self._encrypt(json.dumps(arguments, sort_keys=True)),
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
        result["arguments"] = json.loads(self._decrypt(result.pop("arguments_json")))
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
            changed = connection.execute(
                "UPDATE approvals SET status = ? WHERE approval_id = ? "
                "AND status = 'pending' AND expires_at >= ?",
                (decision, approval_id, now),
            ).rowcount
            if changed != 1:
                raise ValueError("Approval is no longer pending")
            connection.execute(
                "UPDATE tasks SET pending_approval_id = NULL, updated_at = ? WHERE task_id = ?",
                (now, row["task_id"]),
            )
        result = dict(row)
        result["arguments"] = json.loads(self._decrypt(result.pop("arguments_json")))
        result["status"] = decision
        return result

    def consume_approval(
        self,
        approval_id: str,
        *,
        expected_task_id: str | None = None,
        expected_tool_name: str | None = None,
        expected_agent_id: str | None = None,
        expected_arguments: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
            if row is None or row["status"] != "approved" or row["expires_at"] < time.time():
                raise ValueError("A live approved operation is required")
            arguments = json.loads(self._decrypt(row["arguments_json"]))
            # A mismatched call must not burn the single-use approval.
            if (
                (expected_task_id is not None and row["task_id"] != expected_task_id)
                or (expected_tool_name is not None and row["tool_name"] != expected_tool_name)
                or (expected_agent_id is not None and row["agent_id"] != expected_agent_id)
                or (expected_arguments is not None and arguments != expected_arguments)
            ):
                raise ValueError("Approval does not match the requested operation")
            changed = connection.execute(
                "UPDATE approvals SET status = 'consumed' WHERE approval_id = ? "
                "AND status = 'approved' AND expires_at >= ?",
                (approval_id, time.time()),
            ).rowcount
            if changed != 1:
                raise ValueError("Approval has already been consumed")
        result = dict(row)
        result.pop("arguments_json")
        result["arguments"] = arguments
        return result

    def complete_approval(self, approval_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "UPDATE approvals SET status = 'completed' WHERE approval_id = ? AND status = 'consumed'",
                (approval_id,),
            )

    def add_memory(
        self, memory_id: str, task_id: str, content: str, *, project_id: str = "default"
    ) -> None:
        validate_project_text(content, max_length=8_000)
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO project_memory "
                "(memory_id, task_id, content, created_at, project_id) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    memory_id,
                    task_id,
                    self._encrypt(content),
                    time.time(),
                    validate_project_id(project_id),
                ),
            )

    def list_memory(self, project_id: str = "default") -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT memory_id, task_id, content, created_at, project_id
                FROM project_memory WHERE project_id = ?
                ORDER BY created_at DESC LIMIT 100
                """,
                (validate_project_id(project_id),),
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["content"] = self._decrypt(item["content"])
            items.append(item)
        return items


    @staticmethod
    def _bounded_limit(limit: int) -> int:
        if not isinstance(limit, int) or isinstance(limit, bool):
            raise ValueError("limit must be an integer")
        return max(1, min(limit, 100))

    def list_tasks(self, *, limit: int = 50, project_id: str | None = None) -> list[dict[str, Any]]:
        """Recent task metadata for the dashboard (goal text truncated)."""
        limit = self._bounded_limit(limit)
        query = ("SELECT task_id, kind, goal, status, pending_approval_id, "
                 "created_at, updated_at, project_id FROM tasks")
        params: tuple[Any, ...] = ()
        if project_id is not None:
            query += " WHERE project_id = ?"
            params = (validate_project_id(project_id),)
        query += " ORDER BY updated_at DESC LIMIT ?"
        with self._connect() as connection:
            rows = connection.execute(query, (*params, limit)).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            goal = self._decrypt(item.pop("goal")) or ""
            item["goal_preview"] = goal[:200]
            items.append(item)
        return items

    def list_pending_approvals(self, *, limit: int = 50) -> list[dict[str, Any]]:
        """Live pending approvals, newest first, arguments included."""
        limit = self._bounded_limit(limit)
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM approvals WHERE status = 'pending' "
                "AND expires_at >= ? ORDER BY created_at DESC LIMIT ?",
                (time.time(), limit),
            ).fetchall()
        items = []
        for row in rows:
            item = dict(row)
            item["arguments"] = json.loads(self._decrypt(item.pop("arguments_json")))
            items.append(item)
        return items

    def list_memory_metadata(self, project_id: str = "default", *, limit: int = 50) -> list[dict[str, Any]]:
        """Memory metadata only: no content leaves the store here."""
        limit = self._bounded_limit(limit)
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT memory_id, task_id, created_at, project_id, "
                "LENGTH(content) AS stored_chars FROM project_memory "
                "WHERE project_id = ? ORDER BY created_at DESC LIMIT ?",
                (validate_project_id(project_id), limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def dashboard_counts(self) -> dict[str, Any]:
        now = time.time()
        with self._connect() as connection:
            task_rows = connection.execute(
                "SELECT status, COUNT(*) AS n FROM tasks GROUP BY status"
            ).fetchall()
            pending = connection.execute(
                "SELECT COUNT(*) AS n FROM approvals WHERE status = 'pending' "
                "AND expires_at >= ?", (now,),
            ).fetchone()["n"]
            memory_items = connection.execute(
                "SELECT COUNT(*) AS n FROM project_memory"
            ).fetchone()["n"]
            projects = connection.execute(
                "SELECT COUNT(DISTINCT project_id) AS n FROM tasks"
            ).fetchone()["n"]
        return {
            "tasks_by_status": {row["status"]: row["n"] for row in task_rows},
            "pending_approvals": pending,
            "memory_items": memory_items,
            "projects": projects,
        }

    def memory_context(
        self, project_id: str = "default", *, max_items: int = 5, max_characters: int = 8_000
    ) -> str:
        selected: list[str] = []
        remaining = max_characters
        for item in self.list_memory(project_id):
            content = item["content"]
            if len(selected) >= max_items:
                break
            if len(content) <= remaining:
                selected.append(content)
                remaining -= len(content)
        return "\n\n".join(selected)

    def delete_memory(
        self, memory_id: str, *, project_id: str | None = None
    ) -> bool:
        with self._connect() as connection:
            if project_id is None:
                changed = connection.execute(
                    "DELETE FROM project_memory WHERE memory_id = ?", (memory_id,)
                ).rowcount
            else:
                changed = connection.execute(
                    "DELETE FROM project_memory WHERE memory_id = ? AND project_id = ?",
                    (memory_id, validate_project_id(project_id)),
                ).rowcount
        if changed == 1:
            self._vacuum()
        return changed == 1

    def _vacuum(self) -> None:
        # Reclaim freed pages so deleted text does not linger in the file.
        connection = self._connect()
        try:
            connection.execute("VACUUM")
        finally:
            connection.close()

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
        self._vacuum()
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
                    output=self._decrypt(row["output"]),
                    issue=self._decrypt(row["issue"]),
                )
                for row in steps
            ),
            output=self._decrypt(task["output"]),
            pending_approval_id=task["pending_approval_id"],
            project_id=task["project_id"],
        )
