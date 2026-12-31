import json
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from dermatology_agent.errors import ProviderTimeout, ProviderUnavailable
from dermatology_agent.provider import ChatCompletionsProvider


class FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self, size: int = -1) -> bytes:
        return self.payload if size < 0 else self.payload[:size]


class ProviderTests(unittest.TestCase):
    def test_sends_chat_request_and_extracts_answer(self) -> None:
        response = FakeResponse(
            json.dumps(
                {"choices": [{"message": {"content": "General information."}}]}
            ).encode()
        )
        provider = ChatCompletionsProvider(
            base_url="https://example.test/v1/",
            model="test-model",
            api_key="test-key",
        )

        with patch(
            "dermatology_agent.provider.urlopen",
            return_value=response,
        ) as open_url:
            answer = provider.complete(system_prompt="Be cautious.", question="Dry skin?")

        self.assertEqual(answer, "General information.")
        request = open_url.call_args.args[0]
        self.assertEqual(request.full_url, "https://example.test/v1/chat/completions")
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        self.assertEqual(
            json.loads(request.data),
            {
                "model": "test-model",
                "messages": [
                    {"role": "system", "content": "Be cautious."},
                    {"role": "user", "content": "Dry skin?"},
                ],
                "temperature": 0.2,
                "max_tokens": 800,
            },
        )

    def test_incomplete_provider_response_is_rejected(self) -> None:
        provider = ChatCompletionsProvider(
            base_url="https://example.test/v1",
            model="test-model",
            api_key="test-key",
        )

        with patch(
            "dermatology_agent.provider.urlopen",
            return_value=FakeResponse(b'{"choices":[]}'),
        ):
            with self.assertRaises(ProviderUnavailable):
                provider.complete(system_prompt="Be cautious.", question="Dry skin?")

    def test_oversized_provider_response_is_rejected(self) -> None:
        provider = ChatCompletionsProvider(
            base_url="https://example.test/v1",
            model="test-model",
            api_key="test-key",
        )

        with (
            patch("dermatology_agent.provider.MAX_PROVIDER_RESPONSE_BYTES", 4),
            patch(
                "dermatology_agent.provider.urlopen",
                return_value=FakeResponse(b"12345"),
            ),
        ):
            with self.assertRaises(ProviderUnavailable):
                provider.complete(system_prompt="Be cautious.", question="Dry skin?")

    def test_provider_timeout_is_translated(self) -> None:
        provider = ChatCompletionsProvider(
            base_url="https://example.test/v1",
            model="test-model",
            api_key="test-key",
        )

        with patch(
            "dermatology_agent.provider.urlopen",
            side_effect=TimeoutError(),
        ):
            with self.assertRaises(ProviderTimeout):
                provider.complete(system_prompt="Be cautious.", question="Dry skin?")

    def test_provider_http_error_is_translated(self) -> None:
        provider = ChatCompletionsProvider(
            base_url="https://example.test/v1",
            model="test-model",
            api_key="test-key",
        )
        error = HTTPError(
            "https://example.test/v1/chat/completions",
            503,
            "Service Unavailable",
            hdrs=None,
            fp=None,
        )

        with self.assertLogs("dermatology_agent.provider", level="WARNING") as captured:
            with patch("dermatology_agent.provider.urlopen", side_effect=error):
                with self.assertRaises(ProviderUnavailable):
                    provider.complete(
                        system_prompt="Be cautious.",
                        question="patient-sensitive-question",
                    )

        logs = "\n".join(captured.output)
        self.assertNotIn("test-key", logs)
        self.assertNotIn("patient-sensitive-question", logs)

    def test_malformed_provider_json_is_rejected(self) -> None:
        provider = ChatCompletionsProvider(
            base_url="https://example.test/v1",
            model="test-model",
            api_key="test-key",
        )

        with patch(
            "dermatology_agent.provider.urlopen",
            return_value=FakeResponse(b"{invalid"),
        ):
            with self.assertRaises(ProviderUnavailable):
                provider.complete(system_prompt="Be cautious.", question="Dry skin?")

if __name__ == "__main__":
    unittest.main()
