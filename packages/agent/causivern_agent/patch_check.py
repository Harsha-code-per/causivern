"""Deterministic patch-to-evidence checker (#115).

Compares proposed patches strictly against retrieved, redacted Evidence records.
Never uses a model, never contains incident-specific words, and never claims a
patch is "correct" or "safe" — it reports only what matched or was not seen.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from causivern_contracts.models import Evidence, PatchCheck

_COMMON_WORDS = frozenset(
    {
        "and",
        "as",
        "async",
        "await",
        "bool",
        "case",
        "class",
        "const",
        "def",
        "else",
        "elif",
        "env",
        "except",
        "false",
        "float",
        "float64",
        "for",
        "from",
        "function",
        "if",
        "import",
        "in",
        "int",
        "int64",
        "is",
        "join",
        "left",
        "let",
        "limit",
        "limits",
        "members",
        "memory",
        "name",
        "none",
        "not",
        "null",
        "on",
        "or",
        "pass",
        "raise",
        "replace",
        "resource",
        "resources",
        "return",
        "right",
        "role",
        "select",
        "self",
        "str",
        "string",
        "then",
        "true",
        "try",
        "value",
        "values",
        "var",
        "when",
        "where",
        "with",
    }
)

_IDENT_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b")
_DIFF_HEADER_RE = re.compile(r"^(?:diff --git |--- |\+\+\+ |@@(?: |$))")
_META_LINE_RE = re.compile(
    r"^(?:diff --git |index [0-9a-f]+\.\.|@@(?: |$)|new file mode|deleted file mode|\\ No newline)"
)
_LOCATION_SPLIT_RE = re.compile(r"[\s(),;:]+")
_MAX_NEW_NAMES = 10
_MAX_LINE_PREVIEW = 120


def normalize_for_match(text: str) -> str:
    """Compare text without spaces, quotes, escapes and letter case.

    Records are stored as canonical JSON, and a line break is shown to a model as the two
    characters `\\n`, so a copied quote can hold those instead of a real line break.
    """
    return re.sub(r"\\+[nrt]|[\s\"'`\\]+", "", text).casefold()


def without_headers(lines: list[str]) -> list[str]:
    """Drop file and hunk headers.

    A removed SQL comment also starts with `--- `, so that prefix is a file header only
    when the next line is `+++ `.
    """
    kept: list[str] = []
    in_header = False
    for index, line in enumerate(lines):
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if line.startswith("--- ") and following.startswith("+++ "):
            in_header = True
        elif in_header and line.startswith("+++ "):
            in_header = False
        elif not _META_LINE_RE.match(line):
            kept.append(line)
    return kept


def is_diff(lines: list[str]) -> bool:
    if any(_DIFF_HEADER_RE.match(line) for line in lines):
        return True
    has_removed = any(
        line.startswith("-") and not line.startswith("--") for line in lines
    )
    has_added = any(
        line.startswith("+") and not line.startswith("++") for line in lines
    )
    return has_removed and has_added


def _target_present(location: str, record_norms: list[str]) -> bool:
    loc_norm = normalize_for_match(location)
    if loc_norm and any(loc_norm in rec for rec in record_norms):
        return True
    # Check meaningful path/name segments (e.g. basename of a file or ConfigMap name).
    for part in _LOCATION_SPLIT_RE.split(location):
        cleaned = part.strip("/")
        if not cleaned or cleaned.lower() in {"configuration", "active", "corrected"}:
            continue
        basename = cleaned.rsplit("/", 1)[-1]
        for candidate in (cleaned, basename):
            norm = normalize_for_match(candidate)
            if len(norm) >= 4 and any(norm in rec for rec in record_norms):
                return True
    return False


def _short(line: str) -> str:
    compact = " ".join(line.split())
    return (
        compact
        if len(compact) <= _MAX_LINE_PREVIEW
        else compact[: _MAX_LINE_PREVIEW - 1] + "…"
    )


def _new_names(
    added_lines: list[str],
    record_norms: list[str],
    reference_norms: list[str],
) -> list[str]:
    seen: set[str] = set()
    missing: list[str] = []
    combined_known = [*record_norms, *reference_norms]
    for line in added_lines:
        for match in _IDENT_RE.finditer(line):
            token = match.group(0)
            key = token.casefold()
            if key in _COMMON_WORDS or key in seen:
                continue
            seen.add(key)
            token_norm = normalize_for_match(token)
            if not any(token_norm in corpus for corpus in combined_known):
                missing.append(token)
                if len(missing) >= _MAX_NEW_NAMES:
                    return missing
    return missing


def check_patch(
    patch: str | None,
    location: str | None,
    evidence: Sequence[Evidence],
    paths: Sequence[str] = (),
) -> PatchCheck:
    """Compare a proposed patch and location against retrieved Evidence records.

    `paths` are the file names the records were read from. They only help to recognize the
    target, and never count as proof of a line.
    """
    path_norms = [normalize_for_match(path) for path in paths]
    if not patch or not patch.strip():
        notes: list[str] = [
            "No patch text was supplied to compare against retrieved records."
        ]
        record_norms = [
            normalize_for_match(f"{item.locator}\n{item.redacted_content}")
            for item in evidence
        ]
        if (
            location
            and location.strip()
            and not _target_present(location, [*record_norms, *path_norms])
        ):
            notes.append(
                f"Target location '{_short(location)}' was not named in the retrieved records."
            )
        return PatchCheck(status="not_checked", notes=tuple(notes))

    record_norms = [
        normalize_for_match(f"{item.locator}\n{item.redacted_content}")
        for item in evidence
    ]
    lines = patch.splitlines()
    notes = []

    if "[REDACTED]" in patch:
        notes.append(
            "Contains a masked value ([REDACTED]); a human reviewer must fill in the actual value."
        )

    if (
        location
        and location.strip()
        and not _target_present(location, [*record_norms, *path_norms])
    ):
        notes.append(
            f"Target location '{_short(location)}' was not named in the retrieved records."
        )

    if not is_diff(lines):
        snippet_lines = [line.strip() for line in lines if line.strip()]
        unseen = _new_names(snippet_lines, record_norms, [])
        notes.append(
            "Patch is a snippet rather than a unified diff; existing lines were not compared as removals or context."
        )
        if unseen:
            notes.append(
                "Name(s) not seen in the retrieved records, please confirm: "
                + ", ".join(unseen)
            )
        return PatchCheck(status="not_checked", notes=tuple(notes))

    must_exist: list[str] = []
    added_lines: list[str] = []
    for raw in without_headers(lines):
        if raw.startswith("-"):
            content = raw[1:].strip()
            if content:
                must_exist.append(content)
        elif raw.startswith("+"):
            content = raw[1:].strip()
            if content:
                added_lines.append(content)
        else:
            content = raw[1:].strip() if raw.startswith(" ") else raw.strip()
            if content:
                must_exist.append(content)

    missing_lines = [
        line
        for line in must_exist
        if not any(normalize_for_match(line) in rec for rec in record_norms)
    ]

    reference_norms = [normalize_for_match(line) for line in must_exist]
    unseen_names = _new_names(added_lines, record_norms, reference_norms)
    if unseen_names:
        notes.append(
            "Added name(s) not seen in the retrieved records, please confirm: "
            + ", ".join(unseen_names)
        )

    if not must_exist:
        notes.insert(
            0,
            "Diff contains no removed or context lines to compare against retrieved records.",
        )
        return PatchCheck(status="not_checked", notes=tuple(notes))

    if missing_lines:
        for line in missing_lines[:5]:
            notes.insert(
                0,
                f"Removed/context line was not found in any retrieved record: {_short(line)}",
            )
        return PatchCheck(status="unsupported", notes=tuple(notes))

    notes.insert(
        0,
        f"All {len(must_exist)} removed/context line(s) matched retrieved records.",
    )
    return PatchCheck(status="supported", notes=tuple(notes))
