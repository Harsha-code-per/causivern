"""Unfamiliar incident exports become valid bundles without trusting their content."""

import json
import tracemalloc
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from causivern_agent.redaction import redact
from causivern_connectors.bundles import BundleAdapter, BundleError, RecordQuery
from causivern_connectors.normalize import (
    MAX_CONTENT,
    MAX_FILES,
    load_incident,
    normalize_upload,
)
from causivern_connectors.tools import ReadOnlyEvidenceTools
from causivern_contracts.models import SourceKind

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


def _records(payload: bytes) -> list[dict[str, Any]]:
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


def test_zip_that_lies_about_its_size_is_not_inflated_into_memory() -> None:
    import struct
    import zlib

    packer = zlib.compressobj(9, zlib.DEFLATED, -15)
    data = b"".join(packer.compress(bytes(1 << 20)) for _ in range(200))
    data += packer.flush()
    name = b"app.log"
    # Headers claim 10 bytes; the entry really inflates to 200 MiB.
    local = struct.pack(
        "<4s5H3I2H", b"PK\x03\x04", 20, 0, 8, 0, 0, 0, len(data), 10, len(name), 0
    )
    central = struct.pack(
        "<4s6H3I5H2I",
        *(b"PK\x01\x02", 20, 20, 0, 8, 0, 0, 0, len(data), 10, len(name)),
        *(0, 0, 0, 0, 0, 0),
    )
    end = struct.pack(
        "<4s4H2IH",
        *(b"PK\x05\x06", 0, 0, 1, 1, len(central) + len(name)),
        *(len(local) + len(name) + len(data), 0),
    )
    bomb = local + name + data + central + name + end

    tracemalloc.start()
    try:
        with pytest.raises(BundleError):
            normalize_upload(bomb)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 32 * 1024 * 1024


@pytest.mark.parametrize("method", [zipfile.ZIP_BZIP2, zipfile.ZIP_LZMA])
def test_zip_methods_that_inflate_without_a_bound_are_refused(method: int) -> None:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w", method) as archive:
        archive.writestr("app.log", bytes(64 << 20))

    tracemalloc.start()
    try:
        with pytest.raises(BundleError, match="compression"):
            normalize_upload(buffer.getvalue())
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 32 * 1024 * 1024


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


EXPORTS = Path(__file__).parent / "fixtures" / "exports"


