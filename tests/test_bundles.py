"""Credential-free normalization and read-only source adapter checks."""

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from causivern_connectors.bundles import (
    MAX_BUNDLE_BYTES,
    BundleAdapter,
    BundleError,
    RecordQuery,
)
from causivern_contracts.models import SourceKind
from pydantic import ValidationError

FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_bundle.json"


@pytest.fixture
def bundle_data():
    return json.loads(FIXTURE.read_bytes())


@pytest.fixture
def adapter():
    return BundleAdapter.from_json(FIXTURE.read_bytes())


def test_stable_identifiers_and_utc(adapter, bundle_data):
    duplicate = BundleAdapter.from_json(json.dumps(bundle_data).encode())
    # Only synthetic fixture data uses an identity sanitizer.
    incident = adapter.project_incident(lambda value: value)
    assert incident == duplicate.project_incident(lambda value: value)
    assert incident.created_at == datetime(2026, 12, 18, 6, 30, tzinfo=UTC)
    assert incident.signals[0].observed_at == datetime(2026, 12, 18, 6, 29, tzinfo=UTC)
    assert adapter.list_records(RecordQuery()) == duplicate.list_records(RecordQuery())


def test_all_source_kinds_and_exact_provenance(adapter):
    records = adapter.list_records(RecordQuery())
    assert {record.source for record in records} == set(SourceKind)
    selected = adapter.list_records(RecordQuery(source=SourceKind.CODE))[0]
    assert selected.source_locator == "repo:synthetic/scheduler.py#L1"
    assert selected.locator == f"bundle:{adapter.incident_id}/{selected.id}"
    assert adapter.read_record(selected.id).content == "# synthetic code"
    metric = adapter.list_records(RecordQuery(source=SourceKind.METRIC))[0]
    assert json.loads(adapter.read_record(metric.id).content)["value"] == 20


def test_query_pagination_and_utc_filter(adapter):
    records = adapter.list_records(RecordQuery(component="nightly-job"))
    assert (
        adapter.list_records(RecordQuery(component="nightly-job", offset=1, limit=2))
        == records[1:3]
    )
    selected = adapter.list_records(
        RecordQuery(since="2026-12-18T06:21:00Z", until="2026-12-18T06:22:00Z")
    )
    assert [record.source for record in selected] == [
        SourceKind.METRIC,
        SourceKind.EXECUTION,
    ]
    with pytest.raises(ValidationError, match="invalid record time range"):
        RecordQuery(since="2026-12-19T00:00:00Z", until="2026-12-18T00:00:00Z")


def test_missing_record_and_raw_data_boundary(adapter, bundle_data):
    with pytest.raises(BundleError, match="not found"):
        adapter.read_record(uuid4())
    bundle_data["signals"][0]["summary"] = "fake secret=example"
    bundle_data["records"][0]["content"] = "fake secret=example"
    snapshot = BundleAdapter.from_json(json.dumps(bundle_data).encode())
    incident = snapshot.project_incident(
        lambda value: value.replace("secret=example", "[REDACTED]")
    )
    assert "secret=example" not in incident.model_dump_json()
    record = snapshot.read_record(
        snapshot.list_records(RecordQuery(source=SourceKind.LOG))[0].id
    )
    assert record.content == "fake secret=example"
    assert "secret=example" not in repr(record)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda data: data.update(schema_version="2.0"),
        lambda data: data.update(signals=[]),
        lambda data: data["signals"][0].update(observed_at="2026-12-18T11:59:00"),
        lambda data: data["records"].append(data["records"][0]),
        lambda data: data["records"][0].update(source="unexpected"),
        lambda data: data["records"][0].update(content=1e400),
        lambda data: data["records"][0].update(source_id=""),
    ],
)
def test_invalid_bundle_is_safe(bundle_data, mutate):
    mutate(bundle_data)
    with pytest.raises(BundleError):
        BundleAdapter.from_json(json.dumps(bundle_data).encode())


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"\xff",
        b'{"bundle_id":"one","bundle_id":"two"}',
        b'{"example":NaN}',
        b"[" * 2000,
    ],
)
def test_malformed_json(payload):
    with pytest.raises(BundleError):
        BundleAdapter.from_json(payload)


def test_size_cap():
    with pytest.raises(BundleError, match="size"):
        BundleAdapter.from_json(b" " * (MAX_BUNDLE_BYTES + 1))


