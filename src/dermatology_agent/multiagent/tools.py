import os
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .contracts import ToolCall
from .memory import ProjectStore
from .privacy import validate_project_text


class ToolPermissionError(PermissionError):
    """Raised when an agent is not permitted to call a tool."""


class ApprovalRequired(PermissionError):
    """Raised when a sensitive tool is called without human approval."""


ToolHandler = Callable[[str, dict[str, Any]], dict[str, Any]]
ToolValidator = Callable[[dict[str, Any]], None]


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    allowed_agents: frozenset[str]
    requires_approval: bool
    handler: ToolHandler
    validate: ToolValidator | None = None


class ToolRegistry:
    def __init__(self, store: ProjectStore) -> None:
        self.store = store
        self._tools: dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def definitions(self) -> tuple[ToolDefinition, ...]:
        return tuple(self._tools.values())

    def request_approval(
        self,
        *,
        task_id: str,
        step_index: int,
        agent_id: str,
        call: ToolCall,
    ) -> str:
        tool = self._authorized_tool(agent_id, call.name)
        if not tool.requires_approval:
            raise ValueError("This tool does not require approval")
        if tool.validate is not None:
            tool.validate(call.arguments)
        approval_id = str(uuid.uuid4())
        self.store.create_approval(
            approval_id,
            task_id,
            step_index,
            tool.name,
            agent_id,
            call.arguments,
        )
        return approval_id

    def invoke(
        self,
        *,
        task_id: str,
        agent_id: str,
        call: ToolCall,
        approval_id: str | None = None,
    ) -> dict[str, Any]:
        tool = self._authorized_tool(agent_id, call.name)
        if tool.validate is not None:
            tool.validate(call.arguments)
        if tool.requires_approval:
            if approval_id is None:
                raise ApprovalRequired(f"Tool {tool.name} requires human approval")
            approval = self.store.consume_approval(approval_id)
            if (
                approval["task_id"] != task_id
                or approval["tool_name"] != tool.name
                or approval["agent_id"] != agent_id
                or approval["arguments"] != call.arguments
            ):
                raise ToolPermissionError("Approval does not match the requested operation")
            result = tool.handler(task_id, approval["arguments"])
            self.store.complete_approval(approval_id)
            return result
        return tool.handler(task_id, call.arguments)

    def execute_approved(self, approval_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
        approval = self.store.approval(approval_id)
        call = ToolCall(approval["tool_name"], approval["arguments"])
        result = self.invoke(
            task_id=approval["task_id"],
            agent_id=approval["agent_id"],
            call=call,
            approval_id=approval_id,
        )
        return approval, result

    def _authorized_tool(self, agent_id: str, name: str) -> ToolDefinition:
        tool = self._tools.get(name)
        if tool is None or agent_id not in tool.allowed_agents:
            raise ToolPermissionError("Agent is not permitted to invoke this tool")
        return tool


def register_project_tools(
    registry: ToolRegistry,
    *,
    store: ProjectStore,
    workspace: str | Path,
) -> None:
    workspace_root = Path(workspace).expanduser().resolve()

    def validate_file_write(arguments: dict[str, Any]) -> None:
        relative = arguments.get("path")
        content = arguments.get("content")
        if not isinstance(relative, str) or not isinstance(content, str):
            raise ValueError("File writes require a relative path and text content")
        if (
            not relative
            or len(relative) > 240
            or "\\" in relative
            or any(ord(character) < 32 for character in relative)
        ):
            raise ValueError("File path is invalid or too long")
        validate_project_text(content, max_length=100_000)
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise ValueError("File path must stay inside the configured workspace")
        if any(
            part == ".git"
            or part == ".ssh"
            or part.startswith(".env")
            or part.endswith((".key", ".pem"))
            or "credential" in part.casefold()
            or "secret" in part.casefold()
            for part in relative_path.parts
        ):
            raise ValueError("Sensitive configuration paths cannot be written by an agent")
        target = workspace_root / relative_path
        if target.is_symlink():
            raise ValueError("Refusing to replace a symbolic link")
        if not target.parent.resolve().is_relative_to(workspace_root):
            raise ValueError("File path escapes the configured workspace")

    def write_workspace_file(
        task_id: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        validate_file_write(arguments)
        relative = arguments["path"]
        content = arguments["content"]
        relative_path = Path(relative)
        target = workspace_root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        resolved_parent = target.parent.resolve()
        if not resolved_parent.is_relative_to(workspace_root):
            raise ValueError("File path escapes the configured workspace")
        if target.is_symlink():
            raise ValueError("Refusing to replace a symbolic link")
        resolved_target = target.resolve()
        if not resolved_target.is_relative_to(workspace_root):
            raise ValueError("File path escapes the configured workspace")

        descriptor, temporary_name = tempfile.mkstemp(
            prefix=".agent-write-",
            dir=resolved_parent,
            text=True,
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as output_file:
                output_file.write(content)
                output_file.flush()
                os.fsync(output_file.fileno())
            os.chmod(temporary_name, 0o600)
            os.replace(temporary_name, resolved_target)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)
        return {"path": relative_path.as_posix(), "bytes_written": len(content.encode("utf-8"))}

    def write_project_memory(
        task_id: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        content = arguments.get("content")
        if not isinstance(content, str):
            raise ValueError("Memory writes require text content")
        memory_id = str(uuid.uuid4())
        store.add_memory(memory_id, task_id, content)
        return {"memory_id": memory_id, "stored": True}

    def validate_memory_write(arguments: dict[str, Any]) -> None:
        content = arguments.get("content")
        if not isinstance(content, str):
            raise ValueError("Memory writes require text content")
        validate_project_text(content, max_length=8_000)

    def read_project_memory(
        task_id: str,
        arguments: dict[str, Any],
    ) -> dict[str, Any]:
        return {"items": store.list_memory()}

    registry.register(
        ToolDefinition(
            name="workspace.write_file",
            allowed_agents=frozenset({"workspace_writer"}),
            requires_approval=True,
            handler=write_workspace_file,
            validate=validate_file_write,
        )
    )
    registry.register(
        ToolDefinition(
            name="project_memory.write",
            allowed_agents=frozenset({"memory_writer"}),
            requires_approval=True,
            handler=write_project_memory,
            validate=validate_memory_write,
        )
    )
    registry.register(
        ToolDefinition(
            name="project_memory.read",
            allowed_agents=frozenset(
                {
                    "research",
                    "dermatology_education",
                    "software_engineering",
                    "document_generation",
                    "quality_assurance",
                    "memory_writer",
                }
            ),
            requires_approval=False,
            handler=read_project_memory,
        )
    )
