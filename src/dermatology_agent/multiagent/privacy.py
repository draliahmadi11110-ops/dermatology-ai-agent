import re


class PrivacyViolation(ValueError):
    """Raised when input appears to contain data this project must not persist."""


_SENSITIVE_PATTERNS = (
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
    re.compile(r"\b(?:api[_ -]?key|access[_ -]?token|password)\s*[:=]\s*\S+", re.IGNORECASE),
    re.compile(r"\b(?:mrn|medical record number|date of birth|dob)\s*[:=]\s*\S+", re.IGNORECASE),
)


def validate_project_text(value: str, *, max_length: int = 8_000) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Text must be a non-empty string")
    if len(value) > max_length:
        raise ValueError(f"Text must be at most {max_length} characters")
    if any(pattern.search(value) for pattern in _SENSITIVE_PATTERNS):
        raise PrivacyViolation(
            "Text appears to contain identifying or secret data and was not stored"
        )
