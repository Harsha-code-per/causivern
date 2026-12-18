# Incident bundles and read-only source adapters

`causivern_connectors.bundles.BundleAdapter` is the local source adapter. It parses UTF-8 JSON bytes without reading arbitrary filesystem paths or making network requests. The canonical v1 envelope is shown in [the synthetic fixture](../tests/fixtures/synthetic_bundle.json). Organizer-specific formats can be normalized to this envelope using a separate adapter; no organizer bundle structure has been assumed.

- `schema_version` is "1.0"; `bundle_id` is a stable source identifier and `created_at` is an explicit timezone-aware timestamp.
- `signals` contains at least one abnormal signal: source kind, source ID, component, observed time, and summary.
- `records` contains any of the shared SourceKind categories (alerts, logs, metrics, execution history, configuration, changes, code, source data, historical incidents, metadata). Each record has a source ID, component, optional source locator/time and content (string or JSON value).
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

`causivern_connectors.tools.ReadOnlyEvidenceTools` (#6) is the evidence tool layer. Its only public operations are `list_records`, `read_record` and `search`, all taking typed arguments and returning a `ToolOutcome` with a `ToolEvent` and redacted `Evidence`. Each evidence digest covers the exact stored text. Content is redacted with the caller's sanitizer before truncation to 4,000 characters, and instruction-like text is returned as data and flagged by record ID. Missing sources and invalid queries produce a failure event with no evidence. Search matches raw content in memory and returns only redacted results.
