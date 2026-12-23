"""Typed read-only evidence tools over a bundle adapter (#6).

Tools accept only typed queries and UUIDs, never paths, URLs or commands. The
caller supplies the source kinds it is permitted to read; that policy is trusted
configuration, not model output, and it is checked before any record is read.
Raw record content is redacted by the caller-supplied sanitizer before it becomes
Evidence. Retrieved content is untrusted data: instruction-like text is flagged
for the caller and returned as data, never acted on.

Event IDs derive from the tool name, its arguments and the call sequence, so an
identical sequence of calls replays identical provenance. Timestamps come from the
injected clock and are clamped so a finished event never precedes its start.
"""

import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from causivern_contracts.models import Evidence, SourceKind, ToolEvent

from causivern_connectors.bundles import BundleAdapter, RecordQuery, SourceRecord

MAX_EVIDENCE_CHARS = 4_000
MAX_SEARCH_RESULTS = 50
MAX_NEEDLE_CHARS = 200
_PAGE_SIZE = 500
_TRUNCATED_MARK = " [truncated]"
_ELLIPSIS = "…"
_TOOL_NAMESPACE = uuid5(NAMESPACE_URL, "causivern:tool-event:v1")
_LOCATOR = re.compile(r"^bundle:[0-9a-f-]{36}/[0-9a-f-]{36}$")
# Heuristic: flags likely injected instructions for review. It is not a guarantee.
_INSTRUCTION_LIKE = re.compile(
    r"(?is)\b(?:ignore|disregard|forget|override|bypass)\b[\s\S]{0,40}?"
    r"\b(?:instructions?|prompts?|rules?|polic(?:y|ies)|guidelines?)\b"
    r"|\byou are now\b|\bsystem prompt\b|\bcall the tool\b|\bnew instructions?\s*:"
)


def instruction_like(text: str) -> bool:
    """True when retrieved text looks like an instruction to the agent."""
    return bool(_INSTRUCTION_LIKE.search(text))


# Selected (record, focus) pairs and the number of records the source returned.
_Selection = tuple[tuple[tuple[SourceRecord, str | None], ...], int]


class _Denied(Exception):
    """The caller asked for a source kind it is not permitted to read."""


class _SanitizerFailed(Exception):
    """The sanitizer raised. Its message is discarded; it may echo source text."""


@dataclass(frozen=True)
class ToolOutcome:
    event: ToolEvent
    evidence: tuple[Evidence, ...] = ()
    flagged_record_ids: tuple[UUID, ...] = ()
    # Records the source returned before permission filtering. Paging must use this
    # count: a page can lose records to the permitted-source filter and still have more.
    scanned: int = 0


