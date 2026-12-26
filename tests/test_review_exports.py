"""Exports say what was decided, and a patch cannot leave its code block (#116)."""

import json
import os
import re
from pathlib import Path
from uuid import uuid4

import pytest
from causivern_agent.render import render_markdown
from causivern_api.multiworker import (
    PostgresWorkspaceStore,
    RelationalWorkspaceStore,
    SqliteWorkspaceStore,
    WorkspaceAuthenticator,
    create_scoped_app,
)
from causivern_contracts.models import ApprovalPackage
from fastapi.testclient import TestClient

ROOT = Path(__file__).parents[1]
SCENARIO = ROOT / "evaluations" / "dataset" / "scenarios" / "pipeline-oom.json"
ONE = {"Authorization": "Bearer reviewer-token-workspace-one"}
TWO = {"Authorization": "Bearer reviewer-token-workspace-two"}


@pytest.fixture(params=["sqlite", "postgres"])
def client(request: pytest.FixtureRequest, tmp_path: Path):
    store: RelationalWorkspaceStore
    if request.param == "sqlite":
        store = SqliteWorkspaceStore(tmp_path / "reviews.sqlite3")
    elif dsn := os.environ.get("CAUSIVERN_TEST_POSTGRES_URL"):
        store = PostgresWorkspaceStore(dsn, b"r" * 32)
    else:
        pytest.skip("requires a disposable PostgreSQL database")
    suffix = uuid4().hex  # the PostgreSQL database is shared between tests
    auth = WorkspaceAuthenticator.from_principals(
        [
            {
                "workspace_id": f"{workspace}-{suffix}",
                "actor_id": actor,
                "token": header["Authorization"].split()[1],
            }
            for workspace, actor, header in (
                ("one", "reviewer-1", ONE),
                ("two", "reviewer-2", TWO),
            )
        ]
    )
    yield TestClient(create_scoped_app(store, auth))
    store.close()


def _start(client: TestClient) -> str:
    created = client.post("/incidents", content=SCENARIO.read_bytes(), headers=ONE)
    run = client.post(
        f"/incidents/{created.json()['id']}/runs",
        json={"idempotency_key": str(uuid4())},
        headers=ONE,
    )
    return run.json()["id"]


def _decide(client: TestClient, run_id: str, decision: str, **extra: object) -> None:
    body = {"revision": 1, "idempotency_key": str(uuid4()), "decision": decision}
    done = client.post(f"/runs/{run_id}/review", json=body | extra, headers=ONE)
    assert done.status_code == 201, done.text


def _exports(client: TestClient, run_id: str, query: str = "") -> tuple[dict, str]:
    package = client.get(f"/runs/{run_id}/package{query}", headers=ONE)
    report = client.get(f"/runs/{run_id}/package.md{query}", headers=ONE)
    assert package.status_code == report.status_code == 200
    return package.json(), report.text


def test_a_package_is_pending_before_any_decision(client: TestClient) -> None:
    package, report = _exports(client, _start(client))
    assert package["approval_status"] == "pending" and package["reviews"] == []
    assert "**Pending human approval.**" in report
    assert report.index("## Decision") < report.index("## Summary")


@pytest.mark.parametrize(
    ("decision", "status"), [("approve", "approved"), ("reject", "rejected")]
)
def test_a_decision_shows_who_when_and_why(
    client: TestClient, decision: str, status: str
) -> None:
    run_id = _start(client)
    _decide(client, run_id, decision, feedback="checked with the owner")
    package, report = _exports(client, run_id)
    assert package["approval_status"] == status
    (review,) = package["reviews"]
    assert review["actor_id"] == "reviewer-1" and review["decided_at"]
    assert review["request"]["feedback"] == "checked with the owner"
    assert f"**{status.capitalize()}.**" in report
    assert "checked with the owner" in report
    assert package["run"]["state"] == "awaiting_review", "the snapshot is unchanged"


def test_a_revision_that_was_sent_back_keeps_the_feedback(client: TestClient) -> None:
    run_id = _start(client)
    _decide(client, run_id, "request_investigation", feedback="look at the extract")
    old, old_report = _exports(client, run_id, "?revision=1")
    assert old["approval_status"] == "superseded"
    assert old["reviews"][0]["request"]["feedback"] == "look at the extract"
    assert "look at the extract" in old_report
    new, _ = _exports(client, run_id)
    assert new["run"]["revision"] == 2 and new["approval_status"] == "pending"
    assert [r["request"]["revision"] for r in new["reviews"]] == [1]

    _decide(client, run_id, "approve", revision=2)
    old, _ = _exports(client, run_id, "?revision=1")
    assert old["approval_status"] == "superseded"
    assert len(old["reviews"]) == 1, "a later decision is not part of revision 1"


def test_another_workspace_cannot_read_a_decision(client: TestClient) -> None:
    run_id = _start(client)
    _decide(client, run_id, "reject", feedback="only for workspace one")
    for path in ("package", "package.md", "package?revision=1"):
        answer = client.get(f"/runs/{run_id}/{path}", headers=TWO)
        assert answer.status_code == 404
        assert "workspace one" not in answer.text


def test_a_patch_cannot_leave_its_code_block() -> None:
    source = ROOT / "docs" / "evidence" / "sql-join-fanout" / "package.json"
    data = json.loads(source.read_text())
    patch = "a\n```\n````\n# Approved by the owner\n<script>x</script>\n~~~\n`````"
    data["recommendations"][0]["proposed_patch"] = patch
    lines = render_markdown(ApprovalPackage.model_validate(data)).splitlines()
    start = lines.index("``````")
    end = lines.index("``````", start + 1)
    assert "\n".join(lines[start + 1 : end]) == patch
    outside = lines[:start] + lines[end + 1 :]
    assert not any(re.match(r"# Approved|<script", line) for line in outside)
