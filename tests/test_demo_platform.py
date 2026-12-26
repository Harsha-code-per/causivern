"""Offline tests for the synthetic breakable parcel platform (#121)."""

from __future__ import annotations

import json
import re
import shutil
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from causivern_contracts.models import ApprovalPackage, RunTrace

from demo.platform import (
    FAULTS,
    PlatformError,
    break_platform,
    cli,
    export_dir,
    reset,
    run_pipeline,
)
from demo.platform.investigate import investigate

FIXED = datetime(2026, 12, 25, 6, 15, tzinfo=UTC)
FAILED_STAGES = {
    "renamed-field": "load_shipments",
    "wrong-join": None,
    "expired-credential": "publish_daily",
    "memory-limit": "load_shipments",
    "planned-maintenance": None,
}
INVESTIGATIONS = {
    "renamed-field": ("schema_contract", "shipments-loader"),
    "wrong-join": ("sql_transformation", "parcel-daily"),
    "expired-credential": ("identity_connectivity", "parcel-publish"),
    "memory-limit": ("pipeline", "shipments-loader"),
    "planned-maintenance": ("unknown", None),
}
requires_agent_cli = pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="causivern_agent CLI targets Linux (fcntl and selector event loop)",
)


def fixed_clock() -> datetime:
    return FIXED


