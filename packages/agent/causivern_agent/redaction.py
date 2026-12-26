"""Defense-in-depth masking at the model boundary.

Connectors must supply already-redacted evidence; these common-pattern masks are
a final check and do not replace source-specific sensitive-data classification.
Every pattern does bounded work, so crafted input cannot force quadratic scans.
"""

import json
import re
from decimal import Decimal
from typing import Any

import simplejson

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
_QUOTED_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"?', re.DOTALL)


def _mask_embedded_json(content: str) -> str:
    """Scan quoted tokens once; replace complete sensitive JSON values."""
    pieces: list[str] = []
    cursor = 0
    position = 0
    decoder = simplejson.JSONDecoder(parse_float=Decimal)
    while match := _QUOTED_TOKEN.search(content, position):
        position = match.end()
        if not match.group().endswith('"'):
            break
        try:
            key = json.loads(match.group())
        except ValueError:
            continue
        if not isinstance(key, str) or not is_sensitive_field(key):
            continue
        separator = position
        while separator < len(content) and content[separator].isspace():
            separator += 1
        if separator == len(content) or content[separator] != ":":
            continue
        value_start = separator + 1
        while value_start < len(content) and content[value_start].isspace():
            value_start += 1
        try:
            _, end = decoder.raw_decode(content, value_start)
        except (ValueError, RecursionError):
            # Malformed sensitive value cannot be safely delimited.
            return (
                content[:value_start] + '"[REDACTED]"' if not pieces else "[REDACTED]"
            )
        pieces.extend((content[cursor:value_start], '"[REDACTED]"'))
        cursor = position = end
    pieces.append(content[cursor:])
    return "".join(pieces)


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
    re.compile(
        r"\b[A-Za-z0-9._%+-]+@(?![A-Za-z0-9.-]*\bgserviceaccount\.com\b)"
        r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
    ),
    re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^\s/@:]+:[^\s/@]+@"),
)


# A machine account is not a person. Its short name stays, so that a reader can tell which
# account lost access. The project behind the @ is masked.
_MACHINE_ACCOUNT = re.compile(
    r"\b([A-Za-z0-9-]{1,63})@[A-Za-z0-9.-]*\bgserviceaccount\.com\b"
)


def _redact_text(content: str, secrets: tuple[str, ...] = ()) -> str:
    for secret in secrets:
        if secret:
            content = content.replace(secret, "[REDACTED]")
    content = _mask_embedded_json(content)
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
    return _MACHINE_ACCOUNT.sub(r"\1@[REDACTED]", content)


def _scrub_json(value: Any, secrets: tuple[str, ...]) -> tuple[Any, bool]:
    if isinstance(value, dict):
        changed = False
        out: dict[str, Any] = {}
        for key, item in value.items():
            safe_key = _redact_text(key, secrets)
            if safe_key != key:
                changed = True
            if isinstance(key, str) and is_sensitive_field(key):
                if item != "[REDACTED]":
                    changed = True
                out[safe_key] = "[REDACTED]"
            else:
                scrubbed, item_changed = _scrub_json(item, secrets)
                if item_changed:
                    changed = True
                out[safe_key] = scrubbed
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
    literal = simplejson.dumps(value, use_decimal=True)
    if any(secret and secret in literal for secret in secrets):
        return "[REDACTED]", True
    return value, False


class _DuplicateKey(ValueError):
    pass


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKey("duplicate JSON key")
        result[key] = value
    return result


def redact(content: str, secrets: tuple[str, ...] = ()) -> str:
    stripped = content.lstrip()
    if stripped[:1] in ("{", "["):
        try:
            parsed = simplejson.loads(
                content, use_decimal=True, object_pairs_hook=_unique_object
            )
        except _DuplicateKey:
            return '"[REDACTED]"'
        except (ValueError, RecursionError):
            pass
        else:
            if isinstance(parsed, (dict, list)):
                try:
                    scrubbed, changed = _scrub_json(parsed, secrets)
                except RecursionError:
                    return '"[REDACTED]"'
                if not changed:
                    return content
                return simplejson.dumps(scrubbed, ensure_ascii=False, use_decimal=True)
    return _redact_text(content, secrets)
