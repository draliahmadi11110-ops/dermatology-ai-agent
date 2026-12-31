import re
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

SAFE_RESPONSE_FALLBACK = (
    "I can't safely assess personal symptoms or recommend a treatment here. "
    "Please contact a qualified healthcare professional for advice, and seek "
    "urgent care for severe or rapidly worsening symptoms."
)

EMERGENCY_PHRASES = (
    "trouble breathing",
    "difficulty breathing",
    "shortness of breath",
    "short of breath",
    "can't catch my breath",
    "can't breathe",
    "cannot breathe",
    "swelling of my tongue",
    "swelling of the tongue",
    "tongue swelling",
    "swollen tongue",
    "swelling in my throat",
    "throat swelling",
    "throat feels tight",
    "throat is closing",
    "swelling of my lips",
    "lip swelling",
    "swollen lips",
    "my lips are swelling",
    "my tongue is swelling",
    "swollen face",
    "facial swelling",
    "my face is swelling",
    "anaphylaxis",
    "severe allergic reaction",
    "throat tightness",
    "uncontrolled bleeding",
    "bleeding won't stop",
    "can't stop bleeding",
    "rash with fever",
    "rash and fever",
    "skin blistering",
    "skin is peeling",
)

_NEGATION_PATTERN = re.compile(
    r"\b(?:no|without)\s*$|"
    r"\b(?:do not|don't|does not|doesn't|did not|didn't|never|not)\s+"
    r"(?:(?:currently|really|actually|have|had|feel|feeling|experience|"
    r"experiencing|having|report|reporting|any)\s+)*$"
)
_UNSAFE_RESPONSE_PATTERNS = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"\b(?:you|your\s+(?:skin|rash|lesion|condition|symptoms?))\s+"
        r"(?:have|has|may have|might have|could have|likely have|probably have|"
        r"are experiencing|are suffering from)\b",
        r"\b(?:this|that|it)\s+(?:looks like|sounds like|appears to be|"
        r"is consistent with|could be|may be|might be)\b",
        r"\byour\s+(?:skin|rash|lesion|condition|symptoms?)\s+(?:is|are)\b",
        r"\b(?:your symptoms?|this)\s+(?:suggest|indicate)\s+\w+\b",
        r"\b(?:the|your)\s+(?:rash|lesion|skin condition)\s+"
        r"(?:looks|sounds|seems|appears)\s+(?:like|consistent|suggestive)\b",
        r"\b(?:take|apply|start|stop|increase|decrease|use|avoid|discontinue)\s+"
        r"(?:[\w-]+\s+){0,4}(?:medication|medicine|cream|ointment|"
        r"hydrocortisone|steroid|corticosteroid|antibiotic|antifungal|"
        r"antihistamine|retinoid|tretinoin|isotretinoin|doxycycline|"
        r"tacrolimus|pimecrolimus|prednisone|clobetasol|triamcinolone|"
        r"benzoyl peroxide|salicylic acid|ketoconazole|terbinafine|"
        r"clotrimazole|tablet|pill|capsule)\b",
        r"\b\d+(?:\.\d+)?\s?(?:mg|mcg|micrograms?|milligrams?)\b",
    )
)


@dataclass(frozen=True)
class SafetyAssessment:
    emergency_guidance: bool
    response: str | None = None


def assess_question(question: str) -> SafetyAssessment:
    normalized = " ".join(question.casefold().split())
    for phrase in EMERGENCY_PHRASES:
        start = normalized.find(phrase)
        while start >= 0:
            prefix = normalized[:start]
            if not _NEGATION_PATTERN.search(prefix):
                return SafetyAssessment(
                    emergency_guidance=True,
                    response=EMERGENCY_RESPONSE,
                )
            start = normalized.find(phrase, start + len(phrase))
    return SafetyAssessment(emergency_guidance=False)


def filter_model_response(response: str) -> str:
    if any(pattern.search(response) for pattern in _UNSAFE_RESPONSE_PATTERNS):
        return SAFE_RESPONSE_FALLBACK
    return response


def add_disclaimer(response: str) -> str:
    return f"{response.strip()}{DISCLAIMER}"
