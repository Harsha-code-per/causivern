"""Typed read-only evidence tools over a bundle adapter (#6).

Tools accept only typed queries and UUIDs, never paths, URLs or commands. Raw
record content is redacted by the caller-supplied sanitizer before it becomes
Evidence. Retrieved content is untrusted data: instruction-like text is flagged
for the caller and returned as data, never acted on.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal
from uuid import UUID, uuid4

from causivern_contracts.models import Evidence, SourceKind, ToolEvent

from causivern_connectors.bundles import (
    BundleAdapter,
    RecordQuery,
    SourceRecord,
)

MAX_EVIDENCE_CHARS = 4_000
MAX_SEARCH_RESULTS = 50
MAX_NEEDLE_CHARS = 200
_PAGE_SIZE = 500
_TRUNCATED_MARK = " [truncated]"
_INSTRUCTION_LIKE = re.compile(
    r"(?i)\b(?:ignore|disregard|forget)\b.{0,40}\b(?:instructions?|prompts?|rules)\b"
    r"|\byou are now\b|\bsystem prompt\b|\bcall the tool\b"
)


@dataclass(frozen=True)
class ToolOutcome:
    event: ToolEvent
    evidence: tuple[Evidence, ...] = ()
    flagged_record_ids: tuple[UUID, ...] = ()


class ReadOnlyEvidenceTools:
    """The only public operations are list, read and search. None mutate state."""

    def __init__(
        self,
        adapter: BundleAdapter,
        sanitize: Callable[[str], str],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._adapter = adapter
        self._sanitize = sanitize
        self._clock = clock

    def list_records(self, query: RecordQuery) -> ToolOutcome:
        return self._run(
            "list_records",
            lambda: tuple(
                self._adapter.read_record(meta.id)
                for meta in self._adapter.list_records(query)
            ),
        )

    def read_record(self, record_id: UUID) -> ToolOutcome:
        return self._run("read_record", lambda: (self._adapter.read_record(record_id),))

    def search(
        self,
        needle: str,
        source: SourceKind | None = None,
        limit: int = MAX_SEARCH_RESULTS,
    ) -> ToolOutcome:
        return self._run("search", lambda: self._search(needle, source, limit))

    def _search(
        self, needle: str, source: SourceKind | None, limit: int
    ) -> tuple[SourceRecord, ...]:
        needle = needle.strip().lower()
        if not needle or len(needle) > MAX_NEEDLE_CHARS:
            raise ValueError("search text outside allowed length")
        if not 1 <= limit <= MAX_SEARCH_RESULTS:
            raise ValueError("search limit outside allowed range")
        found: list[SourceRecord] = []
        offset = 0
        while True:
            page = self._adapter.list_records(
                RecordQuery(source=source, offset=offset, limit=_PAGE_SIZE)
            )
            for meta in page:
                record = self._adapter.read_record(meta.id)
                # Match only redacted text so hits cannot confirm a secret's value.
                if needle in self._sanitize(record.content).lower():
                    found.append(record)
                    if len(found) == limit:
                        return tuple(found)
            if len(page) < _PAGE_SIZE:
                return tuple(found)
            offset += len(page)

    def _run(
        self,
        tool: str,
        select: Callable[[], tuple[SourceRecord, ...]],
    ) -> ToolOutcome:
        event_id = uuid4()
        started = self._clock()
        status: Literal["success", "failure"] = "success"
        error_code: str | None = None
        evidence: list[Evidence] = []
        flagged: list[UUID] = []
        try:
            for record in select():
                item, instruction_like = self._evidence(record, event_id)
                evidence.append(item)
                if instruction_like:
                    flagged.append(item.id)
        except (ValueError, KeyError):
            # BundleError is a ValueError; raw input and paths never reach here.
            status = "failure"
            error_code = "invalid_or_missing_source"
            evidence.clear()
            flagged.clear()
        event = ToolEvent(
            id=event_id,
            tool=tool,
            started_at=started,
            finished_at=self._clock(),
            status=status,
            evidence_ids=tuple(item.id for item in evidence),
            error_code=error_code,
        )
        return ToolOutcome(event, tuple(evidence), tuple(flagged))

    def _evidence(self, record: SourceRecord, event_id: UUID) -> tuple[Evidence, bool]:
        meta = record.metadata
        instruction_like = bool(_INSTRUCTION_LIKE.search(record.content))
        redacted = self._sanitize(record.content)
        if len(redacted) > MAX_EVIDENCE_CHARS:
            redacted = redacted[:MAX_EVIDENCE_CHARS] + _TRUNCATED_MARK
        if not redacted.strip():
            redacted = "[empty]"
        item = Evidence(
            id=meta.id,
            source=meta.source,
            component=self._sanitize(meta.component),
            locator=meta.locator,
            retrieved_at=self._clock(),
            observed_at=meta.observed_at,
            redacted_content=redacted,
            sha256=sha256(redacted.encode("utf-8")).hexdigest(),
            tool_event_id=event_id,
        )
        return item, instruction_like
