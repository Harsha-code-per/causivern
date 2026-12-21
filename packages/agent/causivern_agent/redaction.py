"""Defense-in-depth masking at the model boundary.

Connectors must supply already-redacted evidence; these common-pattern masks are
a final check and do not replace source-specific sensitive-data classification.
Every pattern does bounded work, so crafted input cannot force quadratic scans.
"""

import json
import re
from typing import Any

_SECRET_WORD = r"(?:api[_-]?key|apikey|passwd|password|secret|token|credential|aws[_-]?secret[_-]?access[_-]?key)"
# A key that contains a secret word as a whole word, e.g. db_password or access_token.
# "tokenizer" is not a match: the secret word must not continue into another letter.
# Values are masked to the closing quote or the end of the token. Nothing is capped,
# so a long secret cannot leave a readable tail. Each match is linear in its length.
_JSON_SECRET = re.compile(
    rf'(?i)("[A-Za-z0-9_.-]{{0,64}}?{_SECRET_WORD}s?(?![A-Za-z])[A-Za-z0-9_.-]{{0,64}}"\s*:\s*)'
    r'(?:"(?:[^"\\]|\\.)*"|[^\s,}\]]+)'
)
_KEYED = re.compile(
    rf"(?i)(?<![A-Za-z0-9])[A-Za-z0-9_.-]{{0,64}}?{_SECRET_WORD}s?(?![A-Za-z])[A-Za-z0-9_.-]{{0,64}}"
    r"\s*[:=]\s*"
    r"(?:'[^'\n]*'|\"(?:[^\"\\\n]|\\.)*\"|[^\s,;\]}]+)"
)
_SENSITIVE_FIELD = re.compile(
    rf"(?i){_SECRET_WORD}s?(?![A-Za-z])|(?:^|[_.-])(?:phone|mobile)(?:$|[_.-])"
)
_LONG_JSON_KEY = re.compile(
    r'(?i)("(?:[^"\\]|\\.){65,}"\s*:\s*)(?:"(?:[^"\\]|\\.)*"|[^\s,}\]]+)'
)
_LONG_KEY = re.compile(
    r'(?i)(?<![A-Za-z0-9_."-])([A-Za-z0-9_.-]{65,})\s*[:=]\s*(?:\'[^\'\n]*\'|"(?:[^"\\\n]|\\.)*"|[^\s,;\]}]+)'
)


def is_sensitive_field(name: str) -> bool:
    return bool(_SENSITIVE_FIELD.search(name))


_PATTERNS = (
    re.compile(
        r"(?<!\w)(?:\+\d{1,3}[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]\d{3}[ .-]\d{4}(?!\w)"
    ),
    re.compile(r"(?i)\baws[ _-]+secret[ _-]+access[ _-]+key\s*[:=]\s*[^\s,;]+"),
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
    re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s/@:]+:[^\s/@]+@"),
)


def _redact_text(content: str, secrets: tuple[str, ...] = ()) -> str:
    for secret in secrets:
        if secret:
            content = content.replace(secret, "[REDACTED]")
    content = _LONG_JSON_KEY.sub(
        lambda match: (
            match.group(1) + '"[REDACTED]"'
            if is_sensitive_field(match.group(1))
            else match.group(0)
        ),
        content,
    )
    content = _LONG_KEY.sub(
        lambda match: (
            "[REDACTED]" if is_sensitive_field(match.group(1)) else match.group(0)
        ),
        content,
    )
    content = _JSON_SECRET.sub(lambda m: m.group(1) + '"[REDACTED]"', content)
    content = _KEYED.sub("[REDACTED]", content)
    for pattern in _PATTERNS:
        content = pattern.sub("[REDACTED]", content)
    return content


def _scrub_json(value: Any, secrets: tuple[str, ...]) -> tuple[Any, bool]:
    if isinstance(value, dict):
        changed = False
        out: dict[str, Any] = {}
        for key, item in value.items():
            if isinstance(key, str) and is_sensitive_field(key):
                if item != "[REDACTED]":
                    changed = True
                out[key] = "[REDACTED]"
            else:
                scrubbed, item_changed = _scrub_json(item, secrets)
                if item_changed:
                    changed = True
                out[key] = scrubbed
        return out, changed
    if isinstance(value, list):
        changed = False
        items: list[Any] = []
        for item in value:
            scrubbed, item_changed = _scrub_json(item, secrets)
            if item_changed:
                changed = True
            items.append(scrubbed)
        return items, changed
    if isinstance(value, str):
        scrubbed = redact(value, secrets)
        return scrubbed, scrubbed != value
    return value, False


def redact(content: str, secrets: tuple[str, ...] = ()) -> str:
    stripped = content.lstrip()
    if stripped[:1] in ("{", "["):
        try:
            parsed = json.loads(content)
        except (ValueError, RecursionError):
            pass
        else:
            if isinstance(parsed, (dict, list)):
                try:
                    scrubbed, changed = _scrub_json(parsed, secrets)
                except RecursionError:
                    return _redact_text(content, secrets)
                if not changed:
                    return content
                return json.dumps(scrubbed, ensure_ascii=False)
    return _redact_text(content, secrets)
