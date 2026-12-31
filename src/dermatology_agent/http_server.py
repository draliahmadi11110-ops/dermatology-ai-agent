import hmac
import json
import logging
import re
import time
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
from typing import Any
from urllib.parse import parse_qs, urlsplit

from .agent import DermatologyEducationAgent
from .dashboard import DASHBOARD_HTML
from .pwa import ICON_ROUTES, MANIFEST_JSON, OFFLINE_HTML, SERVICE_WORKER_JS, icon_png
from .config import ConfigurationError, Settings
from .errors import ProviderNotConfigured, ProviderTimeout, ProviderUnavailable
from .multiagent.contracts import (
    StepRecord,
    TaskKind,
    TaskRequest,
    TaskSnapshot,
    TaskStatus,
)
from .multiagent.memory import ProjectStore
from .multiagent.orchestrator import MultiAgentOrchestrator
from .multiagent.privacy import validate_project_id
from .provider import ChatCompletionsProvider

logger = logging.getLogger(__name__)
MAX_QUESTION_LENGTH = 4_000
TASK_ID_PATTERN = re.compile(r"/v2/tasks/([0-9a-f-]{36})")
APPROVAL_ID_PATTERN = re.compile(r"/v2/approvals/([0-9a-f-]{36})")
MEMORY_ID_PATTERN = re.compile(r"/v2/memory/([0-9a-f-]{36})")


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    def __init__(
        self,
        server_address: tuple[str, int],
        request_handler: type[BaseHTTPRequestHandler],
        *,
        max_workers: int = 32,
        client_read_timeout_seconds: int = 10,
    ) -> None:
        self._worker_slots = BoundedSemaphore(max_workers)
        self._client_read_timeout_seconds = client_read_timeout_seconds
        super().__init__(server_address, request_handler)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._worker_slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            request.settimeout(self._client_read_timeout_seconds)
            super().process_request(request, client_address)
        except Exception:
            self._worker_slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._worker_slots.release()


