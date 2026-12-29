"""Turn an unfamiliar incident folder, zip or JSON file into a v1 bundle.

Organizers and on-call tools export incidents in many shapes. This adapter reads them
as data only: file names and field names decide the source kind, never the content's
meaning. It does not extract archives to disk, follow links or read outside the input.
The v1 envelope in bundles.py stays the only format the agent itself accepts.
"""

import csv
import io
import json
import re
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
from typing import IO, Any

import simplejson
from causivern_contracts.models import SourceKind

from .bundles import MAX_BUNDLE_BYTES, MAX_RECORDS, BundleAdapter, BundleError
from .tools import MAX_EVIDENCE_CHARS

MAX_FILES = 2_000
# Long text is split into pieces of this size. The evidence tools show at most
# MAX_EVIDENCE_CHARS of one record, so a longer piece would hide its own end. The gap
# leaves room for a mask that is longer than the secret it replaces.
MAX_CONTENT = MAX_EVIDENCE_CHARS - 200
_CHUNK_LINES = 40

# File extensions that decide the source kind before any name match. A Kubernetes
# deployment YAML is configuration even though its name contains "deploy".
_EARLY_SUFFIXES = {
    ".yaml": SourceKind.CONFIG,
    ".yml": SourceKind.CONFIG,
    ".tf": SourceKind.CONFIG,
    ".toml": SourceKind.CONFIG,
    ".ini": SourceKind.CONFIG,
    ".cfg": SourceKind.CONFIG,
    ".conf": SourceKind.CONFIG,
    ".properties": SourceKind.CONFIG,
    ".log": SourceKind.LOG,
    ".out": SourceKind.LOG,
    ".err": SourceKind.LOG,
    ".patch": SourceKind.CHANGE,
    ".diff": SourceKind.CHANGE,
}

