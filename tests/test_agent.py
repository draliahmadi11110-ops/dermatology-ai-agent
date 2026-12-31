import unittest

from dermatology_agent.agent import DermatologyEducationAgent, SYSTEM_PROMPT
from dermatology_agent.errors import ProviderNotConfigured
from dermatology_agent.safety import (
    DISCLAIMER,
    EMERGENCY_RESPONSE,
    SAFE_RESPONSE_FALLBACK,
)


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

    def test_additional_emergency_descriptions_are_detected(self) -> None:
        for question in (
            "My airway is narrowing and my lips are blue",
            "I am wheezing and my lips are turning blue",
        ):
            with self.subTest(question=question):
                result = DermatologyEducationAgent(None).consult(question)
                self.assertEqual(result.safety_level, "emergency_guidance")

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

    def test_negated_emergency_phrase_does_not_short_circuit(self) -> None:
        provider = FakeProvider()
        result = DermatologyEducationAgent(provider).consult(
            "I do not have trouble breathing"
        )

        self.assertEqual(result.safety_level, "general_information")
        self.assertEqual(len(provider.calls), 1)

    def test_unrelated_negation_does_not_hide_emergency_phrase(self) -> None:
        result = DermatologyEducationAgent(None).consult(
            "No fever, but I have trouble breathing"
        )

        self.assertEqual(result.safety_level, "emergency_guidance")

    def test_educational_emergency_terms_do_not_trigger_guidance(self) -> None:
        provider = FakeProvider()
        agent = DermatologyEducationAgent(provider)

        for question in (
            "What is anaphylaxis?",
            "I am writing a paper about trouble breathing",
            "What are symptoms of trouble breathing?",
            "I cannot have trouble breathing",
        ):
            with self.subTest(question=question):
                result = agent.consult(question)
                self.assertEqual(result.safety_level, "general_information")
        self.assertEqual(len(provider.calls), 4)

    def test_personal_emergency_symptoms_override_educational_context(self) -> None:
        result = DermatologyEducationAgent(None).consult(
            "What is anaphylaxis? I have trouble breathing"
        )

        self.assertEqual(result.safety_level, "emergency_guidance")

    def test_model_diagnosis_is_replaced_with_safe_fallback(self) -> None:
        provider = FakeProvider("You probably have eczema.")
        result = DermatologyEducationAgent(provider).consult("What is this rash?")

        self.assertEqual(result.safety_level, "safety_fallback")
        self.assertTrue(result.response.startswith(SAFE_RESPONSE_FALLBACK))
        self.assertNotIn("eczema", result.response)

    def test_personalized_diagnosis_variant_is_replaced(self) -> None:
        provider = FakeProvider("Your rash is eczema.")
        result = DermatologyEducationAgent(provider).consult("What is this rash?")

        self.assertEqual(result.safety_level, "safety_fallback")
        self.assertNotIn("eczema", result.response)

    def test_common_diagnostic_phrasings_are_replaced(self) -> None:
        for response in (
            "This is eczema.",
            "The likely cause is eczema.",
            "Your rash might be psoriasis.",
            "The lesion could be cellulitis.",
        ):
            with self.subTest(response=response):
                result = DermatologyEducationAgent(FakeProvider(response)).consult(
                    "What is this rash?"
                )
                self.assertEqual(result.safety_level, "safety_fallback")
                self.assertNotIn(response, result.response)

    def test_general_educational_condition_description_is_preserved(self) -> None:
        response = "Eczema is a chronic inflammatory skin condition."
        result = DermatologyEducationAgent(FakeProvider(response)).consult(
            "What is eczema?"
        )

        self.assertEqual(result.safety_level, "general_information")
        self.assertTrue(result.response.startswith(response))

    def test_medication_dosage_is_replaced_with_safe_fallback(self) -> None:
        provider = FakeProvider("Apply hydrocortisone 20 mg twice daily.")
        result = DermatologyEducationAgent(provider).consult("What should I use?")

        self.assertEqual(result.safety_level, "safety_fallback")
        self.assertTrue(result.response.startswith(SAFE_RESPONSE_FALLBACK))


if __name__ == "__main__":
    unittest.main()