def test_error_does_not_include_raw_payload(bundle_data):
    bundle_data["signals"][0]["observed_at"] = "fake-private-key-value"
    with pytest.raises(BundleError) as error:
        BundleAdapter.from_json(json.dumps(bundle_data).encode())
    assert "fake-private-key-value" not in str(error.value)


def test_sanitizer_error_cannot_expose_raw_content(adapter):
    def failing_sanitizer(value):
        raise RuntimeError("private-synthetic-value")

    with pytest.raises(BundleError, match="projection failed") as error:
        adapter.project_incident(failing_sanitizer)
    assert "private-synthetic-value" not in str(error.value)


def test_precise_decimal_and_content_kind(bundle_data):
    bundle_data["records"][0]["content"] = "0.12345678901234567890123456789"
    bundle_data["records"][1]["content"] = {"value": "DECIMAL_PLACEHOLDER"}
    payload = (
        json.dumps(bundle_data)
        .replace('"DECIMAL_PLACEHOLDER"', "0.12345678901234567890123456789")
        .encode()
    )
    snapshot = BundleAdapter.from_json(payload)
    metric = snapshot.read_record(
        snapshot.list_records(RecordQuery(source=SourceKind.METRIC))[0].id
    )
    log = snapshot.read_record(
        snapshot.list_records(RecordQuery(source=SourceKind.LOG))[0].id
    )
    assert metric.content == '{"value":0.12345678901234567890123456789}'
    assert metric.content_kind == "json"
    assert log.content == "0.12345678901234567890123456789"
    assert log.content_kind == "text"


def test_unicode_surrogate_rejected(bundle_data):
    bundle_data["records"][0]["content"] = "\ud800"
    with pytest.raises(BundleError, match="invalid incident bundle"):
        BundleAdapter.from_json(json.dumps(bundle_data).encode())


def test_signal_source_provenance(adapter):
    signal = adapter.project_incident(lambda text: text).signals[0]
    provenance = adapter.signal_provenance(signal.id)
    assert provenance.source_id == "alert-1"
    assert provenance.source == SourceKind.ALERT
    with pytest.raises(BundleError, match="not found"):
        adapter.signal_provenance(uuid4())


def test_impact_and_sla_inputs_become_metadata_evidence(bundle_data):
    bundle_data["impact"] = {"level": "high", "summary": "Checkout is degraded"}
    bundle_data["sla"] = {
        "name": "checkout-sla",
        "target_minutes": 30,
        "elapsed_minutes": 45,
    }
    adapter = BundleAdapter.from_json(json.dumps(bundle_data).encode())
    assert adapter.impact is not None
    assert adapter.impact.level == "high"
    assert adapter.sla is not None
    assert (adapter.sla.target_minutes, adapter.sla.elapsed_minutes) == (30, 45)
    assert "Checkout is degraded" not in repr(adapter.impact)
    metadata = adapter.list_records(RecordQuery(source=SourceKind.METADATA))
    assert len(metadata) == 3
    contents = {
        json.loads(adapter.read_record(record.id).content).get("kind")
        for record in metadata
        if record.source_locator is None
    }
    assert {"business_impact", "sla"} <= contents


@pytest.mark.parametrize(
    "field,value",
    [
        ("impact", {"level": "catastrophic", "summary": "x"}),
        ("impact", {"level": "high", "summary": "   "}),
        ("impact", {"level": "high"}),
        ("impact", {"level": "high", "summary": "x" * 1001}),
        ("impact", {"level": "high", "summary": "x", "extra": True}),
        ("sla", {"name": "sla", "target_minutes": 0, "elapsed_minutes": 1}),
        ("sla", {"name": "sla", "target_minutes": 30, "elapsed_minutes": -1}),
        ("sla", {"name": "sla", "elapsed_minutes": 1}),
        ("sla", {"name": "", "target_minutes": 30, "elapsed_minutes": 1}),
    ],
)
def test_invalid_impact_or_sla_inputs_are_safe(bundle_data, field, value):
    bundle_data[field] = value
    with pytest.raises(BundleError):
        BundleAdapter.from_json(json.dumps(bundle_data).encode())


def test_context_source_id_collision_is_rejected(bundle_data):
    bundle_data["impact"] = {"level": "low", "summary": "minor"}
    bundle_data["records"].append(
        {
            "source_id": "causivern:business-impact",
            "source": "metadata",
            "component": "nightly-job",
            "content": "synthetic",
        }
    )
    with pytest.raises(BundleError, match="duplicate source record identifier"):
        BundleAdapter.from_json(json.dumps(bundle_data).encode())
