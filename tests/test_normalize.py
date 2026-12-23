"""Unfamiliar incident exports become valid bundles without trusting their content."""

import json
import zipfile
from pathlib import Path

import pytest
from causivern_connectors.bundles import BundleAdapter, BundleError
from causivern_connectors.normalize import load_incident, normalize_upload

SCENARIO = (
    Path(__file__).parents[1]
    / "evaluations"
    / "dataset"
    / "scenarios"
    / "pipeline-oom.json"
)


def _folder(root: Path) -> Path:
    folder = root / "incident-7"
    (folder / "logs").mkdir(parents=True)
    (folder / "alerts.json").write_text(
        json.dumps(
            [
                {
                    "title": "orders_daily is late",
                    "service": "orders_daily",
                    "fired_at": "2026-12-01T06:00:00Z",
                }
            ]
        )
    )
    (folder / "logs" / "orders_loader.log").write_text(
        "2026-12-01 05:00:01 INFO start\n2026-12-01 05:00:09 ERROR disk quota exceeded\n"
    )
    (folder / "commits.json").write_text(
        json.dumps({"commits": [{"repo": "orders", "message": "raise batch size"}]})
    )
    (folder / "values.yaml").write_text("disk: 5Gi\n")
    (folder / "metrics.csv").write_text("ts,used\n2026-12-01T05:00:00Z,99\n")
    (folder / "core.bin").write_bytes(b"\xff\xfe\x00\x81")
    return folder


def _records(payload: bytes) -> list[dict[str, object]]:
    BundleAdapter.from_json(payload)
    return json.loads(payload)["records"]


def test_v1_bundle_passes_through_unchanged() -> None:
    assert load_incident(SCENARIO) == SCENARIO.read_bytes()


def test_folder_becomes_typed_records_with_locators(tmp_path: Path) -> None:
    payload = load_incident(_folder(tmp_path))
    records = _records(payload)
    kinds = {(item["source"], item["component"]) for item in records}
    assert {
        ("alert", "orders_daily"),
        ("log", "orders_loader"),
        ("change", "orders"),
        ("configuration", "values"),
        ("metric", "metrics"),
    } <= kinds
    failure = next(item for item in records if "disk quota" in str(item["content"]))
    assert failure["source_locator"] == "logs/orders_loader.log#L2"
    assert str(failure["observed_at"]).startswith("2026-12-01T05:00:09")
    assert json.loads(payload)["signals"][0]["summary"] == "orders_daily is late"


def test_zip_and_folder_agree_and_are_reproducible(tmp_path: Path) -> None:
    folder = _folder(tmp_path)
    archive = tmp_path / "incident-7.zip"
    with zipfile.ZipFile(archive, "w") as out:
        for item in sorted(folder.rglob("*")):
            if item.is_file():
                out.write(item, item.relative_to(folder))
    assert load_incident(folder) == load_incident(folder)
    assert _records(load_incident(archive)) == _records(load_incident(folder))


def test_single_json_document_is_split_by_section(tmp_path: Path) -> None:
    path = tmp_path / "export.json"
    path.write_text(
        json.dumps(
            {
                "incident_id": "INC-9",
                "alerts": [{"message": "API is slow", "service": "quotes-api"}],
                "logs": [{"service": "pricing", "message": "429 from vendor"}],
                "configs": {"pricing": {"max_retries": 0}},
            }
        )
    )
    kinds = {(r["source"], r["component"]) for r in _records(load_incident(path))}
    assert {
        ("alert", "quotes-api"),
        ("log", "pricing"),
        ("configuration", "pricing"),
    } <= kinds


def test_missing_alert_is_stated_not_invented(tmp_path: Path) -> None:
    path = tmp_path / "app.log"
    path.write_text("ERROR boom\n")
    signal = json.loads(load_incident(path))["signals"][0]
    assert signal["summary"].startswith("No alert was supplied")


def test_links_hidden_files_and_empty_input_are_refused(tmp_path: Path) -> None:
    outside = tmp_path / "secret.log"
    outside.write_text("outside secret\n")
    folder = tmp_path / "incident"
    folder.mkdir()
    (folder / "link.log").symlink_to(outside)
    (folder / ".env").write_text("TOKEN=abc\n")
    with pytest.raises(BundleError, match="no readable"):
        load_incident(folder)
    (folder / "app.log").write_text("ERROR boom\n")
    assert b"outside secret" not in load_incident(folder)
    assert b"TOKEN" not in load_incident(folder)
    with pytest.raises(BundleError):
        load_incident(tmp_path / "absent")


def test_oversized_archive_is_refused_before_reading(tmp_path: Path) -> None:
    archive = tmp_path / "bomb.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
        out.writestr("app.log", b"0" * (11 * 1024 * 1024))
    with pytest.raises(BundleError, match="size limit"):
        load_incident(archive)


def _upload(document: object) -> dict:
    raw = document if isinstance(document, bytes) else json.dumps(document).encode()
    return json.loads(normalize_upload(raw))


def test_records_say_what_they_are_when_names_do_not() -> None:
    alert = {
        "alertname": "orders late",
        "service": "orders",
        "fired_at": "2026-12-01T06:00:00Z",
    }
    alone = _upload(alert)
    assert alone["signals"][0]["summary"] == "orders late"
    assert [r["source"] for r in alone["records"]] == ["alert"]

    mixed = _upload(
        {
            "id": 7,
            "records": [
                alert,
                {"type": "deployment", "service": "loader", "message": "v2"},
                {"source": "metrics", "service": "loader", "value": 0},
                {"service": "loader", "message": "started"},
            ],
        }
    )
    assert [r["source"] for r in mixed["records"]][:4] == [
        "alert",
        "change",
        "metric",
        "log",
    ]

    # A text alert next to a list of logs is still the symptom.
    beside = _upload({"alert": "orders late", "logs": [{"message": "x"}]})
    assert beside["signals"][0]["summary"] == "orders late"


def test_upload_keeps_digits_and_refuses_what_it_would_lose() -> None:
    raw = b'{"logs":[{"message":"m","amount":0.12345678901234567890123}]}'
    assert b"0.12345678901234567890123" in normalize_upload(raw)
    with pytest.raises(BundleError, match="repeats a key"):
        normalize_upload(b'{"logs":[{"message":"a","message":"b"}]}')
    with pytest.raises(BundleError):
        normalize_upload(b"[" * 200_000 + b"]" * 200_000)
        BundleAdapter.from_json(normalize_upload(b"[" * 200_000 + b"]" * 200_000))


def test_reformatted_upload_is_the_same_incident() -> None:
    one = _upload(b'{"logs":[{"message":"m","service":"a"}]}')
    two = _upload(b'{ "logs": [ {"service": "a", "message": "m"} ] }')
    assert one == two


def test_broken_v1_file_is_reported_not_reinterpreted(tmp_path: Path) -> None:
    broken = json.loads(SCENARIO.read_bytes())
    del broken["records"][0]["source"]
    path = tmp_path / "incident.json"
    path.write_text(json.dumps(broken))
    with pytest.raises(BundleError):
        load_incident(path)
