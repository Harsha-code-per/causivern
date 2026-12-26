"""Tests for deterministic patch-to-evidence verification (#115)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from causivern_agent.patch_check import check_patch
from causivern_contracts.models import ApprovalPackage, Evidence

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
EVIDENCE_DIR = Path(__file__).resolve().parents[1] / "docs" / "evidence"


def _ev(locator: str, content: str) -> Evidence:
    import hashlib

    return Evidence(
        id=uuid4(),
        source="code",
        component="svc",
        locator=locator,
        retrieved_at=NOW,
        observed_at=NOW,
        redacted_content=content,
        sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
        tool_event_id=uuid4(),
    )


def _assert_no_forbidden_claims(notes: tuple[str, ...]) -> None:
    joined = " ".join(notes).lower()
    assert "correct" not in joined
    assert "safe" not in joined


def test_matching_unified_diff_is_supported() -> None:
    ev = _ev(
        "repo:config/app.yaml",
        'TIMEOUT_SECONDS: "5"\nRETRY_COUNT: "2"\n',
    )
    patch = (
        "--- a/config/app.yaml\n"
        "+++ b/config/app.yaml\n"
        "@@ -1,2 +1,2 @@\n"
        '- TIMEOUT_SECONDS: "5"\n'
        '+ TIMEOUT_SECONDS: "30"\n'
        '  RETRY_COUNT: "2"\n'
    )
    result = check_patch(patch, "config/app.yaml", [ev])
    assert result.status == "supported"
    assert any("matched retrieved records" in note for note in result.notes)
    _assert_no_forbidden_claims(result.notes)


def test_invented_context_line_is_unsupported() -> None:
    ev = _ev("repo:config/app.yaml", 'TIMEOUT_SECONDS: "5"\n')
    patch = (
        "--- a/config/app.yaml\n"
        "+++ b/config/app.yaml\n"
        "@@ -1,2 +1,2 @@\n"
        '- TIMEOUT_SECONDS: "5"\n'
        '+ TIMEOUT_SECONDS: "30"\n'
        '  INVENTED_KEY: "999"\n'
    )
    result = check_patch(patch, "config/app.yaml", [ev])
    assert result.status == "unsupported"
    assert any("INVENTED_KEY" in note for note in result.notes)
    _assert_no_forbidden_claims(result.notes)


def test_removed_sql_comment_is_compared_like_any_other_line() -> None:
    ev = _ev("repo:models/daily.sql", "-- one row per order\nJOIN orders USING (id)\n")
    header = "--- a/models/daily.sql\n+++ b/models/daily.sql\n@@ -1,2 +1 @@\n"
    known = check_patch(
        header + "--- one row per order\n JOIN orders USING (id)\n",
        "models/daily.sql",
        [ev],
    )
    assert known.status == "supported"
    invented = check_patch(
        header + "--- never in the file\n JOIN orders USING (id)\n",
        "models/daily.sql",
        [ev],
    )
    assert invented.status == "unsupported"
    assert any("never in the file" in note for note in invented.notes)


def test_wrong_target_location_adds_note() -> None:
    ev = _ev("repo:config/real.yaml", 'TIMEOUT_SECONDS: "5"\n')
    patch = '- TIMEOUT_SECONDS: "5"\n+ TIMEOUT_SECONDS: "30"\n'
    result = check_patch(patch, "config/other.yaml", [ev])
    assert result.status == "supported"
    assert any("not named in the retrieved records" in note for note in result.notes)
    _assert_no_forbidden_claims(result.notes)


def test_new_setting_name_in_added_line_is_noted_not_rejected() -> None:
    ev = _ev("repo:config/app.yaml", 'TIMEOUT_SECONDS: "5"\n')
    patch = (
        '- TIMEOUT_SECONDS: "5"\n+ TIMEOUT_SECONDS: "30"\n+ BACKOFF_MAX_MS: "2000"\n'
    )
    result = check_patch(patch, "config/app.yaml", [ev])
    assert result.status == "supported"
    assert any("BACKOFF_MAX_MS" in note for note in result.notes)
    assert any("please confirm" in note for note in result.notes)
    _assert_no_forbidden_claims(result.notes)


def test_masked_value_adds_human_fill_note() -> None:
    ev = _ev("repo:infra/iam.tf", 'members = ["serviceAccount:[REDACTED]"]\n')
    patch = (
        'resource "example_binding" "b" {\n'
        '  members = ["serviceAccount:[REDACTED]"]\n'
        "}\n"
    )
    result = check_patch(patch, "infra/iam.tf", [ev])
    assert result.status == "not_checked"
    assert any("[REDACTED]" in note for note in result.notes)
    _assert_no_forbidden_claims(result.notes)


def test_snippet_and_empty_patch_are_not_checked() -> None:
    ev = _ev("repo:config/app.yaml", "retries: 2\n")
    snippet = check_patch("retries: 5\nnew_flag: true\n", "config/app.yaml", [ev])
    assert snippet.status == "not_checked"
    assert any("snippet" in note.lower() for note in snippet.notes)
    assert any("new_flag" in note for note in snippet.notes)
    _assert_no_forbidden_claims(snippet.notes)

    empty = check_patch("   ", "config/app.yaml", [ev])
    assert empty.status == "not_checked"
    assert any("No patch text" in note for note in empty.notes)
    _assert_no_forbidden_claims(empty.notes)


def test_recorded_evidence_patches_produce_expected_statuses() -> None:
    results: dict[str, str] = {}
    for pkg_path in sorted(EVIDENCE_DIR.glob("*/package.json")):
        pkg = ApprovalPackage.model_validate(json.loads(pkg_path.read_text()))
        if not pkg.recommendations:
            continue
        rec = pkg.recommendations[0]
        res = check_patch(rec.proposed_patch, rec.location, pkg.evidence)
        results[pkg_path.parent.name] = res.status
        _assert_no_forbidden_claims(res.notes)

    # Real unified diffs must not be marked unsupported due to formatting.
    for diff_case in (
        "api-rate-limit",
        "app-timestamp-parser",
        "kms-permission",
        "schema-nested-weight",
        "several-alerts",
        "sql-join-fanout",
    ):
        assert results[diff_case] == "supported", f"{diff_case}: {results[diff_case]}"
    # Nothing to compare: no fix, and a fix that needs no patch.
    for case in ("injection-in-log", "secret-in-log"):
        assert results[case] == "not_checked"


def test_bare_hunk_marker_is_not_a_line_of_the_file() -> None:
    """Models often write `@@` without line numbers. It must not fail a good patch."""
    evidence = _ev("repo:carrier", "RATE_LIMIT: 60\nTIER: standard")
    patch = "--- a/carrier\n+++ b/carrier\n@@\n TIER: standard\n-RATE_LIMIT: 60\n+RATE_LIMIT: 5000"
    result = check_patch(patch, "carrier", [evidence])
    assert result.status == "supported", result.notes

    # A real line that starts with the same signs is still compared.
    unseen = "--- a/q.sql\n+++ b/q.sql\n@@\n-@@ROWCOUNT = 1\n+@@ROWCOUNT = 2"
    assert check_patch(unseen, None, [evidence]).status == "unsupported"