# First match wins. Matched against the file path or a JSON section name.
_KINDS: tuple[tuple[re.Pattern[str], SourceKind], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), kind)
    for pattern, kind in (
        (
            r"past|histor(?:y|ical)_?incident|postmortem|runbook|similar",
            SourceKind.INCIDENT,
        ),
        (r"alert|signal|page(?:r|s)\b|symptom|ticket", SourceKind.ALERT),
        (r"commit|change|deploy|release|diff|patch|pull|git|audit", SourceKind.CHANGE),
        (r"metric|monitor|timeseries|stats|slo", SourceKind.METRIC),
        (
            r"execution|dag|task|job|pipeline_?run|(?:^|[/_.-])runs?(?:$|[/_.-])|history",
            SourceKind.EXECUTION,
        ),
        (
            r"config|settings?|manifest|terraform|helm|env|iam|polic(?:y|ies)|\.(?:ya?ml|tf|toml|ini|cfg|conf|properties)$",
            SourceKind.CONFIG,
        ),
        (
            r"metadata|lineage|schema|catalog|dependenc|topology|owner|service_?map",
            SourceKind.METADATA,
        ),
        (
            r"sample|source_?data|data_?profile|rows|\.(?:csv|tsv|parquet)$",
            SourceKind.SOURCE_DATA,
        ),
        (r"\.(?:py|sql|java|scala|go|ts|js|sh|kt)$|code|repo|src/", SourceKind.CODE),
        (r"log|trace|event|stderr|stdout|\.(?:log|out|err)$", SourceKind.LOG),
    )
)
_TIME_KEYS = (
    "observed_at",
    "timestamp",
    "time",
    "ts",
    "@timestamp",
    "datetime",
    "date",
    "created_at",
    "started_at",
    "start_time",
    "start_date",
    "occurred_at",
    "event_time",
    "eventtime",
    "merged_at",
    "deployed_at",
    "fired_at",
    "last_timestamp",
    "lasttimestamp",
    "first_timestamp",
    "firsttimestamp",
    "creation_timestamp",
    "creationtimestamp",
    "generated_at",
    "generatedat",
    "startsat",
    "activeat",
    "endsat",
    "completed_at",
    "completedat",
    "finished_at",
    "updated_at",
    "last_observed_time",
    "lastobservedtime",
)
_COMPONENT_KEYS = (
    "component",
    "source_component",
    "service",
    "service_name",
    "app",
    "application",
    "resource",
    "resource_name",
    "pipeline",
    "pipeline_id",
    "job",
    "job_name",
    "job_id",
    "task_id",
    "dag_id",
    "unique_id",
    "table",
    "table_id",
    "table_name",
    "dataset",
    "pod",
    "pod_name",
    "container",
    "container_name",
    "host",
    "instance",
    "full_name",
    "project_name",
    "repo",
    "repository",
    "name",
    "alertname",
    "logger",
)
_SUMMARY_KEYS = (
    "summary",
    "title",
    "message",
    "description",
    "alert",
    "alert_name",
    "alertname",
    "name",
    "text",
)
# Lists with these names hold mixed records, so each record says what it is.
_MIXED = re.compile(
    r"^(?:records?|items?|entries|evidence|data|results?|incidents?)$", re.IGNORECASE
)
_KIND_KEYS = ("source", "source_type", "record_type", "kind", "type", "category")
_ALERT_KEYS = {"alert", "alertname", "alert_name", "alert_id", "fired_at"}
_DICT_WRAPPERS = (
    "resource",
    "involvedobject",
    "repository",
    "commit",
    "annotations",
    "labels",
    "commonannotations",
    "commonlabels",
    "metadata",
    "tags",
    "jsonpayload",
    "protopayload",
)
_TIME_LIST_WRAPPERS = ("timing",)
_WRAPPER_KEYS = ("data", "payload", "response", "result", "body")
_STAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}(?:[T ]|,\s*)\d{2}:\d{2}"
    r"(?::\d{2}(?:[.,]\d{1,9})?)?(?:Z|[+-]\d{2}:?\d{2})?"
)
_GIT_DATE = re.compile(
    r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+"
    r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+"
    r"\d{1,2}\s+\d{2}:\d{2}:\d{2}\s+\d{4}\s+[+-]\d{4}"
)
_DBT_UNIQUE = re.compile(
    r"^(?:model|seed|snapshot|test|source|analysis|exposure|metric|unit_test)"
    r"\.[^.]+(?:\.[^.]+)+$"
)
_GITHUB_COMMIT_URL = re.compile(
    r"github\.com/([^/\s]+/[^/\s]+)/(?:commit|pull)/", re.IGNORECASE
)


# These names say more than the file extension: `alert.yaml` is an alert, not a setting.
_NAMED_ALERT = re.compile(
    r"(?:^|[/_.-])(?:alerts?|signals?|pages?|symptoms?|tickets?)(?:$|[/_.-])",
    re.IGNORECASE,
)
# Alerting rules and alert routing are settings, even in a file called `alerts.yaml`.
_ALERT_SETTINGS = re.compile(r"^\s*(?:-\s*)?(?:expr|route|receivers):", re.MULTILINE)
_GIT_TEXT = re.compile(
    r"\s*(?:commit [0-9a-f]{7,40}\b|From [0-9a-f]{40}\b|diff --git )"
)
_TERRAFORM_PLAN = re.compile(
    r"^\s*(?:Terraform will perform the following actions"
    r"|Plan: \d+ to add, \d+ to change, \d+ to destroy)",
    re.MULTILINE,
)
_YAML_KIND = re.compile(r"^kind:\s*[\"']?(\w+)", re.MULTILINE)


def _named_kind(label: str) -> SourceKind | None:
    path = label.split("#", 1)[0]
    suffix = PurePosixPath(path).suffix.lower()
    if _KINDS[0][0].search(path):
        return SourceKind.INCIDENT
    if suffix in _EARLY_SUFFIXES and _NAMED_ALERT.search(path):
        return SourceKind.ALERT
    if suffix in _EARLY_SUFFIXES:
        return _EARLY_SUFFIXES[suffix]
    return next((kind for pattern, kind in _KINDS if pattern.search(label)), None)


def kind_of(label: str) -> SourceKind:
    return _named_kind(label) or SourceKind.LOG


