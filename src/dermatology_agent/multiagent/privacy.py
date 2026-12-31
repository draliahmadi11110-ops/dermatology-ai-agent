import re


class PrivacyViolation(ValueError):
    """Raised when input appears to contain data this project must not persist."""


PROJECT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

_SENSITIVE_PATTERNS = (
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
    re.compile(
        r"\b(?:api[_ -]?key|access[_ -]?token|password|secret|private[_ -]?key)"
        r"\s*[:=]\s*\S+",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:mrn|medical record number|date of birth|dob)\s*[:=]\s*\S+", re.IGNORECASE),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{16,}", re.IGNORECASE),
    re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
    re.compile(r"\b(?:AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{20,}|xox[baprs]-[A-Za-z0-9-]{10,})\b"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
    # Payment-card-like grouped digits and IBAN-like values.
    re.compile(r"\b(?:\d{4}[- ]){3}\d{4}\b"),
    re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}\b"),
    # International phone numbers (require a leading + to limit false positives).
    re.compile(r"\+\d[\d -]{6,}\d\b"),
)


def validate_project_id(value: str) -> str:
    if not isinstance(value, str) or not PROJECT_ID_PATTERN.fullmatch(value):
        raise ValueError(
            "project_id must be 1-64 characters of letters, digits, '.', '_' or '-'"
        )
    return value


def validate_project_text(value: str, *, max_length: int = 8_000) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Text must be a non-empty string")
    if len(value) > max_length:
        raise ValueError(f"Text must be at most {max_length} characters")
    if any(
        (ord(character) < 32 and character not in "\n\t\r")
        or 0xD800 <= ord(character) <= 0xDFFF
        for character in value
    ):
        raise ValueError("Text contains control or invalid Unicode characters")
    if any(pattern.search(value) for pattern in _SENSITIVE_PATTERNS):
        raise PrivacyViolation(
            "Text appears to contain identifying or secret data and was not stored"
        )
