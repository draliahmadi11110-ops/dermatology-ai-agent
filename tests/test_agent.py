import unittest

from dermatology_agent.agent import DermatologyEducationAgent, SYSTEM_PROMPT
from dermatology_agent.errors import ProviderNotConfigured
from dermatology_agent.safety import DISCLAIMER, EMERGENCY_RESPONSE


class FakeProvider:
    def __init__(self, response: str = "Dry skin can have many causes.") -> None:
        self.response = response
        self.calls = []

    def complete(self, *, system_prompt: str, question: str) -> str:
        self.calls.append((system_prompt, question))
        return self.response


class AgentTests(unittest.TestCase):
    def test_emergency_phrase_bypasses_model(self) -> None:
        provider = FakeProvider()
        agent = DermatologyEducationAgent(provider)

        result = agent.consult("I have trouble breathing and a rash")

        self.assertEqual(result.safety_level, "emergency_guidance")
        self.assertTrue(result.response.startswith(EMERGENCY_RESPONSE))
        self.assertTrue(result.response.endswith(DISCLAIMER))
        self.assertEqual(provider.calls, [])
        self.assertTrue(result.request_id)

    def test_general_question_uses_provider_and_appends_disclaimer(self) -> None:
        provider = FakeProvider()
        agent = DermatologyEducationAgent(provider)

        result = agent.consult("What can cause dry skin?")

        self.assertEqual(result.safety_level, "general_information")
        self.assertTrue(result.response.endswith(DISCLAIMER))
        self.assertEqual(provider.calls, [(SYSTEM_PROMPT, "What can cause dry skin?")])

    def test_general_question_requires_configured_provider(self) -> None:
        agent = DermatologyEducationAgent(None)

        with self.assertRaises(ProviderNotConfigured):
            agent.consult("What can cause dry skin?")

    def test_emergency_response_is_available_without_provider(self) -> None:
        result = DermatologyEducationAgent(None).consult("My throat is closing")

        self.assertTrue(result.response.startswith(EMERGENCY_RESPONSE))
        self.assertTrue(result.response.endswith(DISCLAIMER))
        self.assertEqual(result.safety_level, "emergency_guidance")


if __name__ == "__main__":
    unittest.main()
