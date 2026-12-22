"""Remove recognizable credentials and identifiers from user-provided free text."""
import os
import re

_CREDENTIAL = re.compile(
    r"\bBearer\s+[A-Za-z0-9._~+/-]+=*"
    r"|\b(?:api[_ -]?key|access[_ -]?token|password|secret)\s*[:=]\s*[^\s,;]+"
    r"|\bAIza[A-Za-z0-9_-]{30,}\b|\bsk-[A-Za-z0-9_-]{12,}\b"
    r"|(?<![A-Za-z0-9_-])[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])",
    re.IGNORECASE,
)
_PERSONAL = re.compile(
    r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"
    r"|\b(?:u|tx|offer)_[0-9a-f]{20}\b"
    r"|(?<!\w)\+91[ -]?[6-9][0-9]{4}[ -]?[0-9]{5}(?!\d)",
    re.IGNORECASE,
)


def redact(message: str) -> str:
    for name in ("GEMINI_API_KEY", "GOLD_LLM_KEY"):
        key = os.environ.get(name, "").strip()
        if len(key) >= 8:
            message = message.replace(key, "[credential removed]")
    message = _CREDENTIAL.sub("[credential removed]", message)
    return _PERSONAL.sub("[personal detail removed]", message)
