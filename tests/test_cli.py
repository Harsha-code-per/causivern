"""The command line answers for any incident shape and writes only where asked."""

import json
from pathlib import Path

import pytest
from causivern_agent.__main__ import main
from causivern_contracts.models import ApprovalPackage, RunTrace

SCENARIO = (
    Path(__file__).parents[1]
    / "evaluations"
    / "dataset"
    / "scenarios"
    / "pipeline-oom.json"
)


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CAUSIVERN_FREE_MODELS", raising=False)


def test_cli_prints_a_cited_summary_and_writes_valid_exports(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    assert main([str(SCENARIO), "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "Root cause" in printed and "Evidence" in printed
    assert "Nothing was changed" in printed
    package = ApprovalPackage.model_validate_json((out / "package.json").read_text())
    trace = RunTrace.model_validate_json((out / "trace.json").read_text())
    assert package.run.id == trace.run.id
    assert (out / "package.md").read_text().startswith("# Approval package")


def test_cli_masks_secrets_from_unfamiliar_exports(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    incident = tmp_path / "incident"
    incident.mkdir()
    (incident / "loader.log").write_text(
        "2026-12-01 05:00:09 ERROR OOMKilled password=hunter2-secret\n"
    )
    (incident / "alerts.json").write_text(
        json.dumps([{"title": "late", "service": "loader"}])
    )
    out = tmp_path / "out"
    assert main([str(incident), "--out", str(out)]) == 0
    text = capsys.readouterr()
    written = "".join(path.read_text() for path in out.iterdir())
    assert "hunter2-secret" not in text.out + text.err + written


def test_cli_reports_unreadable_input_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path / "absent")]) == 2
    assert "Cannot read the incident" in capsys.readouterr().err
