"""Bounded, deterministic ingestion of untrusted incident bundles.

Raw content stays in the adapter. Callers must sanitize it before constructing
public records or passing evidence to a model.
"""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal, Protocol, Self
from uuid import NAMESPACE_URL, UUID, uuid5

import simplejson
from causivern_contracts.models import (
    Identifier,
    Incident,
    Signal,
    SourceKind,
    Text,
    Timestamp,
    nonblank,
)
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

MAX_BUNDLE_BYTES = 10 * 1024 * 1024
MAX_RECORDS = 10_000
MAX_SIGNALS = 1_000
MAX_IMPACT_SUMMARY_CHARS = 1_000
MAX_SLA_MINUTES = 525_600
_CONTEXT_COMPONENT = "bundle"
_CONTEXT_IMPACT_SOURCE_ID = "causivern:business-impact"
_CONTEXT_SLA_SOURCE_ID = "causivern:sla"

# Decimal retains JSON numeric precision without binary float conversion.
type BundleValue = (
    str | int | Decimal | bool | None | list[BundleValue] | dict[str, BundleValue]
)


class BundleError(ValueError):
    """Safe input error without raw record contents."""


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class _SignalInput(_Input):
    source_id: Identifier = Field(repr=False)
    source: SourceKind
    component: Identifier = Field(repr=False)
    observed_at: Timestamp
    summary: Text = Field(repr=False)


class _RecordInput(_Input):
    source_id: Identifier = Field(repr=False)
    source: SourceKind
    component: Identifier = Field(repr=False)
    source_locator: Identifier | None = Field(default=None, repr=False)
    observed_at: Timestamp | None = None
    content: BundleValue = Field(repr=False)


class _ImpactInput(_Input):
    level: Literal["low", "medium", "high", "critical"]
    summary: Annotated[
        str,
        Field(min_length=1, max_length=MAX_IMPACT_SUMMARY_CHARS),
        AfterValidator(nonblank),
    ] = Field(repr=False)


class _SlaInput(_Input):
    name: Identifier = Field(repr=False)
    target_minutes: Annotated[int, Field(gt=0, le=MAX_SLA_MINUTES, strict=True)]
    elapsed_minutes: Annotated[int, Field(ge=0, strict=True, le=MAX_SLA_MINUTES)]


class _BundleInput(_Input):
    schema_version: Literal["1.0"]
    bundle_id: Identifier = Field(repr=False)
    created_at: Timestamp
    signals: Annotated[
        tuple[_SignalInput, ...], Field(min_length=1, max_length=MAX_SIGNALS)
    ]
    records: Annotated[tuple[_RecordInput, ...], Field(max_length=MAX_RECORDS)] = ()
    impact: _ImpactInput | None = None
    sla: _SlaInput | None = None

    @model_validator(mode="after")
    def validate_total_records(self) -> Self:
        context_records = int(self.impact is not None) + int(self.sla is not None)
        if len(self.records) + context_records > MAX_RECORDS:
            raise ValueError("too many records")
        return self


@dataclass(frozen=True)
class RecordMetadata:
    id: UUID
    source: SourceKind
    component: str = field(repr=False)
    locator: str
    observed_at: datetime | None
    source_id: str = field(repr=False)
    source_locator: str | None = field(repr=False)


@dataclass(frozen=True)
class SourceRecord:
    metadata: RecordMetadata
    content: str = field(repr=False)
    content_kind: Literal["text", "json"]


@dataclass(frozen=True)
class _NormalizedSignal:
    id: UUID
    source: SourceKind
    component: str = field(repr=False)
    observed_at: datetime
    summary: str = field(repr=False)
    source_id: str = field(repr=False)


@dataclass(frozen=True)
class SignalProvenance:
    id: UUID
    source: SourceKind
    source_id: str = field(repr=False)


@dataclass(frozen=True)
class ImpactContext:
    level: Literal["low", "medium", "high", "critical"]
    summary: str = field(repr=False)
    locator: str