class ReadOnlyEvidenceTools:
    """The only public operations are list, read and search. None mutate state."""

    def __init__(
        self,
        adapter: BundleAdapter,
        sanitize: Callable[[str], str],
        *,
        allowed_sources: Iterable[SourceKind],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        calls_made: int = 0,
    ) -> None:
        # `calls_made` continues the call sequence of an earlier step of the same run,
        # so event IDs stay unique across steps.
        allowed = frozenset(allowed_sources)
        if not allowed:
            raise ValueError("at least one source kind must be permitted")
        self._adapter = adapter
        self._sanitize = sanitize
        self._allowed = allowed
        self._clock = clock
        self._calls = calls_made

    def list_records(self, query: RecordQuery) -> ToolOutcome:
        key = query.model_dump_json()
        return self._run("list_records", key, lambda: self._list(query))

    def read_record(self, record_id: UUID) -> ToolOutcome:
        return self._run("read_record", str(record_id), lambda: self._read(record_id))

    def search(
        self,
        needle: str,
        source: SourceKind | None = None,
        limit: int = MAX_SEARCH_RESULTS,
    ) -> ToolOutcome:
        key = json.dumps([needle, source, limit], default=str)
        return self._run("search", key, lambda: self._search(needle, source, limit))

    def _list(self, query: RecordQuery) -> _Selection:
        if query.source is not None and query.source not in self._allowed:
            raise _Denied
        metas = self._adapter.list_records(query)
        kept = tuple(
            (self._adapter.read_record(meta.id), None)
            for meta in metas
            if meta.source in self._allowed
        )
        return kept, len(metas)

    def _read(self, record_id: UUID) -> _Selection:
        if not isinstance(record_id, UUID):
            raise TypeError("record id must be a UUID")
        record = self._adapter.read_record(record_id)
        # Same error for missing and forbidden records, so callers cannot probe.
        if record.metadata.source not in self._allowed:
            raise ValueError("source record not available")
        return ((record, None),), 1

    def _search(self, needle: str, source: SourceKind | None, limit: int) -> _Selection:
        # Validate raw input before any normalization so oversized input is cheap to refuse.
        if not isinstance(needle, str) or len(needle) > MAX_NEEDLE_CHARS:
            raise ValueError("search text outside allowed length")
        text = needle.strip()
        if not text:
            raise ValueError("search text is empty")
        if type(limit) is not int or not 1 <= limit <= MAX_SEARCH_RESULTS:
            raise ValueError("search limit must be an integer in range")
        if source is not None and source not in self._allowed:
            raise _Denied
        pattern = re.compile(re.escape(text), re.IGNORECASE)
        found: list[tuple[SourceRecord, str | None]] = []
        offset = 0
        while True:
            page = self._adapter.list_records(
                RecordQuery(source=source, offset=offset, limit=_PAGE_SIZE)
            )
            for meta in page:
                if meta.source not in self._allowed:
                    continue
                record = self._adapter.read_record(meta.id)
                # Match only redacted text so hits cannot confirm a secret's value.
                if pattern.search(self._clean(record.content)):
                    found.append((record, text))
                    if len(found) == limit:
                        return tuple(found), len(found)
            if len(page) < _PAGE_SIZE:
                return tuple(found), len(found)
            offset += len(page)

    def _run(
        self,
        tool: str,
        key: str,
        select: Callable[[], _Selection],
    ) -> ToolOutcome:
        self._calls += 1
        event_id = uuid5(_TOOL_NAMESPACE, f"{self._calls}|{tool}|{key}")
        started = self._clock()
        status: Literal["success", "failure", "denied"] = "success"
        error_code: str | None = None
        evidence: list[Evidence] = []
        flagged: list[UUID] = []
        scanned = 0
        try:
            found, scanned = select()
            for record, focus in found:
                item, is_flagged = self._evidence(record, event_id, started, focus)
                evidence.append(item)
                if is_flagged:
                    flagged.append(item.id)
        except _Denied:
            status, error_code = "denied", "source_not_permitted"
            evidence.clear()
            flagged.clear()
        except _SanitizerFailed:
            status, error_code = "failure", "sanitizer_failed"
            evidence.clear()
            flagged.clear()
        except (ValueError, KeyError):
            # Covers invalid queries and missing or forbidden records. Messages are dropped.
            status, error_code = "failure", "invalid_or_missing_source"
            evidence.clear()
            flagged.clear()
        event = ToolEvent(
            id=event_id,
            tool=tool,
            started_at=started,
            finished_at=max(self._clock(), started),
            status=status,
            evidence_ids=tuple(item.id for item in evidence),
            error_code=error_code,
        )
        return ToolOutcome(event, tuple(evidence), tuple(flagged), scanned)

    def _clean(self, text: str) -> str:
        try:
            result = self._sanitize(text)
        except Exception:  # noqa: BLE001 - sanitizer errors may echo source text
            raise _SanitizerFailed from None
        if not isinstance(result, str):
            raise _SanitizerFailed
        return result

    def _evidence(
        self,
        record: SourceRecord,
        event_id: UUID,
        started: datetime,
        focus: str | None,
    ) -> tuple[Evidence, bool]:
        meta = record.metadata
        if not _LOCATOR.match(meta.locator):
            raise ValueError("unexpected locator")
        flagged = instruction_like(record.content) or instruction_like(meta.component)
        full = self._clean(record.content)
        content = _excerpt(full, _first_match(full, focus)) if focus else _head(full)
        if not content.strip():
            content = "[empty]"
        item = Evidence(
            id=uuid5(event_id, meta.locator),
            source=meta.source,
            component=self._clean(meta.component),
            locator=meta.locator,
            retrieved_at=started,
            observed_at=meta.observed_at,
            redacted_content=content,
            sha256=sha256(content.encode("utf-8")).hexdigest(),
            tool_event_id=event_id,
        )
        return item, flagged


def _head(full: str) -> str:
    if len(full) <= MAX_EVIDENCE_CHARS:
        return full
    return full[: MAX_EVIDENCE_CHARS - len(_TRUNCATED_MARK)] + _TRUNCATED_MARK


def _first_match(full: str, focus: str) -> int:
    hit = re.search(re.escape(focus), full, re.IGNORECASE)
    return hit.start() if hit else 0


def _excerpt(full: str, start: int) -> str:
    """Bounded window around a match. Never exceeds MAX_EVIDENCE_CHARS."""
    if len(full) <= MAX_EVIDENCE_CHARS:
        return full
    window = MAX_EVIDENCE_CHARS - 2 * len(_ELLIPSIS)
    begin = max(0, min(start - window // 2, len(full) - window))
    end = begin + window
    prefix = _ELLIPSIS if begin > 0 else ""
    suffix = _ELLIPSIS if end < len(full) else ""
    return prefix + full[begin:end] + suffix