def _text_kind(label: str, body: str) -> SourceKind:
    """The kind of a text file. A few exports are recognized by how they begin."""
    kind = kind_of(label)
    suffix = PurePosixPath(label).suffix.lower()
    if _GIT_TEXT.match(body):
        return SourceKind.CHANGE
    if suffix in (".yaml", ".yml"):
        objects = {name.lower() for name in _YAML_KIND.findall(body)}
        if objects and objects <= {"event", "eventlist"}:
            return SourceKind.LOG
        if kind == SourceKind.ALERT and _ALERT_SETTINGS.search(body):
            return SourceKind.CONFIG
    # A `.log` file keeps its lines: it may hold a failed apply after the plan.
    if kind == SourceKind.LOG and suffix != ".log" and _TERRAFORM_PLAN.search(body):
        return SourceKind.CONFIG
    return kind


def _is_github_commit(item: dict[str, Any]) -> bool:
    lowered = {str(key).lower(): value for key, value in item.items()}
    return isinstance(lowered.get("commit"), dict) and bool(
        {"sha", "files", "html_url"} & lowered.keys()
    )


def _is_dbt_manifest(item: dict[str, Any]) -> bool:
    metadata = item.get("metadata")
    if not isinstance(metadata, dict):
        return False
    schema = metadata.get("dbt_schema_version")
    return isinstance(schema, str) and "/manifest/" in schema


def _is_gcp_log(item: dict[str, Any]) -> bool:
    lowered = {str(key).lower() for key in item}
    return bool({"logname", "jsonpayload", "protopayload", "textpayload"} & lowered)


def _is_dbt_result(item: dict[str, Any]) -> bool:
    lowered = {str(key).lower(): value for key, value in item.items()}
    unique = lowered.get("unique_id")
    return (
        isinstance(unique, str)
        and bool(_DBT_UNIQUE.match(unique))
        and "status" in lowered
        and bool({"execution_time", "timing", "adapter_response"} & lowered.keys())
    )


def _own_kind(item: dict[str, Any]) -> SourceKind | None:
    """What a record says it is, for exports whose file and section names do not."""
    lowered = {str(key).lower(): value for key, value in item.items()}
    manifest_kind = lowered.get("kind")
    if (
        isinstance(manifest_kind, str)
        and "apiversion" in lowered
        and isinstance(lowered.get("metadata"), dict)
    ):
        # Kubernetes objects describe state; Events are time-stamped observations.
        return SourceKind.LOG if manifest_kind.lower() == "event" else SourceKind.CONFIG
    for key in _KIND_KEYS:
        value = lowered.get(key)
        if isinstance(value, str) and (kind := _named_kind(value)):
            return kind
    if _ALERT_KEYS & lowered.keys():
        return SourceKind.ALERT
    labels = lowered.get("labels")
    if isinstance(labels, dict) and _ALERT_KEYS & {str(key).lower() for key in labels}:
        return SourceKind.ALERT
    if _is_github_commit(item):
        return SourceKind.CHANGE
    if _is_dbt_result(item):
        return SourceKind.EXECUTION
    if _is_gcp_log(item):
        return SourceKind.LOG
    return None


class _RepeatedKey(ValueError):
    """Standard parsing would silently keep only the last value."""


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise _RepeatedKey("an object repeats a key")
    return result


def _loads(text: str | bytes) -> Any:
    """Parse without losing repeated keys or digits."""
    return json.loads(
        text, parse_float=Decimal, parse_constant=str, object_pairs_hook=_pairs
    )


def _time(value: Any) -> str | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)) and 1e9 <= value < 4e12:
        return datetime.fromtimestamp(
            float(value) / (1000 if value > 1e11 else 1), UTC
        ).isoformat()
    if not isinstance(value, str):
        return None
    hit = _STAMP.search(value)
    if hit is None:
        git_hit = _GIT_DATE.search(value)
        if git_hit is None:
            return None
        try:
            moment = datetime.strptime(git_hit.group(), "%a %b %d %H:%M:%S %Y %z")
        except ValueError:
            return None
        return moment.astimezone(UTC).isoformat()
    text = re.sub(r"^(\d{4}-\d{2}-\d{2})[ ,]+", r"\1T", hit.group())
    text = re.sub(r"(\d{2}:\d{2}:\d{2}),(\d+)", r"\1.\2", text)
    if re.search(r"[+-]\d{4}$", text):
        text = text[:-2] + ":" + text[-2:]
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.year < 1970:
        return None
    # A time without a zone is read as UTC; the original text stays in the content.
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).isoformat()