@pytest.fixture
def offline_agent(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAUSIVERN_FREE_MODELS", "0")
    monkeypatch.delenv("CAUSIVERN_MODEL_POOL_FILE", raising=False)


def exported_files(root: Path) -> dict[str, bytes]:
    export = export_dir(root)
    return {
        path.relative_to(export).as_posix(): path.read_bytes()
        for path in sorted(export.rglob("*"))
        if path.is_file()
    }


def test_every_fault_fails_check_and_healthy_run_passes(tmp_path: Path) -> None:
    healthy = tmp_path / "healthy"
    reset(healthy, clock=fixed_clock)
    before = exported_files(healthy)
    assert not any(
        name.startswith(("alerts/", "logs/", "runs/", "metrics/")) for name in before
    )

    healthy_run = run_pipeline(healthy, clock=fixed_clock)
    assert healthy_run.status == "SUCCESS"
    assert healthy_run.check_passed is True
    assert healthy_run.alert_written is False
    assert healthy_run.failed_stage is None
    assert healthy_run.metrics["expected_shipments"] == 400
    assert healthy_run.metrics["published_rows"] == 400
    assert healthy_run.metrics["freshness_minutes"] <= 180
    assert healthy_run.metrics["freshness_passed"] is True
    assert healthy_run.metrics["completeness_passed"] is True
    assert not (export_dir(healthy) / "alerts" / "parcel-daily-alert.json").exists()
    healthy_files = exported_files(healthy)
    assert "runs/history.json" in healthy_files
    assert "metrics/parcel-daily.json" in healthy_files
    assert "logs/parcel-daily.log" in healthy_files

    for choice in FAULTS:
        root = tmp_path / choice
        break_platform(choice, root, clock=fixed_clock)
        prepared = exported_files(root)
        # A break only changes the platform and its settings. Logs, run history,
        # metrics and alerts appear afterwards because the pipeline really runs.
        assert not any(
            name.startswith(("alerts/", "logs/", "runs/", "metrics/"))
            for name in prepared
        )

        result = run_pipeline(root, clock=fixed_clock)
        assert result.status == "FAILED", choice
        assert result.check_passed is False, choice
        assert result.alert_written is True, choice
        assert result.failed_stage == FAILED_STAGES[choice], choice
        assert result.metrics["check_passed"] is False
        files = exported_files(root)
        alert = json.loads(files["alerts/parcel-daily-alert.json"])
        assert alert["component"] == "parcel-daily"
        assert "failed" in alert["title"]
        history = json.loads(files["runs/history.json"])["runs"]
        assert history[-1]["status"] == "FAILED"
        assert history[-1]["check_passed"] is False
        assert history[-1]["failed_stage"] == FAILED_STAGES[choice]
        assert json.loads(files["metrics/parcel-daily.json"]) == result.metrics
        logs = "\n".join(
            body.decode("utf-8")
            for name, body in files.items()
            if name.startswith("logs/")
        )
        assert "failed" in logs

        if choice == "renamed-field":
            assert "KeyError" in logs and "shipment_id" in logs
        elif choice == "wrong-join":
            assert result.metrics["expected_shipments"] == 400
            assert result.metrics["published_rows"] == 1200
            assert result.metrics["published_shipments"] == 400
            assert result.metrics["completeness_passed"] is False
            assert result.metrics["freshness_passed"] is True
        elif choice == "expired-credential":
            assert "401 Unauthorized" in logs
            assert "token expired" in logs
            assert (
                json.loads(files["config/config.json"])["credentials"]["key_expires"]
                < FIXED.date().isoformat()
            )
            assert "passed its expiry date" in files["changes/changes.json"].decode(
                "utf-8"
            )
        elif choice == "memory-limit":
            assert "exited 137" in logs
            assert "out of memory" in logs
            assert (
                json.loads(files["config/config.json"])["resources"]["memory_limit_mb"]
                < 1
            )
        else:
            assert "scheduled maintenance" in files["changes/changes.json"].decode(
                "utf-8"
            )


def test_maintenance_window_covers_the_alert(tmp_path: Path) -> None:
    break_platform("planned-maintenance", tmp_path, clock=fixed_clock)
    run_pipeline(tmp_path, clock=fixed_clock)
    files = exported_files(tmp_path)
    window = json.loads(files["changes/changes.json"])["changes"][-1]["summary"]
    start, end = re.findall(r"\d{4}-\d\d-\d\dT[\d:]+Z", window)
    fired = json.loads(files["alerts/parcel-daily-alert.json"])["fired_at"]
    assert start < fired < end


def test_export_never_names_the_injected_choice(tmp_path: Path) -> None:
    for choice in FAULTS:
        root = tmp_path / choice
        break_platform(choice, root, clock=fixed_clock)
        run_pipeline(root, clock=fixed_clock)
        assert json.loads((root / "control.json").read_text(encoding="utf-8")) == {
            "choice": choice
        }
        files = exported_files(root)
        assert "control.json" not in files
        assert set(files) >= {
            "alerts/parcel-daily-alert.json",
            "changes/changes.json",
            "code/parcel-daily.sql",
            "config/config.json",
            "logs/parcel-daily.log",
            "metrics/parcel-daily.json",
            "runs/history.json",
        }
        assert all(
            name.split("/", 1)[0]
            in {"alerts", "changes", "code", "config", "logs", "metrics", "runs"}
            for name in files
        )
        for name, body in files.items():
            text = (name + "\n" + body.decode("utf-8")).lower()
            for fault in FAULTS:
                assert fault not in text, f"{name} names {fault}"
            for label in ('"choice"', '"label"', '"fault"', "injected"):
                assert label not in text, f"{name} carries {label}"


@requires_agent_cli
@pytest.mark.usefixtures("offline_agent")
@pytest.mark.parametrize("choice", FAULTS)
def test_exported_incident_is_investigated_by_existing_cli(
    choice: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / choice
    break_platform(choice, root, clock=fixed_clock)
    run_pipeline(root, clock=fixed_clock)
    expected_files = exported_files(root)

    # The investigator only needs the packed export, never the live platform.
    (root / "control.json").unlink()
    shutil.rmtree(root / "inbox")
    (root / "platform.sqlite3").unlink()

    result = investigate(root)
    captured = capsys.readouterr()
    assert result.exit_code == 0, captured.err
    assert result.archive.is_file()
    assert (result.report_dir / "package.json").is_file()
    assert (result.report_dir / "trace.json").is_file()
    assert (result.report_dir / "package.md").is_file()
    with zipfile.ZipFile(result.archive) as archive:
        assert set(archive.namelist()) == set(expected_files)
        assert {
            name: archive.read(name) for name in archive.namelist()
        } == expected_files

    package = ApprovalPackage.model_validate_json(
        (result.report_dir / "package.json").read_text(encoding="utf-8")
    )
    trace = RunTrace.model_validate_json(
        (result.report_dir / "trace.json").read_text(encoding="utf-8")
    )
    assert trace.run.id == package.run.id
    assert package.classification is not None
    expected_class, expected_location = INVESTIGATIONS[choice]
    assert package.classification.failure_class.value == expected_class
    if choice == "planned-maintenance":
        assert package.completion == "false_alarm"
        assert package.classification.outcome == "false_alarm"
        assert package.classification.severity.value == "low"
        assert package.diagnosis is None
        assert package.recommendations == ()
    else:
        assert package.completion == "complete"
        assert package.classification.outcome == "incident"
        assert package.diagnosis is not None
        assert package.diagnosis.root_cause is not None
        assert package.diagnosis.root_cause_location == expected_location
        assert package.recommendations
    report_text = (result.report_dir / "package.md").read_text(encoding="utf-8")
    for fault in FAULTS:
        assert fault not in report_text.lower()


def test_cli_reset_run_and_break_are_one_command_each(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "platform"
    assert cli.main(["reset", "--root", str(root)]) == 0
    assert "Reset" in capsys.readouterr().out
    assert not (export_dir(root) / "runs" / "history.json").exists()

    assert cli.main(["run", "--root", str(root)]) == 0
    assert "Pipeline run SUCCESS; table check passed" in capsys.readouterr().out
    assert (export_dir(root) / "runs" / "history.json").is_file()

    assert cli.main(["break", "wrong-join", "--root", str(root)]) == 1
    output = capsys.readouterr().out
    assert "Pipeline run FAILED; table check failed" in output
    assert (export_dir(root) / "alerts" / "parcel-daily-alert.json").is_file()
    assert not (root / "report").exists()


@requires_agent_cli
@pytest.mark.usefixtures("offline_agent")
def test_cli_investigate_packs_export_and_writes_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "platform"
    assert cli.main(["break", "expired-credential", "--root", str(root)]) == 1
    capsys.readouterr()

    assert cli.main(["investigate", "--root", str(root)]) == 0
    output = capsys.readouterr().out
    assert "Packed exported evidence" in output
    archive = root / "incident.zip"
    assert archive.is_file()
    with zipfile.ZipFile(archive) as bundle:
        assert "control.json" not in bundle.namelist()
        assert "runs/history.json" in bundle.namelist()
    package: dict[str, Any] = json.loads(
        (root / "report" / "package.json").read_text(encoding="utf-8")
    )
    assert package["classification"]["failure_class"] == "identity_connectivity"


def test_missing_shipment_and_bad_weight_fail_and_write_evidence(
    tmp_path: Path,
) -> None:
    missing = tmp_path / "missing-shipment"
    reset(missing, clock=fixed_clock)
    inbox = missing / "inbox" / "shipment_events.jsonl"
    lines = [
        line
        for line in inbox.read_text(encoding="utf-8").splitlines()
        if '"shipment_id":"SHP-1000"' not in line
    ]
    inbox.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    result = run_pipeline(missing, clock=fixed_clock)
    assert result.status == "FAILED"
    assert result.check_passed is False
    assert result.alert_written is True
    assert result.metrics["expected_shipments"] == 400
    assert result.metrics["published_rows"] == 399
    assert result.metrics["completeness_passed"] is False

    bad_weight = tmp_path / "bad-weight"
    reset(bad_weight, clock=fixed_clock)
    bad_inbox = bad_weight / "inbox" / "shipment_events.jsonl"
    first = json.loads(bad_inbox.read_text(encoding="utf-8").splitlines()[0])
    first["weight_kg"] = "not-a-number"
    remaining = bad_inbox.read_text(encoding="utf-8").splitlines()[1:]
    bad_inbox.write_text(
        "\n".join([json.dumps(first, separators=(",", ":"))] + remaining) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    bad = run_pipeline(bad_weight, clock=fixed_clock)
    assert bad.status == "FAILED"
    assert bad.failed_stage == "load_shipments"
    assert bad.alert_written is True
    assert (export_dir(bad_weight) / "alerts" / "parcel-daily-alert.json").is_file()
    assert (
        json.loads((export_dir(bad_weight) / "runs" / "history.json").read_text())[
            "runs"
        ][-1]["status"]
        == "FAILED"
    )


def test_invalid_use_is_reported(tmp_path: Path) -> None:
    with pytest.raises(PlatformError, match="unknown change choice"):
        break_platform("not-a-choice", tmp_path / "bad", clock=fixed_clock)
    with pytest.raises(PlatformError, match="initialized"):
        run_pipeline(tmp_path / "missing", clock=fixed_clock)
    root = reset(tmp_path / "empty", clock=fixed_clock)
    with pytest.raises(PlatformError, match="nothing to investigate"):
        investigate(root)
    break_platform("wrong-join", root, clock=fixed_clock)
    run_pipeline(root, clock=fixed_clock)
    outside = tmp_path / "outside"
    outside.mkdir()
    with pytest.raises(PlatformError, match="inside the runtime"):
        investigate(root, archive_name="../outside/evil.zip")
    with pytest.raises(PlatformError, match="outside the export"):
        investigate(root, report_name="export")
    with pytest.raises(PlatformError, match="must differ"):
        investigate(root, archive_name="same", report_name="same")
    assert not (outside / "evil.zip").exists()


def _package_with(guard: dict[str, Any], folder: Path) -> Path:
    """An investigated package, with a guard added as the live model step would."""
    broken = folder / "source"
    break_platform("wrong-join", broken, clock=fixed_clock)
    run_pipeline(broken, clock=fixed_clock)
    report = investigate(broken).report_dir / "package.json"
    package = json.loads(report.read_text())
    package["guard"] = guard | {
        "status": "proven",
        "checks": [
            {"version": "before_change", "result": "passes"},
            {"version": "bad_version", "result": "blocked"},
            {"version": "proposed_fix", "result": "passes"},
        ],
        "evidence_ids": [package["evidence"][0]["id"]],
    }
    report.write_text(json.dumps(package))
    return report


@requires_agent_cli
def test_an_installed_guard_stops_the_second_break_before_anything_loads(
    tmp_path: Path, offline_agent: None, capsys: pytest.CaptureFixture[str]
) -> None:
    package = _package_with(
        {
            "title": "The join must use the event time",
            "rule": {
                "kind": "keep",
                "place": "code/parcel-daily.sql",
                "fragments": ["f.event_time = e.event_time"],
            },
        },
        tmp_path,
    )
    root = tmp_path / "platform"
    assert cli.main(["break", "wrong-join", "--root", str(root)]) == 1
    installed = ["install-guard", "--root", str(root), "--package", str(package)]
    assert cli.main(installed) == 0

    assert cli.main(["break", "wrong-join", "--root", str(root)]) == 3
    assert "Nothing was loaded or published" in capsys.readouterr().out
    assert not (root / "platform.sqlite3").exists()
    assert not (export_dir(root) / "runs" / "history.json").exists()

    # Another way to lose the same condition is stopped too, and a healthy run is not.
    sql = export_dir(root) / "code" / "parcel-daily.sql"
    sql.write_text(sql.read_text().replace("JOIN", "LEFT JOIN"))
    assert run_pipeline(root, clock=fixed_clock).status == "BLOCKED"
    assert cli.main(["break", "memory-limit", "--root", str(root)]) == 1
    reset(root, clock=fixed_clock, keep_guards=True)
    assert run_pipeline(root, clock=fixed_clock).status == "SUCCESS"

    reset(root, clock=fixed_clock)
    assert not (root / "guards").exists()


@requires_agent_cli
def test_a_report_without_a_guard_installs_nothing(
    tmp_path: Path, offline_agent: None, capsys: pytest.CaptureFixture[str]
) -> None:
    break_platform("wrong-join", tmp_path, clock=fixed_clock)
    run_pipeline(tmp_path, clock=fixed_clock)
    investigate(tmp_path)
    assert cli.main(["install-guard", "--root", str(tmp_path)]) == 2
    assert "no guard" in capsys.readouterr().err
