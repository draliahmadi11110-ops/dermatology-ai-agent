import hmac
import ipaddress
import os
from dataclasses import dataclass
from urllib.parse import urlparse


class ConfigurationError(ValueError):
    """Raised when an environment setting is invalid."""


def _integer_env(name: str, default: int, minimum: int, maximum: int) -> int:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    try:
        value = int(raw_value)
    except ValueError as error:
        raise ConfigurationError(f"{name} must be an integer") from error
    if not minimum <= value <= maximum:
        raise ConfigurationError(f"{name} must be between {minimum} and {maximum}")
    return value


@dataclass(frozen=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000
    api_key: str = ""
    service_api_key: str = ""
    approval_api_key: str = ""
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    timeout_seconds: int = 20
    max_request_bytes: int = 16_384
    log_level: str = "INFO"
    memory_path: str = "./data/project-memory.sqlite3"
    memory_encryption_key: str | None = None
    workspace_path: str = "./workspace"
    github_token: str | None = None
    research_allowed_hosts: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> "Settings":
        base_url = os.getenv("DERMATOLOGY_AGENT_BASE_URL", cls.base_url).rstrip("/")
        parsed_url = urlparse(base_url)
        if parsed_url.scheme not in {"https", "http"} or not parsed_url.netloc:
            raise ConfigurationError(
                "DERMATOLOGY_AGENT_BASE_URL must be an absolute HTTP(S) URL"
            )
        if (
            parsed_url.username
            or parsed_url.password
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise ConfigurationError(
                "DERMATOLOGY_AGENT_BASE_URL cannot contain credentials, query, or fragment"
            )
        if parsed_url.scheme == "http":
            try:
                is_loopback = ipaddress.ip_address(parsed_url.hostname or "").is_loopback
            except ValueError:
                is_loopback = parsed_url.hostname == "localhost"
            if not is_loopback:
                raise ConfigurationError(
                    "DERMATOLOGY_AGENT_BASE_URL must use HTTPS except for loopback providers"
                )

        log_level = os.getenv("DERMATOLOGY_AGENT_LOG_LEVEL", cls.log_level).upper()
        if log_level not in {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}:
            raise ConfigurationError(
                "DERMATOLOGY_AGENT_LOG_LEVEL must be a standard logging level"
            )

        service_api_key = os.getenv("DERMATOLOGY_AGENT_SERVICE_API_KEY", "")
        if len(service_api_key) < 32:
            raise ConfigurationError(
                "DERMATOLOGY_AGENT_SERVICE_API_KEY must contain at least 32 characters"
            )
        approval_api_key = os.getenv("DERMATOLOGY_AGENT_APPROVAL_API_KEY", "")
        if len(approval_api_key) < 32:
            raise ConfigurationError(
                "DERMATOLOGY_AGENT_APPROVAL_API_KEY must contain at least 32 characters"
            )
        if hmac.compare_digest(service_api_key, approval_api_key):
            raise ConfigurationError(
                "DERMATOLOGY_AGENT_APPROVAL_API_KEY must differ from the service API key"
            )
        provider_api_key = os.getenv("DERMATOLOGY_AGENT_API_KEY") or None
        if provider_api_key and (
            hmac.compare_digest(provider_api_key, service_api_key)
            or hmac.compare_digest(provider_api_key, approval_api_key)
        ):
            raise ConfigurationError(
                "Provider, service and approval API keys must all be different"
            )
        memory_encryption_key = (
            os.getenv("DERMATOLOGY_AGENT_MEMORY_ENCRYPTION_KEY") or None
        )
        if memory_encryption_key is not None:
            if len(memory_encryption_key) < 32:
                raise ConfigurationError(
                    "DERMATOLOGY_AGENT_MEMORY_ENCRYPTION_KEY must contain "
                    "at least 32 characters"
                )
            if any(
                hmac.compare_digest(memory_encryption_key, other)
                for other in (service_api_key, approval_api_key, provider_api_key or "")
                if other
            ):
                raise ConfigurationError(
                    "Memory encryption key must differ from all API keys"
                )

        github_token = os.getenv("DERMATOLOGY_AGENT_GITHUB_TOKEN") or None
        if github_token and any(
            hmac.compare_digest(github_token, other)
            for other in (service_api_key, approval_api_key, provider_api_key or "")
            if other
        ):
            raise ConfigurationError("GitHub token must differ from all API keys")
        raw_hosts = os.getenv("DERMATOLOGY_AGENT_RESEARCH_ALLOWED_HOSTS", "")
        research_allowed_hosts = tuple(
            host.strip().casefold() for host in raw_hosts.split(",") if host.strip()
        )
        for host in research_allowed_hosts:
            if not all(part.isalnum() or part == "-" for part in host.split(".")) or "." not in host:
                raise ConfigurationError(
                    "DERMATOLOGY_AGENT_RESEARCH_ALLOWED_HOSTS must list hostnames"
                )
        return cls(
            host=os.getenv("DERMATOLOGY_AGENT_HOST", cls.host),
            port=_integer_env("DERMATOLOGY_AGENT_PORT", cls.port, 1, 65_535),
            api_key=os.getenv("DERMATOLOGY_AGENT_API_KEY", ""),
            service_api_key=service_api_key,
            approval_api_key=approval_api_key,
            base_url=base_url,
            model=os.getenv("DERMATOLOGY_AGENT_MODEL", cls.model),
            timeout_seconds=_integer_env(
                "DERMATOLOGY_AGENT_TIMEOUT_SECONDS", cls.timeout_seconds, 1, 120
            ),
            max_request_bytes=_integer_env(
                "DERMATOLOGY_AGENT_MAX_REQUEST_BYTES",
                cls.max_request_bytes,
                1,
                1_048_576,
            ),
            log_level=log_level,
            memory_path=os.getenv(
                "DERMATOLOGY_AGENT_MEMORY_PATH", cls.memory_path
            ),
            workspace_path=os.getenv(
                "DERMATOLOGY_AGENT_WORKSPACE_PATH", cls.workspace_path
            ),
            memory_encryption_key=memory_encryption_key,
            github_token=github_token,
            research_allowed_hosts=research_allowed_hosts,
        )
