"""Guards: general checks that stop a solved failure from happening again (#134).

A model fills in one rule. Everything here is plain code: it runs the rule on a version of
the watched place and never asks a model, opens a connection or changes anything. The same
code proves a guard on an incident's records and later runs it, for example before a deploy:

    python -m causivern_agent.guard package.json models/orders.sql [--value VALUE]

Exit code 1 means blocked, 0 means it passes, 2 means it could not be judged.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from itertools import islice
from pathlib import Path
from typing import Any, Literal

from causivern_contracts.models import ApprovalPackage, GuardRule

from .patch_check import normalize_for_match

Outcome = Literal["passes", "blocked", "not_shown"]
MAX_TEXT = 200_000
_MAX_VALUE = 500
_MAX_EXPRESSION = 2_000
_MAX_DEPTH = 12
_MAX_READERS = 500  # hostile text could otherwise hold tens of thousands


class CannotJudge(ValueError):
    """The code uses something these checks do not understand."""


def squash(text: object) -> str:
    return normalize_for_match(str(text))


def without_comments(text: str) -> str:
    """A condition that is only left in a comment no longer protects anything."""
    kept = (line for line in text.split("\n") if not re.match(r"\s*(#|//|-- )", line))
    return "\n".join(re.sub(r"\s(#|//|--)\s.*$", "", line) for line in kept)


# ---------------------------------------------------------------- reading a value


def _parsed(value: Any) -> Any:
    if isinstance(value, str) and value.strip()[:1] in ("{", "["):
        try:
            return json.loads(value)
        except (ValueError, RecursionError):
            raise CannotJudge("value is not complete JSON") from None
    return value


def _stamp(value: Any, pattern: str) -> Any:
    for short, full in (
        ("%E*S", "%S.%f"),
        ("%Ez", "%z"),
        ("%F", "%Y-%m-%d"),
        ("%T", "%H:%M:%S"),
    ):
        pattern = pattern.replace(short, full)
    try:
        datetime.strptime(str(value), pattern)
    except (ValueError, re.error):
        return None
    return value


def _iso(value: Any) -> Any:
    try:
        datetime.fromisoformat(str(value).strip().replace("/", "-"))
    except ValueError:
        return None
    return value


def _cast(value: Any, kind: str) -> Any:
    if value is None or isinstance(value, (dict, list)):
        return None
    text = str(value).strip()
    kind = kind.upper()
    if kind in ("STRING", "VARCHAR", "TEXT"):
        return text
    if kind in ("INT64", "INTEGER", "INT", "BIGINT"):
        return text if re.fullmatch(r"[+-]?\d+", text) else None
    if kind in ("FLOAT64", "FLOAT", "NUMERIC", "DECIMAL", "BIGNUMERIC", "DOUBLE"):
        try:
            return text if Decimal(text).is_finite() and "_" not in text else None
        except InvalidOperation:
            return None
    if kind in ("TIMESTAMP", "DATETIME", "DATE"):
        return _iso(text)
    raise CannotJudge(f"type {kind[:40]}")


def _split(text: str) -> list[str]:
    """Arguments at the top level of a call."""
    parts, depth, quote, current = [], 0, "", ""
    for char in text:
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        else:
            depth += (char in "([") - (char in ")]")
        if char == "," and depth == 0 and not quote:
            parts.append(current.strip())
            current = ""
        else:
            current += char
    return [*parts, current.strip()]


def _call(text: str) -> tuple[str, str, int] | None:
    """Name, arguments and length of a call that starts the text."""
    match = re.match(r"([A-Za-z_][\w.]{0,80})\s{0,5}\(", text)
    if not match:
        return None
    depth, quote = 0, ""
    for index in range(match.end() - 1, min(len(text), _MAX_EXPRESSION)):
        char = text[index]
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        else:
            depth += (char == "(") - (char == ")")
            if depth == 0:
                return match[1], text[match.end() : index], index + 1
    return None


def _literal(text: str) -> str:
    return re.sub(r"^[rR]?(['\"])(.*)\1$", r"\2", text.strip(), flags=re.DOTALL)


def _replace_pattern(value: Any, pattern: str, new: str) -> str:
    # The pattern comes from a record, so one that can take exponential time is refused.
    if len(pattern) > 60 or re.search(
        r"[+*}]\)*[+*{]|\([^)]*[+*|][^)]*\)[+*{]", pattern
    ):
        raise CannotJudge("pattern")
    try:
        return re.sub(pattern, new, str(value)[:_MAX_VALUE])
    except (re.error, IndexError):
        raise CannotJudge("pattern") from None


def read_value(expression: str, value: Any, depth: int = 0) -> Any:
    """What the expression makes of the value. None means the code cannot read it."""
    expression = expression.strip()
    if depth > _MAX_DEPTH or len(expression) > _MAX_EXPRESSION:
        raise CannotJudge("expression is too deep")
    found = _call(expression)
    if found is None or found[2] < len(expression):
        if found is None and re.fullmatch(r"[\w.\[\]'\"$]+", expression):
            return value
        raise CannotJudge(expression[:60])
    name, inside, _ = found
    name = name.upper().removeprefix("SAFE.")
    args = _split(inside)

    def first() -> Any:
        return read_value(args[0], value, depth + 1)

    if name in ("SAFE_CAST", "TRY_CAST", "CAST"):
        match = re.fullmatch(
            r"(.*)\s+AS\s+(\w+)(\s*\([\d\s,]*\))?", inside, re.IGNORECASE | re.DOTALL
        )
        if not match:
            raise CannotJudge(name)
        return _cast(read_value(match[1], value, depth + 1), match[2])
    if name in ("COALESCE", "IFNULL"):
        # A literal default hides an unreadable value, so it does not count as reading it.
        for arg in args:
            if re.fullmatch(r"-?[\d.]+|'[^']*'|\"[^\"]*\"|null", arg, re.IGNORECASE):
                continue
            result = read_value(arg, value, depth + 1)
            if result is not None:
                return result
        return None
    if name in ("JSON_VALUE", "JSON_EXTRACT_SCALAR") and len(args) == 2:
        # The value given is what arrives in the field, so only a deeper path is followed.
        current = _parsed(value)
        for key in _literal(args[1]).split(".")[2:]:
            current = current.get(key) if isinstance(current, dict) else None
        return None if isinstance(current, (dict, list)) else current
    if name == "REGEXP_REPLACE" and len(args) == 3:
        inner = first()
        if inner is None:
            return None
        return _replace_pattern(inner, _literal(args[1]), _literal(args[2]))
    if name == "REPLACE" and len(args) == 3:
        inner = first()
        return (
            None
            if inner is None
            else str(inner).replace(_literal(args[1]), _literal(args[2]))
        )
    if name in ("TRIM", "LOWER", "UPPER") and len(args) == 1:
        return first()
    if name in ("PARSE_TIMESTAMP", "PARSE_DATETIME", "PARSE_DATE") and len(args) > 1:
        inner = read_value(args[1], value, depth + 1)
        return None if inner is None else _stamp(inner, _literal(args[0]))
    if name.endswith("STRPTIME") and len(args) == 2:
        return _stamp(value, _literal(args[1]))
    if name in (
        "DATEUTIL.PARSER.PARSE",
        "DATEUTIL.PARSER.ISOPARSE",
        "PARSER.PARSE",
        "PARSER.ISOPARSE",
        "DATETIME.FROMISOFORMAT",
    ):
        return _iso(value)
    if name in ("FLOAT", "DECIMAL"):
        return _cast(value, "FLOAT64")
    if name == "INT":
        return _cast(value, "INT64")
    raise CannotJudge(name[:40])


_READER = re.compile(
    r"(?<![\w.])(?:SAFE_CAST|TRY_CAST|CAST|COALESCE|IFNULL"
    r"|(?:SAFE\.)?PARSE_(?:TIMESTAMP|DATETIME|DATE)|(?:datetime\.){0,2}strptime"
    r"|(?:dateutil\.)?parser\.(?:iso)?parse|(?:datetime\.){1,2}fromisoformat"
    r"|float|int|Decimal)\s{0,5}\(",
    re.IGNORECASE,
)
_PYTHON = re.compile(
    r"(?i)^(?:datetime|dateutil|parser|strptime|float|int\s*\(|decimal\s*\()"
)


def readers(text: str, field: str | None) -> list[str]:
    """The outermost expressions that turn this field into a typed value."""
    found: list[str] = []
    end = -1
    name = squash(field or "")
    for match in islice(_READER.finditer(text[:MAX_TEXT]), _MAX_READERS):
        if match.start() < end:
            continue
        call = _call(text[match.start() : match.start() + _MAX_EXPRESSION])
        if call is None:
            continue
        stop = match.start() + call[2]
        line_end = text.find("\n", stop)
        shown = text[match.start() : line_end if line_end >= 0 else len(text)]
        expression = text[match.start() : stop]
        # Python code reads a variable, whose name often differs from the field's.
        if name in squash(shown[:_MAX_EXPRESSION]) or _PYTHON.match(expression):
            found.append(expression)
            end = stop
    return found


# ---------------------------------------------------------------- running a rule

_UNITS = {
    "": 1,
    **{u: 1000**n for n, u in enumerate(("k", "mb", "gb", "tb"), 1)},
    "kb": 1000,
    **{u: 1024**n for n, u in enumerate(("ki", "mi", "gi", "ti"), 1)},
}


def _amount(text: str) -> Decimal | None:
    match = re.match(r"([+-]?\d{1,30}(?:\.\d{1,30})?)([a-z]*)", squash(text))
    if not match or match[2] not in _UNITS:
        return None
    return Decimal(match[1]) * _UNITS[match[2]]


def _settings(text: str, field: str) -> list[str]:
    """Every value given to the setting. A dotted name falls back to its last part."""
    full = field.strip()
    for name in dict.fromkeys((full, full.rsplit(".", 1)[-1])):
        found = re.findall(
            rf"(?<![\w.-])[\"']?{re.escape(name)}[\"']?[ \t]*[:=][ \t]*"
            r"(\"[^\"\n]*\"|'[^'\n]*'|[^\s,;{}\[\]][^,;{}\[\]\n]*)",
            text,
        )
        if name and found:
            return found
    return []


def run_rule(
    rule: GuardRule,
    text: str,
    *,
    values: Sequence[str] = (),
    today: date | None = None,
) -> Outcome:
    """Run a guard on one version of the watched place."""
    text = text[:MAX_TEXT]
    code = squash(without_comments(text))
    if not code:
        return "not_shown"
    if rule.kind == "keep":
        ok = bool(rule.fragments) and all(squash(f) in code for f in rule.fragments)
        return "passes" if ok else "blocked"
    if rule.kind == "forbid":
        return "blocked" if any(squash(f) in code for f in rule.fragments) else "passes"
    if rule.kind == "access":
        # ponytail: looks for the role and the accounts in the same text, not the same
        # binding. Parse the policy if one file ever holds several bindings.
        # A member list often leaves out the role it belongs to, so then only the accounts
        # can be checked.
        named = "roles/" in code or not rule.accounts
        ok = (not named or any(squash(role) in code for role in rule.roles)) and all(
            squash(account.rsplit(":", 1)[-1]) in code for account in rule.accounts
        )
        return "passes" if ok else "blocked"
    if rule.kind == "value_fits":
        found = readers(without_comments(text), rule.field)
        incoming = [
            v[:_MAX_VALUE] for v in values or (*rule.good_values, *rule.bad_values)
        ]
        if not found or not incoming:
            return "not_shown"
        try:
            ok = all(
                any(read_value(reader, value) is not None for reader in found)
                for value in incoming
            )
        except CannotJudge:
            return "not_shown"
        return "passes" if ok else "blocked"
    settings = _settings(without_comments(text), rule.field or "")
    if not settings:
        return "not_shown"
    if rule.kind == "one_of":
        allowed = {squash(item) for item in rule.allowed}
        return "passes" if all(squash(s) in allowed for s in settings) else "blocked"
    if rule.kind == "not_expired":
        moments = [re.search(r"\d{4}-\d{2}-\d{2}", s) for s in settings]
        try:
            dates = [date.fromisoformat(m[0]) for m in moments if m]
        except ValueError:
            return "not_shown"
        if len(dates) != len(settings):
            return "not_shown"
        now = today or datetime.now(UTC).date()
        return "passes" if all(day >= now for day in dates) else "blocked"
    amounts = [_amount(s) for s in settings]
    low = _amount(rule.minimum) if rule.minimum else None
    high = _amount(rule.maximum) if rule.maximum else None
    if (low is None and high is None) or None in amounts:
        return "not_shown"
    ok = all(
        (low is None or a >= low) and (high is None or a <= high)
        for a in amounts
        if a is not None
    )
    return "passes" if ok else "blocked"


# ---------------------------------------------------------------- before and after

_HEADER = re.compile(r"(?:diff --git |index [0-9a-f]+\.\.|--- |\+\+\+ |@@(?: |$))")
_ACCOUNT = re.compile(r"[\w.-]+@\[REDACTED\]")


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    items = value.values() if isinstance(value, dict) else value
    return (
        [text for item in items for text in _strings(item)]
        if isinstance(value, (dict, list))
        else []
    )


def _roles(value: Any, removed: bool) -> list[str]:
    """Roles an audit log says were removed or added, in the two common shapes."""
    out: list[str] = []
    if isinstance(value, list):
        return [role for item in value for role in _roles(item, removed)]
    if not isinstance(value, dict):
        return out
    if value.get("action") == ("REMOVE" if removed else "ADD") and value.get("role"):
        out.append(str(value["role"]))
    for key, item in value.items():
        if key == ("bindings_removed" if removed else "bindings_added"):
            out += [
                str(b["role"]) for b in item if isinstance(b, dict) and b.get("role")
            ]
        else:
            out += _roles(item, removed)
    return out


_PAIRS = (
    ("before", "after"),
    ("old", "new"),
    ("old_value", "new_value"),
    ("previous", "current"),
    ("from", "to"),
)
_NAMES = ("field", "setting", "key", "parameter", "name", "path")


def _pairs(value: Any) -> list[tuple[str, str]]:
    """Old and new values that a change record lists side by side."""
    if isinstance(value, list):
        return [pair for item in value for pair in _pairs(item)]
    if not isinstance(value, dict):
        return []
    name = next((str(value[n]) for n in _NAMES if isinstance(value.get(n), str)), "")

    def shown(item: Any) -> str:
        text = item if isinstance(item, str) else json.dumps(item, indent=1)
        return f"{name}: {text}" if name and not isinstance(item, dict) else text

    for old, new in _PAIRS:
        if value.get(old) is not None and value.get(new) is not None:
            return [(shown(value[old]), shown(value[new]))]
    return [pair for item in value.values() for pair in _pairs(item)]


def versions(record: str) -> tuple[str, str]:
    """The text before and after the change a record shows. The same text twice if none."""
    if record.lstrip()[:1] in ("{", "["):
        try:
            data = json.loads(record)
        except (ValueError, RecursionError):
            data = None
        gone, new = _roles(data, True), _roles(data, False)
        if gone:
            who = sorted(set(_ACCOUNT.findall(record)))
            after = [*new, *who] if new else ["(no role left)"]
            return "\n".join([*gone, *who]), "\n".join(after)
        diffs = [
            t for t in _strings(data) if re.search(r"^(?:@@|--- )", t, re.MULTILINE)
        ]
        pairs = _pairs(data)
        if diffs:
            record = "\n".join(diffs)
        elif pairs:
            return "\n".join(p[0] for p in pairs), "\n".join(p[1] for p in pairs)
    unified = re.search(r"^@@", record, re.MULTILINE) is not None
    # A list in YAML also starts with a dash. Without a sign of a diff nothing was removed,
    # or a version that never existed would count as proof.
    if not unified and not re.search(
        r"^(?:--- |\s*~ |\s*\+\s*\S)|\bdiff\b", record, re.MULTILINE | re.IGNORECASE
    ):
        return record, record
    indent = "" if unified else r"\s*"
    before: list[str] = []
    after = []
    for line in record.split("\n"):
        if _HEADER.match(line):
            continue
        if re.match(indent + r"-(?!-)", line):
            before.append(line.replace("-", " ", 1))
        elif re.match(indent + r"\+", line):
            after.append(line.replace("+", " ", 1))
        else:
            before.append(line)
            after.append(line)
    return "\n".join(before), "\n".join(after)


def with_patch(current: str, patch: str) -> str:
    """The whole text after the patch, or only the patched lines if they are not found."""
    hunks: list[tuple[list[str], list[str]]] = [([], [])]
    for line in patch.split("\n"):
        if _HEADER.match(line):
            hunks.append(([], []))
            continue
        old, new = hunks[-1]
        if not line.startswith("+"):
            old.append(line[1:] if line[:1] in "- " else line)
        if not line.startswith("-"):
            new.append(line[1:] if line[:1] in "+ " else line)
    lines = current.split("\n")
    for old, new in hunks:
        wanted = [squash(line) for line in old if line.strip()]
        if not wanted:
            if any(line.strip() for line in new):
                return versions(patch)[1]
            continue
        kept = [i for i, line in enumerate(lines) if line.strip()]
        have = [squash(lines[i]) for i in kept]
        size = len(wanted)
        at = next(
            (i for i in range(len(have) - size + 1) if have[i : i + size] == wanted),
            None,
        )
        if at is None:
            return versions(patch)[1]
        lines[kept[at] : kept[at + size - 1] + 1] = new
    return "\n".join(lines)


def watches(rule: GuardRule, path: str, text: str) -> bool:
    """True when this file is the place the guard is about."""
    name = squash(path.rsplit("/", 1)[-1])
    place = squash(rule.place)
    if name and (name in place or place.rsplit("/", 1)[-1] in squash(path)):
        return True
    return bool(rule.field) and bool(_settings(text, rule.field or ""))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="causivern_agent.guard",
        description="Run the guard from an approval package on a new version of a file.",
    )
    parser.add_argument("package", type=Path)
    parser.add_argument("file", type=Path)
    parser.add_argument(
        "--value", action="append", default=[], help="an arriving value"
    )
    args = parser.parse_args(argv)
    try:
        package = ApprovalPackage.model_validate_json(args.package.read_bytes())
        text = args.file.read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"error: {type(exc).__name__}: could not read the input", file=sys.stderr)
        return 2
    if package.guard is None:
        print("error: this package has no guard", file=sys.stderr)
        return 2
    result = run_rule(package.guard.rule, text, values=args.value)
    label = {"passes": "PASSES", "blocked": "BLOCKED", "not_shown": "CANNOT JUDGE"}
    print(f"{label[result]}: {package.guard.title}")
    return {"passes": 0, "blocked": 1, "not_shown": 2}[result]


if __name__ == "__main__":
    raise SystemExit(main())