def make_handler(settings: Settings) -> type[BaseHTTPRequestHandler]:
    if len(settings.service_api_key) < 32:
        raise ConfigurationError(
            "A service API key of at least 32 characters is required"
        )
    if len(settings.approval_api_key) < 32:
        raise ConfigurationError(
            "A separate approval API key of at least 32 characters is required"
        )
    if hmac.compare_digest(settings.service_api_key, settings.approval_api_key):
        raise ConfigurationError(
            "Service and approval API keys must be different"
        )
    provider = (
        ChatCompletionsProvider(
            base_url=settings.base_url,
            model=settings.model,
            api_key=settings.api_key,
            timeout_seconds=settings.timeout_seconds,
        )
        if settings.api_key
        else None
    )
    agent = DermatologyEducationAgent(provider)
    store = ProjectStore(
        settings.memory_path, encryption_key=settings.memory_encryption_key
    )
    orchestrator = MultiAgentOrchestrator(
        provider=provider,
        store=store,
        workspace=settings.workspace_path,
        github_token=settings.github_token,
        research_allowed_hosts=settings.research_allowed_hosts,
    )

    class RequestHandler(BaseHTTPRequestHandler):
        server_version = "DermatologyEducationAgent/1.0"
        sys_version = ""

        def handle_expect_100(self) -> bool:
            self._error(
                HTTPStatus.EXPECTATION_FAILED,
                "expectation_failed",
                "Expect: 100-continue is not supported",
            )
            return False

        def _method_not_allowed(self) -> None:
            self._error(
                HTTPStatus.METHOD_NOT_ALLOWED,
                "method_not_allowed",
                "Method not allowed",
            )

        do_PUT = _method_not_allowed
        do_PATCH = _method_not_allowed
        do_OPTIONS = _method_not_allowed

        def do_GET(self) -> None:
            if self.path in {"/", "/dashboard"}:
                self._send_html(DASHBOARD_HTML)
                return
            if self.path == "/offline":
                self._send_html(OFFLINE_HTML)
                return
            if self.path == "/manifest.webmanifest":
                self._send_bytes(
                    MANIFEST_JSON.encode("utf-8"),
                    "application/manifest+json; charset=utf-8",
                    "public, max-age=3600",
                )
                return
            if self.path == "/sw.js":
                self._send_bytes(
                    SERVICE_WORKER_JS.encode("utf-8"),
                    "application/javascript; charset=utf-8",
                    "no-cache",
                    extra_headers={"Service-Worker-Allowed": "/"},
                )
                return
            if self.path in ICON_ROUTES:
                size, maskable = ICON_ROUTES[self.path]
                self._send_bytes(
                    icon_png(size, maskable),
                    "image/png",
                    "public, max-age=86400",
                )
                return
            if self.path == "/health":
                self._send_json(
                    HTTPStatus.OK,
                    {"status": "ok", "model_configured": provider is not None},
                )
                return
            approval_match = APPROVAL_ID_PATTERN.fullmatch(self.path)
            if approval_match:
                if not self._is_authorized(settings.approval_api_key):
                    self._unauthorized()
                    return
                try:
                    approval = store.approval(approval_match.group(1))
                except KeyError:
                    self._error(
                        HTTPStatus.NOT_FOUND,
                        "not_found",
                        "Approval not found",
                    )
                    return
                if (
                    approval["status"] != "pending"
                    or approval["expires_at"] < time.time()
                ):
                    self._error(
                        HTTPStatus.CONFLICT,
                        "approval_unavailable",
                        "Approval is no longer pending or has expired",
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "approval_id": approval["approval_id"],
                        "task_id": approval["task_id"],
                        "agent_id": approval["agent_id"],
                        "tool_name": approval["tool_name"],
                        "arguments": approval["arguments"],
                        "expires_at": approval["expires_at"],
                    },
                )
                return
            parsed = urlsplit(self.path)
            if parsed.path == "/v2/approvals":
                if not self._is_authorized(settings.approval_api_key):
                    self._unauthorized()
                    return
                limit = self._limit_param(parsed.query)
                if limit is None:
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"items": store.list_pending_approvals(limit=limit)},
                )
                return
            if not self._is_authorized(settings.service_api_key):
                self._unauthorized()
                return
            if parsed.path == "/v2/dashboard/status":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "status": "ok",
                        "model_configured": provider is not None,
                        "counts": store.dashboard_counts(),
                        "agents": sorted(orchestrator.agents),
                        "tools": [
                            {
                                "name": tool.name,
                                "requires_approval": tool.requires_approval,
                                "allowed_agents": sorted(tool.allowed_agents),
                            }
                            for tool in orchestrator.tools.definitions()
                        ],
                        "qa": {
                            "status": "not_run_in_service",
                            "note": (
                                "QA/test runs are approval-gated tools "
                                "(qa.run_tests, qa.compile); the dashboard "
                                "does not execute tests."
                            ),
                        },
                    },
                )
                return
            if parsed.path == "/v2/tasks":
                limit = self._limit_param(parsed.query)
                if limit is None:
                    return
                project_values = parse_qs(parsed.query).get("project_id")
                try:
                    project_id = (
                        validate_project_id(project_values[0])
                        if project_values
                        else None
                    )
                except ValueError:
                    self._error(
                        HTTPStatus.BAD_REQUEST, "invalid_project", "Invalid project_id"
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {"items": store.list_tasks(limit=limit, project_id=project_id)},
                )
                return
            if parsed.path == "/v2/memory/metadata":
                limit = self._limit_param(parsed.query)
                if limit is None:
                    return
                try:
                    project_id = validate_project_id(
                        parse_qs(parsed.query).get("project_id", ["default"])[0]
                    )
                except ValueError:
                    self._error(
                        HTTPStatus.BAD_REQUEST, "invalid_project", "Invalid project_id"
                    )
                    return
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "items": store.list_memory_metadata(
                            project_id, limit=limit
                        )
                    },
                )
                return
            task_match = TASK_ID_PATTERN.fullmatch(self.path)
            if task_match:
                try:
                    snapshot = orchestrator.get_task(task_match.group(1))
                except KeyError:
                    self._error(HTTPStatus.NOT_FOUND, "not_found", "Task not found")
                    return
                self._send_json(HTTPStatus.OK, _snapshot_payload(snapshot))
                return
            if parsed.path == "/v2/memory":
                try:
                    project_id = validate_project_id(
                        parse_qs(parsed.query).get("project_id", ["default"])[0]
                    )
                except ValueError:
                    self._error(
                        HTTPStatus.BAD_REQUEST, "invalid_project", "Invalid project_id"
                    )
                    return
                self._send_json(
                    HTTPStatus.OK, {"items": store.list_memory(project_id)}
                )
                return
            self._error(HTTPStatus.NOT_FOUND, "not_found", "Route not found")

        def do_POST(self) -> None:
            if self.path == "/v2/tasks":
                if not self._is_authorized(settings.service_api_key):
                    self._unauthorized()
                    return
                payload = self._read_json()
                if payload is None:
                    return
                self._create_task(payload)
                return
            approval_match = APPROVAL_ID_PATTERN.fullmatch(self.path)
            if approval_match:
                if not self._is_authorized(settings.approval_api_key):
                    self._unauthorized()
                    return
                payload = self._read_json()
                if payload is None:
                    return
                decision = payload.get("decision")
                if not isinstance(decision, str) or decision not in {
                    "approved",
                    "rejected",
                }:
                    self._error(
                        HTTPStatus.BAD_REQUEST,
                        "invalid_decision",
                        "decision must be approved or rejected",
                    )
                    return
                try:
                    approval_task_id = store.approval(approval_match.group(1))[
                        "task_id"
                    ]
                except KeyError:
                    self._error(
                        HTTPStatus.NOT_FOUND,
                        "not_found",
                        "Approval not found",
                    )
                    return
                try:
                    snapshot = orchestrator.decide_approval(
                        approval_match.group(1),
                        decision,
                    )
                except KeyError:
                    self._error(
                        HTTPStatus.NOT_FOUND,
                        "not_found",
                        "Approval not found",
                    )
                    return
                except ValueError:
                    self._error(
                        HTTPStatus.CONFLICT,
                        "approval_unavailable",
                        "Approval is no longer pending or has expired",
                    )
                    return
                except (PermissionError, OSError, ProviderNotConfigured):
                    self._error(
                        HTTPStatus.CONFLICT,
                        "operation_failed",
                        "The approved operation could not be completed",
                    )
                    return
                except ProviderTimeout:
                    self._error(
                        HTTPStatus.GATEWAY_TIMEOUT,
                        "model_timeout",
                        "Model provider timed out",
                        task_id=approval_task_id,
                    )
                    return
                except ProviderUnavailable:
                    self._error(
                        HTTPStatus.BAD_GATEWAY,
                        "model_unavailable",
                        "Model provider is unavailable",
                        task_id=approval_task_id,
                    )
                    return
                self._send_json(HTTPStatus.OK, _snapshot_payload(snapshot))
                return
            if self.path != "/v1/consultations":
                self._error(HTTPStatus.NOT_FOUND, "not_found", "Route not found")
                return
            if not self._is_authorized(settings.service_api_key):
                self._unauthorized()
                return
            payload = self._read_json()
            if payload is None:
                return
            question = payload.get("question")
            if not isinstance(question, str) or not question.strip():
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_question",
                    "question must be a non-empty string",
                )
                return
            question = question.strip()
            if len(question) > MAX_QUESTION_LENGTH:
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "question_too_long",
                    f"question must be at most {MAX_QUESTION_LENGTH} characters",
                )
                return

            try:
                consultation = agent.consult(question)
            except ProviderNotConfigured:
                self._send_json(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    {
                        "error": {
                            "code": "model_not_configured",
                            "message": "Model provider is not configured",
                        }
                    },
                )
                return
            except ProviderTimeout:
                self._send_json(
                    HTTPStatus.GATEWAY_TIMEOUT,
                    {
                        "error": {
                            "code": "model_timeout",
                            "message": "Model provider timed out",
                        }
                    },
                )
                return
            except ProviderUnavailable:
                logger.exception("Model provider failed")
                self._send_json(
                    HTTPStatus.BAD_GATEWAY,
                    {
                        "error": {
                            "code": "model_unavailable",
                            "message": "Model provider is unavailable",
                        }
                    },
                )
                return

            self._send_json(
                HTTPStatus.OK,
                {
                    "request_id": consultation.request_id,
                    "response": consultation.response,
                    "safety_level": consultation.safety_level,
                },
            )

        def do_DELETE(self) -> None:
            if not self._is_authorized(settings.service_api_key):
                self._unauthorized()
                return
            task_match = TASK_ID_PATTERN.fullmatch(self.path)
            if task_match:
                if not store.delete_task(task_match.group(1)):
                    self._error(HTTPStatus.NOT_FOUND, "not_found", "Task not found")
                    return
                self.send_response(HTTPStatus.NO_CONTENT)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            parsed = urlsplit(self.path)
            memory_match = MEMORY_ID_PATTERN.fullmatch(parsed.path)
            if memory_match:
                project_values = parse_qs(parsed.query).get("project_id")
                try:
                    project_id = (
                        validate_project_id(project_values[0])
                        if project_values
                        else None
                    )
                except ValueError:
                    self._error(
                        HTTPStatus.BAD_REQUEST, "invalid_project", "Invalid project_id"
                    )
                    return
                if not store.delete_memory(
                    memory_match.group(1), project_id=project_id
                ):
                    self._error(HTTPStatus.NOT_FOUND, "not_found", "Memory item not found")
                    return
                self.send_response(HTTPStatus.NO_CONTENT)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            self._error(HTTPStatus.NOT_FOUND, "not_found", "Route not found")

        def log_message(self, format_string: str, *args: Any) -> None:
            logger.info("HTTP request handling event")

        def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
            logger.info("HTTP method=%s status=%s", self.command or "-", code)

        def _is_authorized(self, expected_key: str) -> bool:
            scheme, separator, token = self.headers.get(
                "Authorization", ""
            ).partition(" ")
            return (
                scheme.casefold() == "bearer"
                and bool(separator)
                and hmac.compare_digest(
                    token.encode("utf-8"),
                    expected_key.encode("utf-8"),
                )
            )

        def _unauthorized(self) -> None:
            self.close_connection = True
            self._error(
                HTTPStatus.UNAUTHORIZED,
                "unauthorized",
                "A valid bearer token is required",
                headers={
                    "WWW-Authenticate": "Bearer",
                    "Connection": "close",
                },
            )

        def _read_json(self) -> dict[str, Any] | None:
            if (
                self.headers.get("Transfer-Encoding") is not None
                or len(self.headers.get_all("Content-Length", [])) > 1
            ):
                self.close_connection = True
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_request",
                    "Ambiguous request framing is not accepted",
                )
                return None
            if self.headers.get_content_type() != "application/json":
                self._error(
                    HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                    "unsupported_media_type",
                    "Content-Type must be application/json",
                )
                return None
            try:
                body_length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                body_length = 0
            if body_length < 1:
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_request",
                    "Request body is required",
                )
                return None
            if body_length > settings.max_request_bytes:
                self._error(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    "request_too_large",
                    "Request body is too large",
                )
                return None
            try:
                payload = json.loads(self.rfile.read(body_length))
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_json",
                    "Request body must be valid JSON",
                )
                return None
            if not isinstance(payload, dict):
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_request",
                    "Expected a JSON object",
                )
                return None
            return payload

        def _create_task(self, payload: dict[str, Any]) -> None:
            kind = payload.get("kind")
            goal = payload.get("goal")
            context = payload.get("context", {})
            output_path = payload.get("output_path")
            remember_result = payload.get("remember_result", False)
            use_project_memory = payload.get("use_project_memory", False)
            privacy_acknowledged = payload.get("privacy_acknowledged")
            project_id = payload.get("project_id", "default")
            if not isinstance(kind, str) or not isinstance(goal, str):
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_task",
                    "kind and goal must be strings",
                )
                return
            if not isinstance(context, dict) or any(
                not isinstance(key, str) or not isinstance(value, str)
                for key, value in context.items()
            ):
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_task",
                    "context must be an object containing only string values",
                )
                return
            if output_path is not None and not isinstance(output_path, str):
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_task",
                    "output_path must be a string",
                )
                return
            if not isinstance(project_id, str):
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_task",
                    "project_id must be a string",
                )
                return
            if (
                not isinstance(remember_result, bool)
                or not isinstance(use_project_memory, bool)
                or not isinstance(privacy_acknowledged, bool)
            ):
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_task",
                    "memory options and privacy_acknowledged must be booleans",
                )
                return
            try:
                request = TaskRequest(
                    kind=TaskKind(kind),
                    goal=goal,
                    context=context,
                    output_path=output_path,
                    remember_result=remember_result,
                    use_project_memory=use_project_memory,
                    privacy_acknowledged=privacy_acknowledged,
                    project_id=project_id,
                )
                task_id = str(uuid.uuid4())
                snapshot = orchestrator.create_task(request, task_id=task_id)
            except ValueError:
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_task",
                    "Task request is invalid or contains disallowed private information",
                )
                return
            except ProviderNotConfigured:
                self._error(
                    HTTPStatus.SERVICE_UNAVAILABLE,
                    "model_not_configured",
                    "Model provider is not configured",
                    task_id=task_id,
                )
                return
            except ProviderTimeout:
                self._error(
                    HTTPStatus.GATEWAY_TIMEOUT,
                    "model_timeout",
                    "Model provider timed out",
                    task_id=task_id,
                )
                return
            except ProviderUnavailable:
                self._error(
                    HTTPStatus.BAD_GATEWAY,
                    "model_unavailable",
                    "Model provider is unavailable",
                    task_id=task_id,
                )
                return
            status = (
                HTTPStatus.ACCEPTED
                if snapshot.status == TaskStatus.WAITING_APPROVAL
                else HTTPStatus.UNPROCESSABLE_ENTITY
                if snapshot.status == TaskStatus.FAILED
                else HTTPStatus.CREATED
            )
            self._send_json(status, _snapshot_payload(snapshot))


        def _limit_param(self, query: str) -> int | None:
            raw = parse_qs(query).get("limit", ["50"])[0]
            try:
                limit = int(raw)
            except ValueError:
                limit = 0
            if not 1 <= limit <= 100:
                self._error(
                    HTTPStatus.BAD_REQUEST,
                    "invalid_limit",
                    "limit must be an integer between 1 and 100",
                )
                return None
            return limit

        def _send_html(self, html: str) -> None:
            encoded = html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; "
                "style-src 'unsafe-inline'; connect-src 'self'; "
                "img-src 'self'; manifest-src 'self'; worker-src 'self'; "
                "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            )
            self.send_header(
                "Permissions-Policy",
                "camera=(), microphone=(), geolocation=()",
            )
            self.end_headers()
            self.wfile.write(encoded)

        def _send_bytes(
            self,
            encoded: bytes,
            content_type: str,
            cache_control: str,
            extra_headers: dict[str, str] | None = None,
        ) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", cache_control)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            for name, value in (extra_headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(encoded)

        def _error(
            self,
            status: HTTPStatus,
            code: str,
            message: str,
            *,
            headers: dict[str, str] | None = None,
            task_id: str | None = None,
        ) -> None:
            error: dict[str, Any] = {"code": code, "message": message}
            if task_id is not None:
                error["task_id"] = task_id
            self._send_json(
                status,
                {"error": error},
                headers=headers,
            )

        def _send_json(
            self,
            status: HTTPStatus,
            payload: dict[str, Any],
            headers: dict[str, str] | None = None,
        ) -> None:
            encoded = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(encoded)

    return RequestHandler


def _snapshot_payload(snapshot: TaskSnapshot) -> dict[str, Any]:
    return {
        "task_id": snapshot.task_id,
        "kind": snapshot.kind.value,
        "status": snapshot.status.value,
        "plan": [
            {
                "index": step.index,
                "agent_id": step.agent_id,
                "responsibility": step.responsibility,
            }
            for step in snapshot.plan.steps
        ],
        "steps": [_step_payload(step) for step in snapshot.steps],
        "output": snapshot.output,
        "pending_approval_id": snapshot.pending_approval_id,
        "project_id": snapshot.project_id,
    }


def _step_payload(step: StepRecord) -> dict[str, Any]:
    return {
        "index": step.index,
        "agent_id": step.agent_id,
        "status": step.status.value,
        "output": step.output,
        "issue": step.issue,
    }


def serve(settings: Settings) -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    server = BoundedThreadingHTTPServer(
        (settings.host, settings.port),
        make_handler(settings),
    )
    logger.info("Listening on %s:%s", settings.host, settings.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("Shutting down")
    finally:
        server.server_close()
