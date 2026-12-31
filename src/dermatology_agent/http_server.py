import hmac
import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
from typing import Any

from .agent import DermatologyEducationAgent
from .config import ConfigurationError, Settings
from .errors import ProviderNotConfigured, ProviderTimeout, ProviderUnavailable
from .provider import ChatCompletionsProvider

logger = logging.getLogger(__name__)
MAX_QUESTION_LENGTH = 4_000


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

    class RequestHandler(BaseHTTPRequestHandler):
        server_version = "DermatologyEducationAgent/0.1"

        def do_GET(self) -> None:
            if self.path != "/health":
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": {"code": "not_found", "message": "Route not found"}},
                )
                return
            self._send_json(
                HTTPStatus.OK,
                {"status": "ok", "model_configured": provider is not None},
            )

        def do_POST(self) -> None:
            if self.path != "/v1/consultations":
                self._send_json(
                    HTTPStatus.NOT_FOUND,
                    {"error": {"code": "not_found", "message": "Route not found"}},
                )
                return
            if not self._is_authorized():
                self.close_connection = True
                self._send_json(
                    HTTPStatus.UNAUTHORIZED,
                    {
                        "error": {
                            "code": "unauthorized",
                            "message": "A valid bearer token is required",
                        }
                    },
                    headers={
                        "WWW-Authenticate": "Bearer",
                        "Connection": "close",
                    },
                )
                return
            if self.headers.get_content_type() != "application/json":
                self._send_json(
                    HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                    {
                        "error": {
                            "code": "unsupported_media_type",
                            "message": "Content-Type must be application/json",
                        }
                    },
                )
                return

            content_length = self.headers.get("Content-Length")
            try:
                body_length = int(content_length or "")
            except ValueError:
                body_length = 0
            if body_length < 1:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {
                        "error": {
                            "code": "invalid_request",
                            "message": "Request body is required",
                        }
                    },
                )
                return
            if body_length > settings.max_request_bytes:
                self._send_json(
                    HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                    {"error": {"code": "request_too_large", "message": "Request body is too large"}},
                )
                return

            try:
                payload = json.loads(self.rfile.read(body_length))
            except (json.JSONDecodeError, UnicodeDecodeError):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {
                        "error": {
                            "code": "invalid_json",
                            "message": "Request body must be valid JSON",
                        }
                    },
                )
                return
            if not isinstance(payload, dict):
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {
                        "error": {
                            "code": "invalid_request",
                            "message": "Expected a JSON object",
                        }
                    },
                )
                return
            question = payload.get("question")
            if not isinstance(question, str) or not question.strip():
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {
                        "error": {
                            "code": "invalid_question",
                            "message": "question must be a non-empty string",
                        }
                    },
                )
                return
            question = question.strip()
            if len(question) > MAX_QUESTION_LENGTH:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {
                        "error": {
                            "code": "question_too_long",
                            "message": f"question must be at most {MAX_QUESTION_LENGTH} characters",
                        }
                    },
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

        def log_message(self, format_string: str, *args: Any) -> None:
            logger.info("HTTP request handling event")

        def log_request(self, code: int | str = "-", size: int | str = "-") -> None:
            logger.info("HTTP method=%s status=%s", self.command or "-", code)

        def _is_authorized(self) -> bool:
            scheme, separator, token = self.headers.get(
                "Authorization", ""
            ).partition(" ")
            return (
                scheme.casefold() == "bearer"
                and bool(separator)
                and hmac.compare_digest(
                    token.encode("utf-8"),
                    settings.service_api_key.encode("utf-8"),
                )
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
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(encoded)

    return RequestHandler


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