def _export(name: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    payload = load_incident(EXPORTS / name)
    return json.loads(payload), _records(payload)


def _joined(records: list[dict]) -> str:
    return "\n".join(
        item["content"]
        if isinstance(item["content"], str)
        else json.dumps(item["content"])
        for item in records
    )


def test_airflow_task_log_and_task_instance_exports() -> None:
    _, log = _export("airflow/extract_orders.log")
    assert {item["source"] for item in log} == {"log"}
    assert {item["component"] for item in log} == {"extract_orders"}
    by_time = {item.get("observed_at"): item for item in log}
    assert "2026-12-01T05:00:09+00:00" in by_time
    assert (
        "Task failed with exception" in by_time["2026-12-01T05:00:09+00:00"]["content"]
    )
    text = _joined(log)
    assert "RuntimeError: warehouse connection refused" in text
    assert "Marking task as FAILED" in text
    assert "[cut]" not in text

    _, instance = _export("airflow/task_instance.json")
    assert len(instance) == 1
    task = instance[0]
    assert task["source"] == "execution"
    assert task["component"] == "extract_orders"
    assert task["observed_at"] == "2026-12-01T05:00:00+00:00"
    assert task["content"]["dag_id"] == "orders_daily"
    assert task["content"]["state"] == "failed"


def test_dbt_run_results_and_manifest_exports() -> None:
    _, run_results = _export("dbt/run_results.json")
    execution = [item for item in run_results if item["source"] == "execution"]
    assert len(execution) == 1
    model = execution[0]
    assert model["component"] == "orders_daily"
    assert model["observed_at"] == "2026-12-01T05:00:09+00:00"
    assert (
        model["content"]["message"]
        == "Database Error: division by zero in orders_daily"
    )
    assert model["content"]["compiled_code"].startswith("select order_id")
    assert any(item["source"] == "metadata" for item in run_results)
    assert "[cut]" not in _joined(run_results)

    _, manifest = _export("dbt/manifest.json")
    assert {item["source"] for item in manifest} == {"metadata"}
    nodes = [item for item in manifest if item["component"] == "orders_daily"]
    assert len(nodes) == 1
    assert nodes[0]["observed_at"] == "2026-12-01T04:59:00+00:00"
    assert nodes[0]["content"]["depends_on"]["nodes"] == [
        "model.jaffle_shop.orders_raw"
    ]
    assert "total / discount" in nodes[0]["content"]["raw_code"]


def test_gcp_cloud_logging_nested_payloads() -> None:
    payload, records = _export("gcp/cloud-logging.json")
    assert [item["source"] for item in records] == ["log", "log"]
    assert {item["component"] for item in records} == {"orders-api"}
    assert records[0]["observed_at"] == "2026-12-01T05:00:07.123456+00:00"
    assert records[1]["observed_at"] == "2026-12-01T05:00:09.500000+00:00"
    assert records[0]["content"]["protoPayload"]["status"]["code"] == 7
    assert (
        "quota exceeded" in records[0]["content"]["protoPayload"]["status"]["message"]
    )
    assert records[1]["content"]["jsonPayload"]["nested"] == {
        "retry": 0,
        "status_code": 504,
    }
    assert payload["created_at"] == "2026-12-01T05:00:09.500000+00:00"


def test_kubernetes_events_and_deployment_yaml() -> None:
    _, events = _export("k8s/events.json")
    logs = [item for item in events if item["source"] == "log"]
    assert {item["component"] for item in logs} == {
        "orders-worker-0",
        "orders-db-0",
    }
    worker = next(item for item in logs if item["component"] == "orders-worker-0")
    database = next(item for item in logs if item["component"] == "orders-db-0")
    assert worker["observed_at"] == "2026-12-01T05:00:08+00:00"
    assert worker["content"]["reason"] == "BackOff"
    assert "failed container" in worker["content"]["message"]
    assert database["observed_at"] == "2026-12-01T05:00:06+00:00"
    assert database["content"]["reason"] == "OOMKilling"

    _, deployment = _export("k8s/deployment.yaml")
    assert len(deployment) == 1
    config = deployment[0]
    assert config["source"] == "configuration"
    assert config["component"] == "orders-worker"
    assert config["observed_at"] == "2026-12-01T04:00:00+00:00"
    assert "image: ghcr.io/example/orders-worker:1.4.2" in config["content"]
    assert "memory: 256Mi" in config["content"]


def test_git_log_patch_and_github_commit_exports() -> None:
    _, patch = _export("git/orders-api.patch")
    assert len(patch) == 1
    change = patch[0]
    assert change["source"] == "change"
    assert change["component"] == "orders-api"
    assert change["observed_at"] == "2026-12-01T05:00:05+00:00"
    assert "TIMEOUT_SECONDS = 1" in change["content"]
    assert "Cap API retries to zero" in change["content"]

    _, commit = _export("github/commit.json")
    assert len(commit) == 1
    record = commit[0]
    assert record["source"] == "change"
    assert record["component"] == "octo-org/orders"
    assert record["observed_at"] == "2026-12-01T05:00:05+00:00"
    assert record["content"]["commit"]["message"].startswith("Cap API retries")
    assert "TIMEOUT_SECONDS = 1" in record["content"]["files"][0]["patch"]


def test_terraform_plan_output() -> None:
    _, records = _export("terraform/terraform-plan.txt")
    assert len(records) == 1
    record = records[0]
    assert record["source"] == "configuration"
    assert record["component"] == "orders"
    assert record["observed_at"] == "2026-12-01T05:00:00+00:00"
    assert "google_sql_database_instance.orders" in record["content"]
    assert "max_connections = 100" in record["content"]
    assert "Plan: 0 to add, 1 to change, 0 to destroy." in record["content"]


def test_prometheus_and_alertmanager_alert_json() -> None:
    prometheus, records = _export("alerts/prometheus.json")
    alerts = [item for item in records if item["source"] == "alert"]
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["component"] == "orders-worker"
    assert alert["observed_at"] == "2026-12-01T06:00:02+00:00"
    assert alert["content"]["labels"]["alertname"] == "OrdersWorkerCrashLoop"
    assert prometheus["signals"][0]["component"] == "orders-worker"
    assert "restarting repeatedly" in prometheus["signals"][0]["summary"]

    alertmanager, records = _export("alerts/alertmanager.json")
    alerts = [item for item in records if item["source"] == "alert"]
    assert {(item["component"], item["observed_at"]) for item in alerts} == {
        ("orders-daily", "2026-12-01T06:00:00+00:00"),
        ("orders-api", "2026-12-01T06:00:01+00:00"),
    }
    assert [signal["summary"] for signal in alertmanager["signals"]] == [
        "orders_daily is stale",
        "orders-api p99 latency is high",
    ]
    assert [item["content"]["annotations"]["summary"] for item in alerts] == [
        "orders_daily is stale",
        "orders-api p99 latency is high",
    ]


def test_mixed_export_zip_matches_folder_and_upload(tmp_path: Path) -> None:
    archive = tmp_path / "mixed-exports.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
        for path in sorted(EXPORTS.rglob("*")):
            if path.is_file():
                out.write(path, path.relative_to(EXPORTS).as_posix())

    from_folder = _records(load_incident(EXPORTS))
    from_zip = _records(load_incident(archive))
    from_upload = _records(normalize_upload(archive.read_bytes()))
    assert from_zip == from_folder
    assert from_upload == from_folder

    assert {item["source"] for item in from_zip} >= {
        "alert",
        "change",
        "configuration",
        "execution",
        "log",
        "metadata",
    }
    assert {
        "extract_orders",
        "orders_daily",
        "orders-api",
        "orders-worker",
        "orders-worker-0",
        "octo-org/orders",
        "jaffle_shop",
    } <= {item["component"] for item in from_zip}


def test_exports_over_content_limit_are_chunked_without_loss(
    tmp_path: Path,
) -> None:
    # Long log lines exercise grouped records that must split instead of cut.
    lines = [
        f"2026-12-01T05:00:{index % 60:02d}Z INFO marker-{index:03d} " + "x" * 300
        for index in range(450)
    ]
    log_path = tmp_path / "long-worker.log"
    log_path.write_text("\n".join(lines) + "\n")
    log_records = _records(load_incident(log_path))
    log_text = _joined(log_records)
    assert "[cut]" not in log_text
    assert all(len(item["content"]) <= MAX_CONTENT for item in log_records)
    assert log_text.splitlines() == lines

    # One very long line stays whole, so a secret in it is never cut in half.
    huge_line = (
        "2026-12-01T05:00:00Z ERROR "
        + "y" * (MAX_CONTENT + 2_000)
        + " LAST-LINE-MARKER"
    )
    huge_path = tmp_path / "huge-line.log"
    huge_path.write_text(huge_line + "\n")
    huge_records = _records(load_incident(huge_path))
    assert [item["content"] for item in huge_records] == [huge_line]

    # Configuration and change text keep their final lines instead of a cut.
    plan = "\n".join(
        [
            "2026-12-01T05:00:00Z Terraform plan",
            "  # google_sql_database_instance.orders will be updated in-place",
            *[f"      setting_{index:03d} = {'z' * 60}" for index in range(300)],
            "      max_connections = 100",
            "Plan: 0 to add, 1 to change, 0 to destroy.",
            "FINAL-PLAN-MARKER",
        ]
    )
    plan_path = tmp_path / "terraform-plan.txt"
    plan_path.write_bytes(plan.encode())
    plan_records = _records(load_incident(plan_path))
    assert len(plan_records) > 1
    assert all(len(item["content"]) <= MAX_CONTENT for item in plan_records)
    assert "".join(item["content"] for item in plan_records) == plan
    assert "FINAL-PLAN-MARKER" in plan_records[-1]["content"]
    assert "[cut]" not in _joined(plan_records)

    # The rest of a change export is still split around an overlong line.
    patch = (
        "2026-12-01T05:00:00Z\n--- a/config\n+++ b/config\n"
        + "w" * (MAX_CONTENT + 2_000)
        + "\nTAIL-PATCH-MARKER\n"
    )
    patch_path = tmp_path / "huge.patch"
    patch_path.write_bytes(patch.encode())
    patch_records = _records(load_incident(patch_path))
    assert [len(item["content"]) > MAX_CONTENT for item in patch_records] == [
        False,
        True,
        False,
    ]
    assert "".join(item["content"] for item in patch_records) == patch.strip()
    assert len({item["source_locator"] for item in patch_records}) == len(patch_records)
    assert "TAIL-PATCH-MARKER" in patch_records[-1]["content"]


def test_unreadable_formats_report_clear_errors(tmp_path: Path) -> None:
    for body in (b"", b"not JSON or a zip", b"\xff\xfe\x00\x81"):
        with pytest.raises(BundleError, match="no readable incident records"):
            normalize_upload(body)
    with pytest.raises(BundleError, match="zip file could not be read"):
        normalize_upload(b"PK\x03\x04broken zip")

    binary_folder = tmp_path / "binary-only"
    binary_folder.mkdir()
    (binary_folder / "dump.bin").write_bytes(b"\xff\xfe\x00\x81")
    with pytest.raises(BundleError, match="no readable incident records"):
        load_incident(binary_folder)


def test_archive_file_count_limit_is_still_refused(tmp_path: Path) -> None:
    archive = tmp_path / "many.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as out:
        for index in range(MAX_FILES + 1):
            out.writestr(f"part-{index}.log", "2026-12-01 05:00:09 ERROR x\n")
    with pytest.raises(BundleError, match="size limit"):
        load_incident(archive)
    with pytest.raises(BundleError, match="size limit"):
        normalize_upload(archive.read_bytes())


def test_split_text_is_fully_visible_to_the_evidence_tools(tmp_path: Path) -> None:
    config = "\n".join(f"setting_{index:04d}: {'v' * 40}" for index in range(400))
    path = tmp_path / "service.yaml"
    path.write_text(config)
    tools = ReadOnlyEvidenceTools(
        BundleAdapter.from_json(load_incident(path)),
        lambda text: text,
        allowed_sources=tuple(SourceKind),
    )
    found = tools.list_records(RecordQuery(limit=100)).evidence
    seen = "".join(item.redacted_content for item in found)
    assert "[truncated]" not in seen
    assert all(f"setting_{index:04d}" in seen for index in range(400))


def test_split_records_cite_their_real_line(tmp_path: Path) -> None:
    lines = ["", "", *[f"key_{index:04d}: {'v' * 60}" for index in range(200)]]
    config = tmp_path / "service.yaml"
    config.write_text("\n".join(lines))
    log = tmp_path / "worker.log"
    log.write_text("\n".join(["", *["2026-12-01 05:00 " + "x" * 300] * 450]))
    for path, source in ((config, lines), (log, log.read_text().split("\n"))):
        records = _records(load_incident(path))
        assert len(records) > 1
        for record in records:
            line = int(record["source_locator"].rsplit("#L", 1)[1])
            assert record["content"].split("\n")[0] == source[line - 1]


@pytest.mark.parametrize("name", ["service.yaml", "worker.log"])
def test_a_private_key_is_never_split_between_records(
    tmp_path: Path, name: str
) -> None:
    body = "\n".join("QUJD" * 16 for _ in range(40))
    key = f"-----BEGIN PRIVATE KEY-----\n{body}\n-----END PRIVATE KEY-----"
    path = tmp_path / name
    path.write_text("\n".join([*["padding: " + "p" * 60] * 40, key, "after: 1"]))
    records = _records(load_incident(path))
    assert sum("QUJDQUJD" in item["content"] for item in records) == 1
    assert not any("QUJDQUJD" in redact(item["content"]) for item in records)


@pytest.mark.parametrize(
    ("name", "body", "kind"),
    [
        ("alert.yaml", "summary: orders table is stale\n", "alert"),
        (
            "alerts.yaml",
            "groups:\n- rules:\n  - alert: X\n    expr: up == 0\n",
            "configuration",
        ),
        ("alertmanager.yaml", "route:\n  receiver: oncall\n", "configuration"),
        ("events.yaml", "apiVersion: v1\nkind: Event\nreason: BackOff\n", "log"),
        (
            "deployment.yaml",
            "kind: Deployment\nmetadata:\n  name: api\n",
            "configuration",
        ),
        ("runbook.yaml", "title: restart the loader\n", "past_incident"),
        ("history.log", "commit 1a2b3c4d5e\nAuthor: a\n\n    Fix\n", "change"),
        (
            "output.txt",
            "Terraform will perform the following actions:\n  # a.b will be created\nPlan: 1 to add, 0 to change, 0 to destroy.\n",
            "configuration",
        ),
        (
            "apply.log",
            "Plan: 1 to add, 0 to change, 0 to destroy.\nError: denied\n",
            "log",
        ),
    ],
)
def test_misleading_file_names_do_not_decide_the_kind(
    tmp_path: Path, name: str, body: str, kind: str
) -> None:
    path = tmp_path / name
    path.write_text(body)
    assert {item["source"] for item in _records(load_incident(path))} == {kind}
