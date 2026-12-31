import json
import logging
import socket
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


class _NoRedirect(HTTPRedirectHandler):
    # Never follow redirects: a redirect could downgrade HTTPS or leak
    # the Authorization header to another host.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def urlopen(request, timeout=None):
    return build_opener(_NoRedirect).open(request, timeout=timeout)

from .errors import ProviderTimeout, ProviderUnavailable

logger = logging.getLogger(__name__)
MAX_PROVIDER_RESPONSE_BYTES = 1_000_000


class ChatCompletionsProvider:
    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str,
        timeout_seconds: int = 20,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds

    def complete(self, *, system_prompt: str, question: str) -> str:
        request_body = json.dumps(
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": question},
                ],
                "temperature": 0.2,
                "max_tokens": 800,
            }
        ).encode("utf-8")
        request = Request(
            f"{self.base_url}/chat/completions",
            data=request_body,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                response_body = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
                if len(response_body) > MAX_PROVIDER_RESPONSE_BYTES:
                    raise ProviderUnavailable(
                        "The model provider response was too large"
                    )
                payload = json.loads(response_body.decode("utf-8"))
        except (TimeoutError, socket.timeout) as error:
            raise ProviderTimeout("The model provider timed out") from error
        except HTTPError as error:
            logger.warning("Model provider returned HTTP status %s", error.code)
            raise ProviderUnavailable("The model provider returned an error") from error
        except (URLError, OSError) as error:
            if isinstance(getattr(error, "reason", None), (TimeoutError, socket.timeout)):
                raise ProviderTimeout("The model provider timed out") from error
            raise ProviderUnavailable("The model provider could not be reached") from error
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ProviderUnavailable("The model provider returned invalid JSON") from error

        try:
            content = payload["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ProviderUnavailable("The model provider response was incomplete") from error
        if not isinstance(content, str) or not content.strip():
            raise ProviderUnavailable("The model provider returned an empty response")
        return content.strip()