@dataclass(frozen=True)
class SlaContext:
    name: str = field(repr=False)
    target_minutes: int
    elapsed_minutes: int
    locator: str


class RecordQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    source: SourceKind | None = None
    component: Identifier | None = Field(default=None, repr=False)
    since: Timestamp | None = None
    until: Timestamp | None = None
    offset: Annotated[int, Field(ge=0)] = 0
    limit: Annotated[int, Field(ge=1, le=500)] = 100

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.since and self.until and self.until < self.since:
            raise ValueError("invalid record time range")
        return self


class SourceAdapter(Protocol):
    """Adapters expose bounded metadata queries and read-by-ID only."""

    def list_records(self, query: RecordQuery) -> tuple[RecordMetadata, ...]: ...

    def read_record(self, record_id: UUID) -> SourceRecord: ...


def _unique_source_ids(items: Sequence[_SignalInput | _RecordInput]) -> None:
    keys = {(item.source, item.source_id) for item in items}
    if len(keys) != len(items):
        raise BundleError("duplicate source record identifier")


def _reject_duplicate_keys(
    pairs: list[tuple[str, BundleValue]],
) -> dict[str, BundleValue]:
    result: dict[str, BundleValue] = {}
    for key, value in pairs:
        if key in result:
            raise BundleError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_nonfinite(_: str) -> None:
    raise BundleError("nonfinite JSON number")


def _validate_unicode(value: BundleValue) -> None:
    if isinstance(value, str):
        value.encode("utf-8")
    elif isinstance(value, list):
        for item in value:
            _validate_unicode(item)
    elif isinstance(value, dict):
        for key, item in value.items():
            key.encode("utf-8")
            _validate_unicode(item)


def _identifier(namespace: UUID, kind: str, source: SourceKind, source_id: str) -> UUID:
    return uuid5(
        namespace, json.dumps([kind, source, source_id], separators=(",", ":"))
    )


def _matches(record: RecordMetadata, query: RecordQuery) -> bool:
    return (
        (query.source is None or record.source == query.source)
        and (query.component is None or record.component == query.component)
        and (
            query.since is None
            or (record.observed_at is not None and record.observed_at >= query.since)
        )
        and (
            query.until is None
            or (record.observed_at is not None and record.observed_at <= query.until)
        )
    )


