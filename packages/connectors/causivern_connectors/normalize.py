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

MAX_FILES = 2_000
MAX_CONTENT = 12_000
_CHUNK_LINES = 40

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
    "occurred_at",
    "event_time",
    "merged_at",
    "deployed_at",
    "fired_at",
)
_COMPONENT_KEYS = (
    "component",
    "service",
    "service_name",
    "source_component",
    "resource",
    "resource_name",
    "pipeline",
    "pipeline_id",
    "dag_id",
    "job",
    "job_name",
    "job_id",
    "table",
    "table_id",
    "table_name",
    "dataset",
    "repo",
    "repository",
    "app",
    "application",
    "host",
    "name",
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
_STAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:[.,]\d{1,9})?)?(?:Z|[+-]\d{2}:?\d{2})?"
)


def _named_kind(label: str) -> SourceKind | None:
    return next((kind for pattern, kind in _KINDS if pattern.search(label)), None)


def kind_of(label: str) -> SourceKind:
    return _named_kind(label) or SourceKind.LOG


def _own_kind(item: dict[str, Any]) -> SourceKind | None:
    """What a record says it is, for exports whose file and section names do not."""
    lowered = {str(key).lower(): value for key, value in item.items()}
    for key in _KIND_KEYS:
        value = lowered.get(key)
        if isinstance(value, str) and (kind := _named_kind(value)):
            return kind
    return SourceKind.ALERT if _ALERT_KEYS & lowered.keys() else None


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
    if not isinstance(value, str) or not (hit := _STAMP.search(value)):
        return None
    text = hit.group().replace(",", ".").replace(" ", "T")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    # A time without a zone is read as UTC; the original text stays in the content.
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).isoformat()


def _pick(item: dict[str, Any], keys: Iterable[str]) -> Any:
    lowered = {str(key).lower(): value for key, value in item.items()}
    for key in keys:
        if lowered.get(key) not in (None, "", [], {}):
            return lowered[key]
    # Many exports nest labels one level down.
    for nested in ("labels", "resource", "metadata", "tags"):
        inner = lowered.get(nested)
        if isinstance(inner, dict):
            for key in keys:
                value = {str(k).lower(): v for k, v in inner.items()}.get(key)
                if value not in (None, "", [], {}):
                    return value
    return None


def _name(value: Any, fallback: str) -> str:
    text = value if isinstance(value, str) else ""
    text = " ".join(text.split())[:200]
    return text or fallback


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
        if isinstance(content, str) and len(content) > MAX_CONTENT:
            content = content[:MAX_CONTENT] + " [cut]"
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
        self, kind: SourceKind | None, value: Any, fallback: str, locator: str
    ) -> None:
        """One JSON value: an object becomes a record, a list becomes one per element.

        Without a kind from the file or section name, each record decides its own.
        """
        if isinstance(value, list):
            for position, element in enumerate(value):
                self.item(kind, element, fallback, f"{locator}#{position}")
            return
        if not isinstance(value, dict):
            text = value if isinstance(value, str) else simplejson.dumps(value)
            self.add(kind or SourceKind.LOG, fallback, text, _time(text), locator)
            return
        kind = kind or _own_kind(value) or SourceKind.LOG
        component = _name(_pick(value, _COMPONENT_KEYS), fallback)
        at = _time(_pick(value, _TIME_KEYS))
        self.add(kind, component, value, at, locator)
        if kind == SourceKind.ALERT:
            self.signal(
                component,
                _name(_pick(value, _SUMMARY_KEYS), simplejson.dumps(value)[:500]),
                at,
            )

    def document(self, value: Any, label: str) -> None:
        """A JSON document: sections named after sources are split, the rest is one record."""
        stem = PurePosixPath(label).stem
        if isinstance(value, dict):
            sections = {
                key: inner
                for key, inner in value.items()
                if isinstance(inner, (list, dict))
                and inner
                and (_named_kind(str(key)) or _MIXED.search(str(key)))
            }
            if sections and not _pick(value, ("message", "content", "log")):
                rest = {
                    key: inner for key, inner in value.items() if key not in sections
                }
                for key, inner in sections.items():
                    if isinstance(inner, dict) and all(
                        isinstance(v, (dict, list)) for v in inner.values()
                    ):
                        for name, entry in inner.items():
                            self.item(
                                _named_kind(str(key)),
                                entry,
                                _name(str(name), str(key)),
                                f"{label}#{key}.{name}",
                            )
                    else:
                        self.item(
                            _named_kind(str(key)),
                            inner,
                            _name(_pick(value, _COMPONENT_KEYS), str(key)),
                            f"{label}#{key}",
                        )
                if rest:
                    self.item(_own_kind(rest) or SourceKind.METADATA, rest, stem, label)
                return
        self.item(_named_kind(label), value, stem, label)

    def text(self, body: str, label: str) -> None:
        kind = kind_of(label)
        component = PurePosixPath(label).stem
        if kind == SourceKind.LOG:
            # Keep log lines in small groups so each citation points at a few lines.
            lines = [line for line in body.splitlines() if line.strip()]
            size = 1 if len(lines) <= 400 else _CHUNK_LINES
            for start in range(0, len(lines), size):
                chunk = "\n".join(lines[start : start + size])
                self.add(kind, component, chunk, _time(chunk), f"{label}#L{start + 1}")
            return
        at = (
            _time(body[:2000])
            if kind in (SourceKind.CHANGE, SourceKind.ALERT)
            else None
        )
        self.add(kind, component, body.strip(), at, label)
        if kind == SourceKind.ALERT and body.strip():
            self.signal(component, body.strip().splitlines()[0], at)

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
            raise BundleError("no readable incident records were found")
        times = sorted(
            record["observed_at"] for record in self.records if "observed_at" in record
        )
        latest = max(
            (datetime.fromisoformat(t) for t in times),
            default=datetime(1970, 1, 1, tzinfo=UTC),
        )
        if not self.signals:
            # Something must have started the investigation. Say that it was not given.
            last = self.records[-1]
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
            count, total = count + 1, total + info.file_size
            if count > MAX_FILES or total > MAX_BUNDLE_BYTES:
                raise BundleError("incident exceeds the size limit")
            yield info.filename, archive.read(info)


def _files(path: Path) -> Iterator[tuple[str, bytes]]:
    total = count = 0
    if path.is_dir():
        entries: Iterable[tuple[str, int, Any]] = (
            (str(item.relative_to(path)), item.stat().st_size, item.read_bytes)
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
        if not isinstance(document, dict | list) or not document:
            return body
        # Sorted keys give a reformatted copy of the same export the same incident ID.
        canonical = simplejson.dumps(document, sort_keys=True).encode()
    except _RepeatedKey as exc:
        raise BundleError(str(exc)) from None
    except ValueError:
        return body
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