def _usable(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _find_value(
    item: dict[str, Any], keys: Iterable[str], depth: int = 0
) -> str | None:
    lowered = {str(key).lower(): value for key, value in item.items()}
    for key in keys:
        value = lowered.get(key)
        if _usable(value):
            return value
    if depth >= 4:
        return None
    for wrapper in _DICT_WRAPPERS:
        inner = lowered.get(wrapper)
        if isinstance(inner, dict):
            found = _find_value(inner, keys, depth + 1)
            if found is not None:
                return found
    return None


def _time_from_item(item: dict[str, Any], depth: int = 0) -> str | None:
    lowered = {str(key).lower(): value for key, value in item.items()}
    for key in _TIME_KEYS:
        value = lowered.get(key)
        if isinstance(value, (str, int, float, Decimal)) and not isinstance(
            value, bool
        ):
            parsed = _time(value)
            if parsed is not None:
                return parsed
    if depth >= 4:
        return None
    for wrapper in (*_DICT_WRAPPERS, "author", "committer"):
        inner = lowered.get(wrapper)
        if isinstance(inner, dict):
            found = _time_from_item(inner, depth + 1)
            if found is not None:
                return found
    for wrapper in _TIME_LIST_WRAPPERS:
        inner = lowered.get(wrapper)
        if isinstance(inner, list):
            for entry in inner:
                if isinstance(entry, dict):
                    found = _time_from_item(entry, depth + 1)
                    if found is not None:
                        return found
    return None


def _component(item: dict[str, Any], fallback: str) -> str:
    lowered = {str(key).lower(): value for key, value in item.items()}
    repository = lowered.get("repository")
    if isinstance(repository, dict):
        full = repository.get("full_name")
        if _usable(full):
            return _name(full, fallback)
    html_url = lowered.get("html_url")
    if isinstance(html_url, str) and (match := _GITHUB_COMMIT_URL.search(html_url)):
        return match.group(1)
    if _is_github_commit(item):
        files = lowered.get("files")
        if isinstance(files, list):
            for entry in files:
                if isinstance(entry, dict) and _usable(entry.get("filename")):
                    return _name(entry["filename"], fallback)
    value = _find_value(item, _COMPONENT_KEYS)
    if value is not None:
        text = _name(value, fallback)
        if _DBT_UNIQUE.match(text):
            text = text.rsplit(".", 1)[1]
        return text
    return fallback


def _summary(item: dict[str, Any]) -> str:
    value = _find_value(item, _SUMMARY_KEYS)
    if value is not None:
        return _name(value, simplejson.dumps(item)[:500])
    return _name(simplejson.dumps(item)[:500], "alert")


def _name(value: Any, fallback: str) -> str:
    text = value if isinstance(value, str) else ""
    text = " ".join(text.split())[:200]
    return text or fallback


def _yaml_metadata_name(body: str) -> str | None:
    lines = body.splitlines()
    for index, line in enumerate(lines):
        if not re.match(r"^metadata:\s*(?:#.*)?$", line):
            continue
        child_indent: int | None = None
        for inner in lines[index + 1 :]:
            if not inner.strip() or inner.lstrip().startswith("#"):
                continue
            if not inner[0].isspace():
                break
            indent = len(inner) - len(inner.lstrip())
            if child_indent is None:
                child_indent = indent
            if indent < child_indent:
                break
            if indent > child_indent:
                continue
            match = re.match(r"^\s*name:\s*(.+?)\s*$", inner)
            if not match:
                continue
            raw = match.group(1)
            if raw[:1] in ("'", '"'):
                quote = raw[0]
                end = raw.find(quote, 1)
                raw = raw[1:end] if end > 0 else raw[1:]
            else:
                raw = raw.split("#", 1)[0].strip()
            value = " ".join(raw.split())[:200]
            if value:
                return value
        break
    return None


def _terraform_name(body: str) -> str | None:
    for pattern in (
        r"^\s*#\s+([A-Za-z0-9_][\w.-]*(?:\[[^\]]+\])?)\s+(?:will|must|has|is|was)\b",
        r'^\s*resource\s+"[^"]+"\s+"([^"]+)"',
        r'^\s*data\s+"[^"]+"\s+"([^"]+)"',
    ):
        hit = re.search(pattern, body, re.MULTILINE)
        if hit:
            address = re.sub(r"\[.*\]$", "", hit.group(1))
            name = address.split(".")[-1]
            if name:
                return name[:200]
    return None


def _config_component(content: str, label: str) -> str:
    suffix = PurePosixPath(label.split("#", 1)[0]).suffix.lower()
    if suffix in (".yaml", ".yml") and (name := _yaml_metadata_name(content)):
        return name
    if re.search(
        r"\bTerraform\b|^\s*#\s+\S+\s+(?:will|must)\b", content, re.MULTILINE
    ) and (name := _terraform_name(content)):
        return name
    return PurePosixPath(label).stem


# A private key is masked as one block, so it must never be split between records.
_UNITS = re.compile(
    r"[^\n]*-----BEGIN [A-Z ]{0,40}PRIVATE KEY-----[\s\S]{0,16384}?"
    r"-----END [A-Z ]{0,40}PRIVATE KEY-----[^\n]*\n?"
    r"|[^\n]*\n|[^\n]+\Z"
)


def _units(body: str) -> Iterator[tuple[int, str]]:
    """(line number, text) for each line. A private key counts as one line."""
    number = 1
    for match in _UNITS.finditer(body.replace("\r\n", "\n")):
        yield number, match.group()
        number += match.group().count("\n")


def _pieces(
    units: Iterable[tuple[int, str]], max_lines: int | None = None
) -> Iterator[tuple[int, str]]:
    """Group lines up to MAX_CONTENT. Yields (first line number, text), losing nothing.

    A single longer line stays whole. Cutting it could separate a secret from the name
    that marks it for masking, and a search still shows the part of it that matches.
    """
    first, used, group = 0, 0, list[str]()
    for number, text in units:
        if group and (
            used + len(text) > MAX_CONTENT or (max_lines and len(group) >= max_lines)
        ):
            yield first, "".join(group)
            used, group = 0, []
        if not group:
            first = number
        group.append(text)
        used += len(text)
    if group:
        yield first, "".join(group)


class _Builder:
    def __init__(self) -> None:
        self.signals: list[dict[str, Any]] = []
        self.records: list[dict[str, Any]] = []

    def add(
        self,
        kind: SourceKind,
        component: str,
        content: Any,
        at: str | None,
        locator: str,
    ) -> None:
        if content in (None, "", [], {}):
            return
        if len(self.records) >= MAX_RECORDS - 2:
            raise BundleError("incident holds too many records")
        number = len(self.records) + 1
        self.records.append(
            {
                "source_id": f"{kind.value}-{number}",
                "source": kind.value,
                "component": component,
                "source_locator": re.sub(r"[^A-Za-z0-9_./:@#-]", "_", locator)[:400]
                or "input",
                "content": content,
            }
            | ({"observed_at": at} if at else {})
        )

    def signal(self, component: str, summary: str, at: str | None) -> None:
        self.signals.append(
            {
                "source_id": f"signal-{len(self.signals) + 1}",
                "source": "alert",
                "component": component,
                "observed_at": at,
                "summary": summary[:2000],
            }
        )

    def item(
        self,
        kind: SourceKind | None,
        value: Any,
        fallback: str,
        locator: str,
        default_at: str | None = None,
    ) -> None:
        """One JSON value: an object becomes a record, a list becomes one per element.

        Without a kind from the file or section name, each record decides its own.
        """
        if isinstance(value, list):
            for position, element in enumerate(value):
                self.item(kind, element, fallback, f"{locator}#{position}", default_at)
            return
        if not isinstance(value, dict):
            text = value if isinstance(value, str) else simplejson.dumps(value)
            self.add(
                kind or SourceKind.LOG,
                fallback,
                text,
                _time(text) or default_at,
                locator,
            )
            return
        kind = kind or _own_kind(value) or SourceKind.LOG
        component = _component(value, fallback)
        at = _time_from_item(value) or default_at
        self.add(kind, component, value, at, locator)
        if kind == SourceKind.ALERT:
            self.signal(component, _summary(value), at)

    def _dbt_manifest(self, value: dict[str, Any], label: str) -> None:
        metadata = value.get("metadata")
        metadata = metadata if isinstance(metadata, dict) else {}
        at = _time_from_item(metadata) or _time_from_item(value)
        project = _component(metadata, "dbt")
        self.item(
            SourceKind.METADATA,
            metadata,
            project,
            f"{label}#metadata",
            default_at=at,
        )
        handled = {"metadata"}
        for key, inner in value.items():
            if key == "metadata":
                continue
            if (
                isinstance(inner, dict)
                and inner
                and all(isinstance(entry, dict) for entry in inner.values())
            ):
                for entry_id, entry in inner.items():
                    if isinstance(entry, dict):
                        self.item(
                            SourceKind.METADATA,
                            entry,
                            _name(str(entry_id), str(key)),
                            f"{label}#{key}.{entry_id}",
                            default_at=at,
                        )
                handled.add(key)
        rest = {key: inner for key, inner in value.items() if key not in handled}
        if rest:
            self.add(SourceKind.METADATA, project, rest, at, label)

    def document(self, value: Any, label: str) -> None:
        """A JSON document: sections named after sources are split, the rest is one record."""
        stem = PurePosixPath(label).stem
        if isinstance(value, dict):
            if _is_dbt_manifest(value):
                self._dbt_manifest(value, label)
                return
            if _is_github_commit(value):
                self.item(SourceKind.CHANGE, value, stem, label)
                return
            doc_kind = _named_kind(label)
            sections = {
                key: inner
                for key, inner in value.items()
                if isinstance(inner, (list, dict))
                and inner
                and (_named_kind(str(key)) or _MIXED.search(str(key)))
            }
            if not sections:
                lowered = {str(key).lower(): inner for key, inner in value.items()}
                for wrapper in _WRAPPER_KEYS:
                    inner = lowered.get(wrapper)
                    if (
                        isinstance(inner, dict)
                        and inner
                        and any(
                            isinstance(inner_child, (list, dict))
                            and inner_child
                            and (_named_kind(str(key)) or _MIXED.search(str(key)))
                            for key, inner_child in inner.items()
                        )
                    ):
                        self.document(inner, f"{label}#{wrapper}")
                        return
            if sections and not any(
                str(key).lower() in ("message", "content", "log") for key in value
            ):
                rest = {
                    key: inner for key, inner in value.items() if key not in sections
                }
                for key, inner in sections.items():
                    named = _named_kind(str(key))
                    section_kind = named or (
                        doc_kind if _MIXED.search(str(key)) else None
                    )
                    if isinstance(inner, dict) and all(
                        isinstance(v, (dict, list)) for v in inner.values()
                    ):
                        for name, entry in inner.items():
                            self.item(
                                section_kind,
                                entry,
                                _name(str(name), str(key)),
                                f"{label}#{key}.{name}",
                            )
                    else:
                        fallback = _find_value(value, _COMPONENT_KEYS)
                        if fallback is None and isinstance(inner, dict):
                            fallback = _find_value(inner, _COMPONENT_KEYS)
                        self.item(
                            section_kind,
                            inner,
                            _name(fallback, stem),
                            f"{label}#{key}",
                        )
                if rest:
                    self.item(_own_kind(rest) or SourceKind.METADATA, rest, stem, label)
                return
        self.item(_named_kind(label), value, stem, label)

    def text(self, body: str, label: str) -> None:
        kind = _text_kind(label, body)
        component = PurePosixPath(label).stem
        units = list(_units(body.rstrip()))
        if kind == SourceKind.LOG:
            # Keep log lines in small groups so each citation points at a few lines.
            filled = [(number, line) for number, line in units if line.strip()]
            size = 1 if len(filled) <= 400 else _CHUNK_LINES
            for first, piece in _pieces(filled, size):
                piece = piece.rstrip("\n")
                self.add(kind, component, piece, _time(piece), f"{label}#L{first}")
            return
        while units and not units[0][1].strip():
            units.pop(0)
        content = body.strip()
        if not content:
            return
        if kind == SourceKind.CONFIG:
            component = _config_component(content, label)
        timed = kind in (SourceKind.CHANGE, SourceKind.ALERT, SourceKind.CONFIG)
        whole = len(content) <= MAX_CONTENT
        for first, piece in [(1, content)] if whole else _pieces(units):
            self.add(
                kind,
                component,
                piece,
                _time(piece[:4000]) if timed else None,
                label if whole else f"{label}#L{first}",
            )
        if kind == SourceKind.ALERT:
            self.signal(component, content.splitlines()[0], _time(content[:4000]))

    def file(self, label: str, raw: bytes) -> None:
        try:
            body = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            return  # Binary files are not evidence this tool can read.
        suffix = PurePosixPath(label).suffix.lower()
        if suffix in (".json", ".jsonl", ".ndjson"):
            try:
                self.document(_loads(body), label)
                return
            except _RepeatedKey:
                self.text(body, label)  # The text keeps every value.
                return
            except ValueError:
                pass
            for number, line in enumerate(body.splitlines(), 1):
                if line.strip():
                    try:
                        value = _loads(line)
                    except ValueError:
                        value = line
                    self.item(
                        _named_kind(label),
                        value,
                        PurePosixPath(label).stem,
                        f"{label}#L{number}",
                    )
            return
        if suffix in (".csv", ".tsv"):
            rows = list(
                csv.DictReader(
                    io.StringIO(body), delimiter="\t" if suffix == ".tsv" else ","
                )
            )
            for start in range(0, min(len(rows), 2_000), _CHUNK_LINES):
                self.add(
                    kind_of(label),
                    PurePosixPath(label).stem,
                    simplejson.dumps(rows[start : start + _CHUNK_LINES]),
                    None,
                    f"{label}#R{start + 1}",
                )
            return
        self.text(body, label)

    def bundle(self, name: str) -> dict[str, Any]:
        if not self.records:
            raise BundleError(
                "no readable incident records were found; "
                "provide JSON, CSV, YAML or text exports (or a zip of them)"
            )
        times = sorted(
            record["observed_at"] for record in self.records if "observed_at" in record
        )
        latest = max(
            (datetime.fromisoformat(t) for t in times),
            default=datetime(1970, 1, 1, tzinfo=UTC),
        )
        if not self.signals:
            # Something must have started the investigation. Say that it was not given.
            last = next(
                (
                    record
                    for record in reversed(self.records)
                    if record["source"] != SourceKind.METADATA.value
                ),
                self.records[-1],
            )
            self.signal(
                last["component"],
                "No alert was supplied; investigate the supplied records",
                None,
            )
        for signal in self.signals:
            signal["observed_at"] = signal["observed_at"] or latest.isoformat()
        return {
            "schema_version": "1.0",
            "bundle_id": name,
            "created_at": latest.isoformat(),
            "signals": self.signals[:1_000],
            "records": self.records,
        }


def _unzip(source: Path | IO[bytes]) -> Iterator[tuple[str, bytes]]:
    total = count = 0
    with zipfile.ZipFile(source) as archive:
        for info in sorted(archive.infolist(), key=lambda item: item.filename):
            if info.is_dir() or "__MACOSX" in info.filename:
                continue
            count += 1
            if count > MAX_FILES:
                raise BundleError("incident exceeds the size limit")
            # bzip2 and LZMA can inflate hundreds of MiB inside a single read.
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise BundleError("the zip uses an unsupported compression method")
            # The declared size can lie (a zip bomb), so count what really comes out.
            parts: list[bytes] = []
            with archive.open(info) as member:
                while chunk := member.read(1 << 16):
                    total += len(chunk)
                    if total > MAX_BUNDLE_BYTES:
                        raise BundleError("incident exceeds the size limit")
                    parts.append(chunk)
            yield info.filename.replace("\\", "/"), b"".join(parts)


def _files(path: Path) -> Iterator[tuple[str, bytes]]:
    total = count = 0
    if path.is_dir():
        entries: Iterable[tuple[str, int, Any]] = (
            (
                item.relative_to(path).as_posix(),
                item.stat().st_size,
                item.read_bytes,
            )
            for item in sorted(path.rglob("*"))
            if item.is_file()
            and not item.is_symlink()
            and not any(part.startswith(".") for part in item.relative_to(path).parts)
            and path.resolve() in item.resolve().parents
        )
        for label, size, read in entries:
            count, total = count + 1, total + size
            if count > MAX_FILES or total > MAX_BUNDLE_BYTES:
                raise BundleError("incident exceeds the size limit")
            yield label, read()
        return
    if zipfile.is_zipfile(path):
        yield from _unzip(path)
        return
    if path.stat().st_size > MAX_BUNDLE_BYTES:
        raise BundleError("incident exceeds the size limit")
    yield path.name, path.read_bytes()


def load_incident(path: Path) -> bytes:
    """Return v1 bundle bytes for a v1 file, any JSON file, a folder or a zip."""
    if not path.exists() or path.is_symlink():
        raise BundleError("incident path is missing or is a link")
    return _bundle_from(list(_files(path)), path.stem)


def _bundle_from(files: list[tuple[str, bytes]], name: str) -> bytes:
    if len(files) == 1:
        try:
            BundleAdapter.from_json(files[0][1])
            return files[0][1]
        except BundleError:
            if _declares_v1(files[0][1]):
                raise
    return _convert(files, name)


def _declares_v1(raw: bytes) -> bool:
    try:
        document = json.loads(raw)
    except (ValueError, RecursionError):
        return False
    return isinstance(document, dict) and "schema_version" in document


def normalize_upload(body: bytes) -> bytes:
    """Return v1 bundle bytes for an uploaded JSON document or zip archive.

    A document that declares ``schema_version`` is meant to be a v1 bundle, so it is
    returned unchanged and any mistake in it is reported instead of being guessed around.
    """
    if body.startswith(b"PK"):
        try:
            return _bundle_from(list(_unzip(BytesIO(body))), "upload")
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError, zlib.error):
            raise BundleError("the zip file could not be read") from None
    if _declares_v1(body):
        return body
    try:
        document = _loads(body)
    except _RepeatedKey as exc:
        raise BundleError(str(exc)) from None
    except RecursionError:
        raise BundleError("incident is nested too deeply") from None
    except ValueError:
        raise BundleError(
            "no readable incident records were found; "
            "upload a JSON document or a zip archive"
        ) from None
    if not isinstance(document, dict | list) or not document:
        raise BundleError(
            "no readable incident records were found; "
            "upload a JSON document or a zip archive"
        )
    try:
        # Sorted keys give a reformatted copy of the same export the same incident ID.
        canonical = simplejson.dumps(document, sort_keys=True).encode()
    except RecursionError:
        raise BundleError("incident is nested too deeply") from None
    return _convert([("upload.json", canonical)], "upload")


def _convert(files: list[tuple[str, bytes]], name: str) -> bytes:
    builder = _Builder()
    try:
        for label, raw in files:
            builder.file(label, raw)
    except RecursionError:
        raise BundleError("incident is nested too deeply") from None
    digest = sha256(
        b"\0".join(label.encode() + b"\0" + raw for label, raw in files)
    ).hexdigest()
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-") or "incident"
    bundle = simplejson.dumps(
        builder.bundle(f"{slug}-{digest[:12]}"), ensure_ascii=False
    ).encode()
    BundleAdapter.from_json(bundle)
    return bundle
