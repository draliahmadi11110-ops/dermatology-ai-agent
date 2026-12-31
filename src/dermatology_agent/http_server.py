import json
import logging
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .agent import DermatologyEducationAgent
from .config import Settings
from .errors import ProviderNotConfigured, ProviderTimeout, ProviderUnavailable
from .provider import ChatCompletionsProvider

logger = logging.getLogger(__name__)
MAX_QUESTION_LENGTH = 4_000


def make_handler(settings: Settings) -> type[BaseHTTPRequestHandler]:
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
            logger.info("HTTP %s - %s", self.client_address[0], format_string % args)

        def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
            encoded = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(encoded)

    return RequestHandler


def serve(settings: Settings) -> None:
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    server = ThreadingHTTPServer(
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
