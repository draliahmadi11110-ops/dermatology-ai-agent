from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TaskKind(str, Enum):
    RESEARCH = "research"
    DERMATOLOGY_EDUCATION = "dermatology_education"
    SOFTWARE_ENGINEERING = "software_engineering"
    DOCUMENT_GENERATION = "document_generation"
    MULTI_AGENT = "multi_agent"


class TaskStatus(str, Enum):
    PLANNED = "planned"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    REJECTED = "rejected"
    FAILED = "failed"


class StepStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    REJECTED = "rejected"
    FAILED = "failed"


@dataclass(frozen=True)
class TaskRequest:
    kind: TaskKind
    goal: str
    context: dict[str, str] = field(default_factory=dict)
    project_id: str = "default"
    output_path: str | None = None
    remember_result: bool = False
    use_project_memory: bool = False
    privacy_acknowledged: bool = False


@dataclass(frozen=True)
class PlanStep:
    index: int
    agent_id: str
    responsibility: str


@dataclass(frozen=True)
class TaskPlan:
    task_id: str
    kind: TaskKind
    steps: tuple[PlanStep, ...]


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class AgentMessage:
    task_id: str
    kind: TaskKind
    goal: str
    context: dict[str, str]
    prior_outputs: dict[str, str]
    output_path: str | None = None
    remember_result: bool = False


@dataclass(frozen=True)
class AgentResult:
    agent_id: str
    content: str
    accepted: bool = True
    issues: tuple[str, ...] = ()
    tool_call: ToolCall | None = None


@dataclass(frozen=True)
class StepRecord:
    index: int
    agent_id: str
    status: StepStatus
    output: str | None = None
    issue: str | None = None


@dataclass(frozen=True)
class TaskSnapshot:
    task_id: str
    kind: TaskKind
    status: TaskStatus
    plan: TaskPlan
    steps: tuple[StepRecord, ...]
    output: str | None = None
    pending_approval_id: str | None = None
    project_id: str = "default"

