class AgentError(Exception):
    """Base exception for expected agent failures."""


class ProviderUnavailable(AgentError):
    """The model provider could not be reached or returned an invalid response."""


class ProviderTimeout(AgentError):
    """The model provider did not respond before the configured timeout."""


class ProviderNotConfigured(AgentError):
    """No model API key is configured."""
