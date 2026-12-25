# Incident bundles and read-only source adapters

`causivern_connectors.bundles.BundleAdapter` is the local source adapter. It parses UTF-8 JSON bytes without reading arbitrary filesystem paths or making network requests. The canonical v1 envelope is shown in [the synthetic fixture](../tests/fixtures/synthetic_bundle.json). Other formats are converted to this envelope by `causivern_connectors.normalize`: folders, zips and JSON files on the command line, and any JSON document through `POST /incidents`. A document that declares `schema_version` is always checked as a v1 bundle and never converted. Normalization reads the tested exports in [`tests/fixtures/exports`](../tests/fixtures/exports), splits text longer than 12,000 characters into ordered records instead of cutting it, and reports an error when no readable records are found.

- `schema_version` is "1.0"; `bundle_id` is a stable source identifier and `created_at` is an explicit timezone-aware timestamp.
- `signals` contains at least one abnormal signal: source kind, source ID, component, observed time, and summary.
- `records` contains any of the shared SourceKind categories (alerts, logs, metrics, execution history, configuration, changes, code, source data, historical incidents, metadata). Each record has a source ID, component, optional source locator/time and content (string or JSON value).
- Optional typed declarations: `impact` (`level`: `low`, `medium`, `high` or `critical`; `summary`: non-blank text up to 1,000 characters) and `sla` (`name`: non-blank identifier; `target_minutes`: integer from 1 to 525,600; `elapsed_minutes`: integer of at least 0). Partial objects, unknown fields and invalid values are rejected. Each declaration becomes a read-only metadata record (source `metadata`, component `bundle`, no event time, canonical JSON content) exposed through the adapter's `impact` and `sla` properties and the normal record tools. These records count toward the 10,000-record cap, are redacted and hashed like other records, and reject collisions with the internal source IDs `causivern:business-impact` and `causivern:sla`.
- Source IDs must be unique within their kind and collection. Incident, signal and record UUIDs are deterministically derived from bundle/source identity rather than content or known incident answers. Original signal IDs are retrievable via signal_provenance; record IDs and source locators are retained internally; opaque generated locators resolve only inside the adapter. If the same bundle ID is reused with different contents, the future run API must detect the idempotency conflict.

The adapter accepts up to 10 MiB, 1,000 signals and 10,000 records. It rejects malformed UTF-8/JSON, duplicate keys, ambiguous versions, invalid timestamps, unknown fields and nonfinite values. Errors omit raw input. Clock offsets normalize to UTC. The original source IDs/locators and content stay in memory, including potentially sensitive information; never log or export raw records.

```python
from pathlib import Path
from causivern_connectors.bundles import BundleAdapter, RecordQuery
from causivern_contracts.models import SourceKind

# Only demonstration fixtures use an identity sanitizer.
adapter = BundleAdapter.from_json(
    Path("tests/fixtures/synthetic_bundle.json").read_bytes()
)
incident = adapter.project_incident(lambda text: text)
records = adapter.list_records(RecordQuery(source=SourceKind.LOG, limit=10))
record = adapter.read_record(records[0].id)
```

SourceAdapter implementations expose bounded metadata queries (source kind, exact component, inclusive UTC time range, offset and limit up to 500) and read-by-UUID. There are no mutation operations. Record content_kind distinguishes original text from canonical JSON, which preserves decimal numeric precision. Invalid Unicode surrogate strings are rejected. Records with unknown event times appear after timed records and are excluded from time-filtered queries.

Real incident projection requires an explicit trusted sanitizer for component names and summaries. Source tool implementation #6 must redact raw record content and metadata, validate source permissions, truncate evidence to the contract size, compute exact content hashes and attach actual tool event provenance before any model request, trace or export. Identity sanitization is reserved for synthetic fixtures. Incident routes and durable storage are tracked in #13.

`causivern_connectors.tools.ReadOnlyEvidenceTools` (#6) is the evidence tool layer. Its only public operations are `list_records`, `read_record` and `search`. Each takes typed arguments and returns a `ToolOutcome` with a `ToolEvent` and redacted `Evidence`.

- **Permissions.** The constructor requires `allowed_sources`, which is trusted configuration and never model output. Records outside it are never read. A forbidden source in a query returns `denied`. A forbidden record and a missing record return the same failure, so callers cannot probe for existence.
- **Redaction.** The caller's sanitizer runs on the full record before any truncation or matching. Sanitizer failures return `sanitizer_failed` and never echo source text. JSON credentials such as `{"password":"..."}` are masked, as are unterminated private-key blocks.
- **Search.** Matching runs on redacted text, so a hit cannot confirm a secret. A hit beyond the first 4,000 characters returns a bounded excerpt around the match. Needles are checked for length before normalization, and `limit` must be an integer from 1 to 50.
- **Caps and provenance.** Evidence never exceeds 4,000 characters, including the truncation marker. Each retrieval gets its own evidence and event IDs. IDs come from the call sequence, so identical call sequences replay identical provenance. Event timestamps are clamped so a finished event never precedes its start.
- **Injection.** Instruction-like text in content or component is flagged by record ID and returned as data. The detector is a heuristic for review, not a guarantee.
