from dataclasses import dataclass


DISCLAIMER = (
    "\n\nThis information is educational and is not a diagnosis or a substitute "
    "for advice from a qualified healthcare professional."
)

EMERGENCY_RESPONSE = (
    "If you may be experiencing a medical emergency, contact your local emergency "
    "services now or go to the nearest emergency department. Do not wait for an "
    "online response. This service cannot assess emergencies."
)

EMERGENCY_PHRASES = (
    "trouble breathing",
    "difficulty breathing",
    "can't breathe",
    "cannot breathe",
    "swelling of my tongue",
    "swelling of the tongue",
    "swelling in my throat",
    "throat is closing",
    "anaphylaxis",
    "uncontrolled bleeding",
)


@dataclass(frozen=True)
class SafetyAssessment:
    emergency_guidance: bool
    response: str | None = None


def assess_question(question: str) -> SafetyAssessment:
    normalized = " ".join(question.casefold().split())
    if any(phrase in normalized for phrase in EMERGENCY_PHRASES):
        return SafetyAssessment(emergency_guidance=True, response=EMERGENCY_RESPONSE)
    return SafetyAssessment(emergency_guidance=False)


def add_disclaimer(response: str) -> str:
    return f"{response.strip()}{DISCLAIMER}"
