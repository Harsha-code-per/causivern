"""Defense-in-depth masking at the model boundary.

Connectors must supply already-redacted evidence; these common-pattern masks are
a final check and do not replace source-specific sensitive-data classification.
Every pattern does bounded work, so crafted input cannot force quadratic scans.
"""

import re

_SECRET_KEY = r"(?:api[_-]?key|apikey|passwd|password|secret|token|credential)"
# JSON keys with string or bare values: {"password":"x"} or {"password":123}.
_JSON_SECRET = re.compile(
    rf'(?i)("{_SECRET_KEY}"\s*:\s*)(?:"(?:[^"\\]|\\.){{0,512}}"|[^\s,}}\]]{{1,512}})'
)
_KEYED = re.compile(
    rf"(?i)\b{_SECRET_KEY}\s*[:=]\s*"
    r"(?:'[^'\n]{0,512}'|\"(?:[^\"\\\n]|\\.){0,512}\"|[^\s,;\]}]{1,512})"
)
_PATTERNS = (
    re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/<>=-]{6,}"),
    re.compile(
        r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----[\s\S]{0,16384}?"
        r"-----END [A-Z ]{0,40}PRIVATE KEY-----"
    ),
    # Unterminated key block: everything after the header is treated as key material.
    # Complete blocks were removed above, so this is one linear pass.
    re.compile(r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----[\s\S]*"),
    re.compile(r"\b(?:sk-or-v1-|nvapi-|gsk_|sk-|AIza)[A-Za-z0-9_-]{12,}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    re.compile(r"(?i)\bhttps?://[^\s/@:]+:[^\s/@]+@"),
)


def redact(content: str, secrets: tuple[str, ...] = ()) -> str:
    for secret in secrets:
        if secret:
            content = content.replace(secret, "[REDACTED]")
    content = _JSON_SECRET.sub(lambda m: m.group(1) + '"[REDACTED]"', content)
    content = _KEYED.sub("[REDACTED]", content)
    for pattern in _PATTERNS:
        content = pattern.sub("[REDACTED]", content)
    return content