class BundleAdapter:
    """Immutable snapshot of a bounded bundle with opaque stable record IDs."""

    def __init__(self, data: _BundleInput) -> None:
        _unique_source_ids(data.signals)
        _unique_source_ids(data.records)
        self._incident_id = uuid5(
            NAMESPACE_URL, "causivern:bundle:v1:" + data.bundle_id
        )
        self._created_at = data.created_at
        self._signals = tuple(
            _NormalizedSignal(
                id=_identifier(
                    self._incident_id, "signal", item.source, item.source_id
                ),
                source=item.source,
                component=item.component,
                observed_at=item.observed_at,
                summary=item.summary,
                source_id=item.source_id,
            )
            for item in data.signals
        )
        records: dict[UUID, SourceRecord] = {}
        for item in data.records:
            record_id = _identifier(
                self._incident_id, "record", item.source, item.source_id
            )
            metadata = RecordMetadata(
                id=record_id,
                source=item.source,
                component=item.component,
                locator=f"bundle:{self._incident_id}/{record_id}",
                observed_at=item.observed_at,
                source_id=item.source_id,
                source_locator=item.source_locator,
            )
            content = (
                item.content
                if isinstance(item.content, str)
                else simplejson.dumps(
                    item.content,
                    use_decimal=True,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                )
            )
            records[record_id] = SourceRecord(
                metadata, content, "text" if isinstance(item.content, str) else "json"
            )
        self._impact: ImpactContext | None = None
        self._sla: SlaContext | None = None
        existing = {(item.source, item.source_id) for item in data.records}

        def add_context(source_id: str, payload: dict[str, BundleValue]) -> str:
            if (SourceKind.METADATA, source_id) in existing:
                raise BundleError("duplicate source record identifier")
            record_id = _identifier(
                self._incident_id, "record", SourceKind.METADATA, source_id
            )
            locator = f"bundle:{self._incident_id}/{record_id}"
            metadata = RecordMetadata(
                id=record_id,
                source=SourceKind.METADATA,
                component=_CONTEXT_COMPONENT,
                locator=locator,
                observed_at=None,
                source_id=source_id,
                source_locator=None,
            )
            content = simplejson.dumps(
                payload,
                use_decimal=True,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            )
            records[record_id] = SourceRecord(metadata, content, "json")
            return locator

        if data.impact is not None:
            locator = add_context(
                _CONTEXT_IMPACT_SOURCE_ID,
                {
                    "kind": "business_impact",
                    "level": data.impact.level,
                    "summary": data.impact.summary,
                },
            )
            self._impact = ImpactContext(
                data.impact.level, data.impact.summary, locator
            )
        if data.sla is not None:
            locator = add_context(
                _CONTEXT_SLA_SOURCE_ID,
                {
                    "kind": "sla",
                    "name": data.sla.name,
                    "target_minutes": data.sla.target_minutes,
                    "elapsed_minutes": data.sla.elapsed_minutes,
                },
            )
            self._sla = SlaContext(
                data.sla.name,
                data.sla.target_minutes,
                data.sla.elapsed_minutes,
                locator,
            )
        self._records = records
        self._metadata = tuple(
            sorted(
                (record.metadata for record in records.values()),
                key=lambda record: (
                    record.observed_at is None,
                    record.observed_at or self._created_at,
                    record.id.int,
                ),
            )
        )

    @classmethod
    def from_json(cls, payload: bytes) -> Self:
        if (
            not isinstance(payload, bytes)
            or not payload
            or len(payload) > MAX_BUNDLE_BYTES
        ):
            raise BundleError("bundle size outside allowed limits")
        try:
            raw = json.loads(
                payload.decode("utf-8"),
                object_pairs_hook=_reject_duplicate_keys,
                parse_constant=_reject_nonfinite,
                parse_float=Decimal,
            )
            _validate_unicode(raw)
            return cls(_BundleInput.model_validate(raw))
        except BundleError:
            raise
        except (
            ValueError,
            UnicodeError,
            RecursionError,
            ValidationError,
            ArithmeticError,
        ):
            # Raw input and Pydantic error details can contain credentials/PII.
            raise BundleError("invalid incident bundle") from None

    @property
    def incident_id(self) -> UUID:
        return self._incident_id

    @property
    def impact(self) -> ImpactContext | None:
        return self._impact

    @property
    def sla(self) -> SlaContext | None:
        return self._sla

    def signal_provenance(self, signal_id: UUID) -> SignalProvenance:
        for signal in self._signals:
            if signal.id == signal_id:
                return SignalProvenance(signal.id, signal.source, signal.source_id)
        raise BundleError("source signal not found")

    def project_incident(self, sanitize: Callable[[str], str]) -> Incident:
        """An explicit trusted redactor is required to build the public contract."""
        try:
            return Incident(
                schema_version="1.0",
                id=self._incident_id,
                created_at=self._created_at,
                signals=tuple(
                    Signal(
                        id=signal.id,
                        source=signal.source,
                        component=sanitize(signal.component),
                        observed_at=signal.observed_at,
                        summary=sanitize(signal.summary),
                    )
                    for signal in self._signals
                ),
            )
        except Exception:  # noqa: BLE001
            # Sanitizer errors may include raw source text.
            raise BundleError("incident projection failed") from None

    def list_records(self, query: RecordQuery) -> tuple[RecordMetadata, ...]:
        query = RecordQuery.model_validate(query.model_dump())
        matches = tuple(record for record in self._metadata if _matches(record, query))
        return matches[query.offset : query.offset + query.limit]

    def read_record(self, record_id: UUID) -> SourceRecord:
        try:
            return self._records[record_id]
        except KeyError:
            raise BundleError("source record not found") from None
