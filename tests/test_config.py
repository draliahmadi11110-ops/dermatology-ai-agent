import os
import unittest
from unittest.mock import patch

from dermatology_agent.config import ConfigurationError, Settings


class SettingsTests(unittest.TestCase):
    def test_defaults_are_valid(self) -> None:
        with patch.dict(
            os.environ,
            {"DERMATOLOGY_AGENT_SERVICE_API_KEY": "s" * 32},
            clear=True,
        ):
            settings = Settings.from_env()

        self.assertEqual(settings.port, 8000)
        self.assertEqual(settings.timeout_seconds, 20)
        self.assertEqual(settings.base_url, "https://api.openai.com/v1")
        self.assertEqual(settings.host, "127.0.0.1")

    def test_service_api_key_is_required(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ConfigurationError):
                Settings.from_env()

    def test_invalid_port_is_rejected(self) -> None:
        with patch.dict(os.environ, {"DERMATOLOGY_AGENT_PORT": "70000"}, clear=True):
            with self.assertRaises(ConfigurationError):
                Settings.from_env()

    def test_non_https_endpoint_is_allowed_for_local_provider(self) -> None:
        with patch.dict(
            os.environ,
            {
                "DERMATOLOGY_AGENT_BASE_URL": "http://localhost:1234/v1",
                "DERMATOLOGY_AGENT_SERVICE_API_KEY": "s" * 32,
            },
            clear=True,
        ):
            self.assertEqual(Settings.from_env().base_url, "http://localhost:1234/v1")

    def test_non_loopback_http_endpoint_is_rejected(self) -> None:
        with patch.dict(
            os.environ,
            {
                "DERMATOLOGY_AGENT_BASE_URL": "http://provider.example/v1",
                "DERMATOLOGY_AGENT_SERVICE_API_KEY": "s" * 32,
            },
            clear=True,
        ):
            with self.assertRaises(ConfigurationError):
                Settings.from_env()


if __name__ == "__main__":
    unittest.main()
