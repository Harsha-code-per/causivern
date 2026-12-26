"""Guards (#134): the checks, the proof on an incident's own records, and the safety rules."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from causivern_agent.guard import main, run_rule, versions, with_patch
from causivern_agent.model_pool import PoolUnavailable
from causivern_agent.redaction import redact
from causivern_agent.render import render_markdown
from causivern_agent.review import ReviewError, ReviewStore, RunRecord
from causivern_contracts.models import ApprovalPackage, Guard, GuardRule, ReviewRequest
from pydantic import ValidationError
from reasoning_fakes import diagnosis, fix, guard, is_guard
from test_reasoner import CLOCK, ScriptedPool, _bundle, _rec, _run

SQL = "select o.id, SAFE_CAST(o.weight AS FLOAT64) as kg from orders o"
BOTH = "join clients c on c.id = o.client_id and c.is_current"


def rule(kind: str, **parts: Any) -> GuardRule:
    return GuardRule.model_validate(
        {"kind": kind, "place": "models/orders.sql"} | parts
    )


@pytest.mark.parametrize(
    "parts, text, expected",
    [
        # The code must read the value that broke it, and still read the old one.
        (
            {"kind": "value_fits", "field": "weight", "bad_values": ["12 kg"]},
            SQL,
            "blocked",
        ),
        (
            {"kind": "value_fits", "field": "weight", "good_values": ["12.5"]},
            SQL,
            "passes",
        ),
        (
            {"kind": "value_fits", "field": "weight", "bad_values": ["12 kg"]},
            "SAFE_CAST(REGEXP_REPLACE(weight, r'[^0-9.]', '') AS FLOAT64)",
            "passes",
        ),
        # A default hides the unreadable value, so it does not count as reading it.
        (
            {"kind": "value_fits", "field": "weight", "bad_values": ["12 kg"]},
            "COALESCE(SAFE_CAST(weight AS FLOAT64), 0)",
            "blocked",
        ),
        (
            {
                "kind": "value_fits",
                "field": "ts",
                "bad_values": ["2026-12-20T06:00:00Z"],
            },
            "datetime.strptime(ts, '%Y-%m-%d %H:%M:%S')",
            "blocked",
        ),
        (
            {
                "kind": "value_fits",
                "field": "ts",
                "bad_values": ["2026-12-20T06:00:00Z"],
            },
            "datetime.fromisoformat(ts)",
            "passes",
        ),
        # Code these checks do not understand is never called safe or broken.
        (
            {"kind": "value_fits", "field": "weight", "bad_values": ["12 kg"]},
            "CAST(my_udf(weight) AS FLOAT64)",
            "not_shown",
        ),
        (
            {"kind": "limit", "field": "memory", "minimum": "1Gi"},
            "memory: 512Mi",
            "blocked",
        ),
        (
            {"kind": "limit", "field": "memory", "minimum": "1Gi"},
            "memory: 2Gi",
            "passes",
        ),
        (
            {"kind": "limit", "field": "pool.max", "maximum": "50"},
            '{"pool": {"max": 80, "min": 1}}',
            "blocked",
        ),
        ({"kind": "limit", "field": "memory", "minimum": "1Gi"}, "cpu: 2", "not_shown"),
        (
            {"kind": "limit", "field": "memory", "minimum": "1Gi"},
            "memory: lots",
            "not_shown",
        ),
        (
            {"kind": "one_of", "field": "mode", "allowed": ["exactly_once"]},
            "mode: at_least_once  # exactly_once",
            "blocked",
        ),
        (
            {"kind": "one_of", "field": "mode", "allowed": ["exactly_once"]},
            '{"mode": "exactly_once", "retries": 3}',
            "passes",
        ),
        ({"kind": "keep", "fragments": ["c.is_current"]}, BOTH, "passes"),
        # Commented out is the same as removed.
        (
            {"kind": "keep", "fragments": ["c.is_current"]},
            "join clients c on c.id = o.client_id -- and c.is_current",
            "blocked",
        ),
        ({"kind": "forbid", "fragments": ["select *"]}, "SELECT  * from t", "blocked"),
        (
            {"kind": "access", "roles": ["roles/kms.user"], "accounts": ["loader"]},
            "roles/kms.user\nreporter@[REDACTED]",
            "blocked",
        ),
        (
            {
                "kind": "access",
                "roles": ["roles/kms.user", "roles/kms.admin"],
                "accounts": ["serviceAccount:loader"],
            },
            "roles/kms.admin\nloader@[REDACTED]",
            "passes",
        ),
    ],
)
def test_each_kind_stops_the_failure_and_lets_working_versions_through(
    parts: dict[str, Any], text: str, expected: str
) -> None:
    assert run_rule(rule(**parts), text) == expected


def test_an_expiry_date_is_checked_against_the_day_it_runs() -> None:
    check = rule("not_expired", field="key_expires")
    text = '{"key_expires": "2026-12-20"}'
    assert run_rule(check, text, today=date(2026, 12, 20)) == "passes"
    assert run_rule(check, text, today=date(2026, 12, 21)) == "blocked"


def test_hostile_code_is_refused_quickly() -> None:
    check = rule("value_fits", field="w", bad_values=["a" * 400 + "!"])
    text = "CAST(REGEXP_REPLACE(w, r'(a+)+$', '') AS INT64)"
    started = datetime.now(UTC)
    assert run_rule(check, text) == "not_shown"
    assert run_rule(check, "int(" * 50_000) == "not_shown"
    assert datetime.now(UTC) - started < timedelta(seconds=2)


@pytest.mark.parametrize(
    "record, before, after",
    [
        ("@@ -1 +1 @@\n-memory: 2Gi\n+memory: 1Gi\n cpu: 1", "2Gi", "1Gi"),
        ('{"diff": "--- a/x\\n+++ b/x\\n@@ -1 +1 @@\\n-n: 5\\n+n: 9"}', "n: 5", "n: 9"),
        ('{"field": "replicas", "old": 6, "new": 1}', "replicas: 6", "replicas: 1"),
        ('{"before": {"mode": "a"}, "after": {"mode": "b"}}', '"a"', '"b"'),
        (
            '{"policy_delta": {"bindings_removed": [{"role": "roles/x"}]}, "m": "s@[REDACTED]"}',
            "roles/x",
            "(no role left)",
        ),
    ],
)
def test_the_versions_before_and_after_a_change_are_read_from_its_record(
    record: str, before: str, after: str
) -> None:
    old, new = versions(record)
    assert before in old and after not in old
    assert after in new and before not in new


@pytest.mark.parametrize(
    "record",
    [
        "steps:\n  - name: build\n  - name: test",
        "@@ -1,2 +1,3 @@\n steps:\n   - name: build\n+  # note",
    ],
)
def test_a_yaml_list_is_never_mistaken_for_removed_lines(record: str) -> None:
    old, new = versions(record)
    assert "- name: build" in old and "- name: build" in new


def test_a_member_list_that_names_no_role_is_judged_by_its_accounts() -> None:
    check = rule("access", roles=["roles/x"], accounts=["serviceAccount:loader"])
    old, new = versions(
        'Diff:\n~ binding.editor\n  ~ members: [\n   - "loader@[REDACTED]",\n  ]'
    )
    assert run_rule(check, old) == "passes"
    assert run_rule(check, new) == "blocked"


def test_the_fix_is_judged_in_the_whole_file_not_only_its_changed_lines() -> None:
    current = "select a\nfrom t\nwhere paid\njoin c on c.id = t.id"
    patched = with_patch(
        current, "@@ -4 +4 @@\n-join c on c.id = t.id\n+join c on c.id = t.id and c.now"
    )
    assert "where paid" in patched and "c.now" in patched


def test_machine_accounts_keep_a_name_and_people_do_not() -> None:
    text = redact("loader@acme-prod.iam.gserviceaccount.com and jo@acme.example")
    assert text == "loader@[REDACTED] and [REDACTED]"
    assert redact(text) == text


# ------------------------------------------------------------- the step in a whole run

DIFF = (
    "--- a/deploy/extract.yaml\n+++ b/deploy/extract.yaml\n@@ -8,3 +8,3 @@\n"
    " resources:\n-  memory: 4Gi\n+  memory: 1Gi\n   cpu: 2"
)
FIX = (
    "--- a/deploy/extract.yaml\n+++ b/deploy/extract.yaml\n@@ -9 +9 @@\n"
    "-  memory: 1Gi\n+  memory: 4Gi"
)
BUNDLE = _bundle(
    [
        _rec("c1", "change", "orders-extract", DIFF),
        _rec("l1", "log", "orders-extract", "task killed: OOMKilled, exit code 137"),
    ]
)


def _limit(prompt: str, **parts: Any) -> dict[str, Any]:
    ref = next(
        line.split()[2]
        for line in prompt.splitlines()
        if line.startswith("--- record") and "change" in line
    )
    return (
        guard(
            prompt,
            change_ref=ref,
            place="deploy/extract.yaml",
            field="memory",
            minimum="2Gi",
        )
        | parts
    )


def _with(*guards: Any) -> tuple[ApprovalPackage, Any, ScriptedPool]:
    pool = ScriptedPool(
        diagnosis,
        fixes=[lambda prompt: fix(prompt, proposed_patch=FIX)],
        guards=guards,
    )
    package, trace = _run(BUNDLE, pool)
    return package, trace, pool


def test_a_guard_is_proven_on_the_incidents_own_records() -> None:
    package, trace, _ = _with(_limit)
    assert package.guard is not None
    assert package.guard.status == "proven"
    assert [(c.version, c.result) for c in package.guard.checks] == [
        ("before_change", "passes"),
        ("bad_version", "blocked"),
        ("proposed_fix", "passes"),
    ]
    assert set(package.guard.evidence_ids) <= {e.id for e in package.evidence}
    assert any("Nothing was installed" in e.summary for e in trace.events)


def test_a_guard_that_blocks_the_fix_is_sent_back_and_never_shown() -> None:
    strict = lambda prompt: _limit(prompt, minimum="8Gi")
    package, _, pool = _with(strict, strict, strict)
    prompts = [p for p in pool.prompts if is_guard(p)]
    assert len(prompts) == 3
    assert "it blocks the proposed fix" in prompts[1]
    assert package.guard is None
    assert any("No guard could be proven" in n for n in package.missing_evidence)
    assert package.recommendations[0].proposed_patch == FIX


def test_a_guard_that_lets_the_failure_through_can_be_corrected() -> None:
    package, _, pool = _with(lambda p: _limit(p, minimum="512Mi"), _limit)
    assert "must block the bad version" in [p for p in pool.prompts if is_guard(p)][1]
    assert package.guard is not None and package.guard.rule.minimum == "2Gi"


def test_a_value_that_is_in_no_record_is_refused() -> None:
    invented = lambda p: _limit(p, kind="one_of", minimum=None, allowed=["6Gi"])
    package, _, pool = _with(invented, invented, invented)
    assert "in no record" in [p for p in pool.prompts if is_guard(p)][1]
    assert package.guard is None


def test_a_failed_guard_step_keeps_the_diagnosis_and_the_fix() -> None:
    def fail(prompt: str) -> dict[str, Any]:
        raise PoolUnavailable("every free model is busy")

    package, _, _ = _with(fail)
    assert any("models stopped before a guard" in n for n in package.missing_evidence)
    assert not any("could be proven" in n for n in package.missing_evidence)
    assert package.guard is None
    assert package.completion == "complete"
    assert package.recommendations[0].proposed_patch == FIX


def test_no_guard_is_asked_for_when_no_change_is_proposed() -> None:
    pool = ScriptedPool(
        diagnosis, fixes=[lambda p: fix(p, action="escalate", proposed_patch=None)]
    )
    package, _ = _run(BUNDLE, pool)
    assert package.guard is None
    assert not any(is_guard(p) for p in pool.prompts)


def test_a_version_no_record_shows_makes_a_guard_only_partly_proven() -> None:
    snapshot = _bundle(
        [
            _rec("c1", "change", "orders-extract", "resources:\n  memory: 1Gi"),
            _rec(
                "l1", "log", "orders-extract", "task killed: OOMKilled, exit code 137"
            ),
        ]
    )
    pool = ScriptedPool(
        diagnosis, fixes=[lambda p: fix(p, proposed_patch=FIX)], guards=[_limit]
    )
    package, _ = _run(snapshot, pool)
    assert package.guard is not None and package.guard.status == "partly_proven"
    assert package.guard.missing == (
        "No record shows the watched place in a version that worked",
    )


# ------------------------------------------------------------- contract, review, command


def test_the_contract_refuses_a_guard_that_blocks_a_working_version() -> None:
    package, _, _ = _with(_limit)
    assert package.guard is not None
    data = package.guard.model_dump()
    data["checks"][2]["result"] = "blocked"
    with pytest.raises(ValidationError, match="must not block a working version"):
        Guard.model_validate(data)
    data["checks"][2]["result"] = "not_shown"
    with pytest.raises(ValidationError, match="only a guard shown on every version"):
        Guard.model_validate(data)


def test_a_package_written_before_guards_still_loads() -> None:
    package, _, _ = _with(_limit)
    old = json.loads(package.model_dump_json())
    del old["guard"]
    assert ApprovalPackage.model_validate(old).guard is None


def _request(package: ApprovalPackage, **parts: Any) -> ReviewRequest:
    return ReviewRequest.model_validate(
        {
            "revision": package.run.revision,
            "idempotency_key": uuid4(),
            "decision": "approve",
        }
        | parts
    )


def test_a_person_decides_on_the_guard_apart_from_the_fix() -> None:
    package, trace, _ = _with(_limit)
    store = ReviewStore()
    record = RunRecord(result=type("R", (), {"package": package, "trace": trace})())
    store.add(record)

    def rerun(*_: Any) -> Any:
        raise AssertionError("a decision never runs the investigation")

    review = store.decide(
        package.run.id, _request(package, guard_accepted=False), "owner", CLOCK, rerun
    )
    assert review.request.decision == "approve"
    assert review.request.guard_accepted is False


def test_a_guard_decision_without_a_guard_is_refused() -> None:
    package, trace, _ = _with()
    assert package.guard is None
    store = ReviewStore()
    store.add(RunRecord(result=type("R", (), {"package": package, "trace": trace})()))
    with pytest.raises(ReviewError, match="no guard"):
        store.decide(
            package.run.id,
            _request(package, guard_accepted=True),
            "owner",
            CLOCK,
            lambda *_: None,  # type: ignore[arg-type, return-value]
        )


def test_the_command_stops_the_bad_version_and_passes_the_fix(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    package, _, _ = _with(_limit)
    saved = tmp_path / "package.json"
    saved.write_text(package.model_dump_json())
    target = tmp_path / "extract.yaml"
    target.write_text("resources:\n  memory: 1Gi\n")
    assert main([str(saved), str(target)]) == 1
    assert "BLOCKED" in capsys.readouterr().out
    target.write_text("resources:\n  memory: 4Gi\n")
    assert main([str(saved), str(target)]) == 0
    target.write_text("cpu: 2\n")
    assert main([str(saved), str(target)]) == 2


def test_a_good_value_no_record_holds_is_dropped_not_relied_on() -> None:
    bundle = _bundle(
        [
            _rec("c1", "code", "orders-extract", "select CAST(weight AS FLOAT64) kg"),
            _rec("l1", "log", "orders-extract", "could not cast '12 kg' in weight"),
        ]
    )
    code = "select CAST(REGEXP_REPLACE(weight, r'[^0-9.]', '') AS FLOAT64) kg"
    patch = f"@@ -1 +1 @@\n-select CAST(weight AS FLOAT64) kg\n+{code}"

    def reads(prompt: str) -> dict[str, Any]:
        ref = next(x.split()[2] for x in prompt.splitlines() if " code " in x[:40])
        return guard(
            prompt,
            kind="value_fits",
            change_ref=ref,
            field="weight",
            good_values=["99.5", "12"],
            bad_values=["12 kg"],
        )

    pool = ScriptedPool(
        diagnosis, fixes=[lambda p: fix(p, proposed_patch=patch)], guards=[reads]
    )
    package, _ = _run(bundle, pool)
    assert package.guard is not None
    assert package.guard.rule.good_values == ()
    assert package.guard.status == "partly_proven", "no value is known to have worked"


def test_the_markdown_package_shows_the_guard_and_the_decision_on_it() -> None:
    package, _, _ = _with(_limit)
    text = render_markdown(package)
    assert "## Guard against a repeat" in text
    assert "Must be at least: 2Gi" in text
    assert "Version that failed: stops it" in text
    assert "210 minutes before the first alert" in text


def test_the_working_version_is_found_in_another_record_of_the_same_change() -> None:
    bundle = _bundle(
        [
            _rec("c1", "configuration", "orders-extract", "resources:\n  memory: 1Gi"),
            _rec("c2", "change", "orders-extract", DIFF),
        ]
    )

    def snapshot(prompt: str) -> dict[str, Any]:
        lines = prompt.splitlines()
        ref = next(
            x.split()[2] for x in lines if x.startswith("--- record") and "config" in x
        )
        return _limit(prompt, change_ref=ref)

    pool = ScriptedPool(
        diagnosis, fixes=[lambda p: fix(p, proposed_patch=FIX)], guards=[snapshot]
    )
    package, _ = _run(bundle, pool)
    assert package.guard is not None and package.guard.status == "proven"
    assert len(package.guard.evidence_ids) == 2, "both records are cited"


def test_a_fragment_that_a_working_version_also_has_is_left_out() -> None:
    both = lambda p: _limit(
        p, kind="forbid", minimum=None, field=None, fragments=["memory: 1Gi", "cpu: 2"]
    )
    package, _, _ = _with(both)
    assert package.guard is not None and package.guard.status == "proven"
    assert package.guard.rule.fragments == ("memory: 1Gi",)


def test_a_guard_on_the_value_replaces_one_on_the_text_of_the_fix() -> None:
    old = "select CAST(weight AS FLOAT64) kg"
    new = "select CAST(REGEXP_REPLACE(weight, r'[^0-9.]', '') AS FLOAT64) kg"
    bundle = _bundle(
        [
            _rec("c1", "code", "orders-extract", old),
            _rec("l1", "log", "orders-extract", "could not cast '12 kg' in weight"),
        ]
    )

    def on(kind: str, **parts: Any) -> Any:
        return lambda p: guard(
            p,
            kind=kind,
            change_ref=next(x.split()[2] for x in p.splitlines() if " code " in x[:40]),
            **parts,
        )

    pool = ScriptedPool(
        diagnosis,
        fixes=[lambda p: fix(p, proposed_patch=f"@@ -1 +1 @@\n-{old}\n+{new}")],
        guards=[
            on("keep", fragments=["REGEXP_REPLACE(weight"]),
            on("value_fits", field="weight", bad_values=["12 kg"]),
        ],
    )
    package, _ = _run(bundle, pool)
    assert "so use value_fits" in [p for p in pool.prompts if is_guard(p)][1]
    assert package.guard is not None and package.guard.rule.kind == "value_fits"


def test_a_record_named_by_its_own_id_is_found() -> None:
    """A model may name a change by the id inside it. The proof decides, not the label."""
    bundle = _bundle(
        [
            _rec("c1", "change", "orders-extract", f"change chg-002\n{DIFF}"),
            _rec(
                "l1", "log", "orders-extract", "task killed: OOMKilled, exit code 137"
            ),
        ]
    )
    pool = ScriptedPool(
        diagnosis,
        fixes=[lambda prompt: fix(prompt, proposed_patch=FIX)],
        guards=[lambda prompt: _limit(prompt, change_ref="chg-002")],
    )
    package, _ = _run(bundle, pool)
    assert package.guard is not None and package.guard.status == "proven"


def test_an_unknown_record_name_is_answered_with_the_valid_ones() -> None:
    _, _, pool = _with(lambda prompt: _limit(prompt, change_ref="nowhere"), _limit)
    first, second = [prompt for prompt in pool.prompts if is_guard(prompt)][:2]
    assert "change_ref must be one of E" in second
    assert "r1, r2" not in first
