"""Defense-in-depth masking at the model boundary.

Connectors must supply already-redacted evidence; these common-pattern masks are
a final check and do not replace source-specific sensitive-data classification.
"""

import re

_PATTERNS = (
    re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/<>=-]{6,}"),
    re.compile(r"(?i)\b(?:api[_-]?key|password|secret|token)\s*[:=]\s*[^\s,;\]}]+"),
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"
    ),
    re.compile(r"\b(?:sk-or-v1-|nvapi-|gsk_|sk-|AIza)[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"(?i)\bhttps?://[^\s/@:]+:[^\s/@]+@"),
)


def redact(content: str, secrets: tuple[str, ...] = ()) -> str:
    for secret in secrets:
        if secret:
            content = content.replace(secret, "[REDACTED]")
    for pattern in _PATTERNS:
        content = pattern.sub("[REDACTED]", content)
    return content
