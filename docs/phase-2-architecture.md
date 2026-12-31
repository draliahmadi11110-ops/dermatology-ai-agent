# Phase 2 multi-agent architecture

## Scope

Phase 2 is a single-process, deterministic orchestration MVP. It adds typed task and agent-message contracts, persistent task state, a fixed planner, specialist adapters, a bounded SQLite project store, permissioned tools, and explicit approval for file and project-memory writes. It retains the Phase 1 consultation endpoint and its medical safety checks.

The agents share one configured OpenAI-compatible chat-completions provider. The MVP does not run agents in parallel, browse the web, retrieve external sources, execute shell commands, or autonomously change files. The planner selects a fixed sequence from the requested task kind; it is not an LLM planner.

## Components and responsibilities

| Component | Responsibility |
| --- | --- |
| Central orchestrator | Validates and persists a task, dispatches ordered steps, tracks state, pauses for approval, resumes approved operations, and assembles the final output. |
| Planning agent | Maps a task kind to a deterministic ordered plan and explicit step responsibilities. |
| Research agent | Produces a background synthesis from model knowledge and supplied context. It must not claim web browsing or fabricate citations. |
| Dermatology education agent | Reuses the Phase 1 non-diagnostic education flow, including emergency screening, response filtering, and clinician disclaimer. |
| Software engineering agent | Produces a software proposal. |
| Document generation agent | Drafts Markdown using the task and preceding outputs. |
| Quality assurance agent | Checks required output presence, response size, obvious sensitive-data patterns, and the existing heuristic medical safety filter. It is not factual verification or clinical review. |
| Approved-output writers | After QA passes, request approval to save the reviewed aggregate output or persist it as project memory. |
| Tool registry | Registers tools with per-agent allowlists, argument validation, and approval requirements. No general-purpose shell or network tool is registered. |
| Project store | Persists task requests, plan/step state, pending approvals, and approved notes in SQLite. |

Agents exchange immutable dataclasses (`AgentMessage`, `AgentResult`, `TaskRequest`, `TaskPlan`, and `ToolCall`) rather than calling one another directly. The orchestrator is the only dispatcher.

## Task lifecycle

1. The API authenticates a task request, validates its shape, requires explicit privacy acknowledgement, and rejects some common identifier/secret patterns. An emergency phrase match in task text routes to the dermatology safety response before any provider call and disables requested writes. Reading recent approved project notes is opt-in per task; storing the result is a separate opt-in.
2. The planner creates a fixed sequence of steps for the task kind. The orchestrator records the task and all pending steps in SQLite.
3. The orchestrator invokes each specialist with the task, bounded context, and completed prior outputs. Provider prompts explicitly constrain research and the responsible domain roles.
4. The QA step screens output presence, size, common sensitive-data patterns, and the existing medical output filter. A failed QA result marks the task failed.
5. After QA passes, the orchestrator may request a sensitive output or memory tool. It stores the exact arguments as a pending, expiring approval and pauses the task. No side effect occurs until a separate approval-key request.
6. Approval is single-use and checked against the task, agent, tool, and exact stored arguments. Rejection leaves the operation unexecuted. Successful writes resume the remaining plan.
7. Final task output and state are retrievable with the service key. Task deletion removes its step, approval, and memory records; memory items may also be deleted individually.

Supported tools are `workspace.write_file`, limited to a configured workspace and screened paths/content, and `project_memory.write`. The `project_memory.read` tool is read-only and available only to the registered agent roles. File writes use a temporary file and atomic replacement; parent/target paths are checked against the workspace. These safeguards do not make untrusted filesystem mounts safe.

## HTTP surface

All routes except `/health` require bearer authentication:

| Route | Credential | Behavior |
| --- | --- | --- |
| `POST /v2/tasks` | Service key | Create and synchronously execute a task until completion or an approval pause. |
| `GET /v2/tasks/{id}` | Service key | Return the task plan, step status, output, and pending approval ID. |
| `DELETE /v2/tasks/{id}` | Service key | Delete the task and its related persisted records. |
| `GET /v2/approvals/{id}` | Separate approval key | Inspect the exact pending tool and arguments before deciding. |
| `POST /v2/approvals/{id}` | Separate approval key | Approve or reject the exact pending operation. |
| `GET /v2/memory` | Service key | List up to 100 project-memory entries. |
| `DELETE /v2/memory/{id}` | Service key | Delete one memory entry. |

The existing `POST /v1/consultations` route is unchanged. Authentication is shared-key, not user- or tenant-scoped. Deploy behind a TLS-terminating, rate-limiting reverse proxy.

## Persistence and privacy

SQLite persists task goals, context, outputs, tool arguments awaiting approval, and project notes. On POSIX systems the store creates owner-only directories and a mode-`0600` database; an existing database directory must already be private. The data is not encrypted at rest. Acknowledgement and regular-expression checks are not sufficient to de-identify health data. Do not submit PHI, personal identifiers, or credentials. Use task deletion and memory deletion for manual cleanup; there is no automatic retention policy.

The service avoids logging request contents, API keys, paths, or model outputs. Provider requests still disclose task/consultation content to the configured provider, so its retention and privacy terms remain relevant.

## Known MVP limitations

- Model output may be inaccurate, incomplete, or unsafe despite prompts and heuristic QA.
- The QA agent does not verify citations, factual claims, code behavior, or medical correctness.
- Emergency detection and medical-output screening are incomplete heuristics.
- No images, web search, external retrieval, tool parallelism, agent-to-agent negotiation, or durable job queue are implemented.
- Task execution is synchronous inside a bounded HTTP worker; provider latency occupies that worker.
- Shared bearer keys do not identify individual users; there is no tenant isolation, per-user consent ledger, encryption at rest, automatic retention, or immutable audit log.
- The SQLite database is local to one service instance. Multi-instance coordination and concurrent distributed workers are unsupported.
- Human approval confirms an operation but does not establish that its content is safe or correct; operators must inspect the task and requested path before approval.
