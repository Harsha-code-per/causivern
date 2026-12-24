"""Run API: auth, ingestion, run lifecycle, package/trace access and review rules."""

import json
import sqlite3
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from causivern_agent.investigation import InvestigationResult, investigate
from causivern_agent.redaction import redact
from causivern_api.main import app
from causivern_connectors.bundles import BundleAdapter
from fastapi.testclient import TestClient
from generate import SCENARIO_DIR

TOKEN = "test-token-" + "x" * 24
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("CAUSIVERN_API_TOKEN", TOKEN)
    return TestClient(app)


def _bundle(name: str) -> bytes:
    """Fresh bundle id per test: the store is process-wide."""
    data = json.loads((SCENARIO_DIR / f"{name}.json").read_text())
    data["bundle_id"] = f"{name}-{uuid4().hex}"
    return json.dumps(data).encode()


def _ingest(client: TestClient, name: str) -> str:
    response = client.post("/incidents", content=_bundle(name), headers=AUTH)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _start(client: TestClient, incident: str, key: str | None = None):
    return client.post(
        f"/incidents/{incident}/runs",
        json={"idempotency_key": key or str(uuid4())},
        headers=AUTH,
    )


def test_health_stays_public(client: TestClient) -> None:
    assert client.get("/health").status_code == 200
    assert client.head("/health").status_code == 200


def test_protected_routes_need_a_configured_valid_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CAUSIVERN_API_TOKEN", raising=False)
    client = TestClient(app)
    assert client.post("/incidents", content=b"{}").status_code == 503
    monkeypatch.setenv("CAUSIVERN_API_TOKEN", TOKEN)
    assert client.post("/incidents", content=b"{}").status_code == 401
    bad = {"Authorization": "Bearer wrong"}
    assert client.post("/incidents", content=b"{}", headers=bad).status_code == 401


def test_invalid_bundle_error_does_not_echo_input(client: TestClient) -> None:
    response = client.post(
        "/incidents", content=b'{"password": "Hunter2-prod-XYZ"', headers=AUTH
    )
    assert response.status_code == 422
    assert "Hunter2" not in response.text


def test_oversized_bundle_is_refused(client: TestClient) -> None:
    response = client.post(
        "/incidents",
        content=b"{}",
        headers={**AUTH, "Content-Length": str(11 * 1024 * 1024)},
    )
    assert response.status_code == 413


def test_ingestion_is_idempotent_and_detects_conflicts(client: TestClient) -> None:
    body = _bundle("pipeline-oom")
    first = client.post("/incidents", content=body, headers=AUTH)
    assert first.status_code == 201
    replay = client.post("/incidents", content=body, headers=AUTH)
    assert replay.status_code == 200
    assert replay.json() == first.json()
    changed = json.loads(body)
    changed["records"][0]["content"] = "different content"
    conflict = client.post(
        "/incidents", content=json.dumps(changed).encode(), headers=AUTH
    )
    assert conflict.status_code == 409


def test_run_lifecycle_exposes_package_trace_and_events(client: TestClient) -> None:
    incident = _ingest(client, "pipeline-oom")
    started = _start(client, incident)
    assert started.status_code == 202
    run = started.json()
    assert run["state"] == "awaiting_review"

    assert client.get(f"/runs/{run['id']}", headers=AUTH).json()["id"] == run["id"]
    package = client.get(f"/runs/{run['id']}/package", headers=AUTH).json()
    assert package["completion"] == "complete"
    trace = client.get(f"/runs/{run['id']}/trace", headers=AUTH).json()
    assert len(trace["tool_events"]) == run["tool_calls"]
    events = client.get(f"/runs/{run['id']}/events?after=0", headers=AUTH).json()
    assert [e["sequence"] for e in events] == sorted(e["sequence"] for e in events)
    tail = client.get(
        f"/runs/{run['id']}/events?after={events[-1]['sequence']}", headers=AUTH
    )
    assert tail.json() == []


def test_duplicate_runs_are_rejected_and_keys_replay(client: TestClient) -> None:
    incident = _ingest(client, "gcp-pubsub-unavailable")
    key = str(uuid4())
    first = _start(client, incident, key)
    replay = _start(client, incident, key)
    assert replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]
    second = _start(client, incident)
    assert second.status_code == 409


def test_approve_then_run_is_final(client: TestClient) -> None:
    incident = _ingest(client, "sql-filter-change")
    run = _start(client, incident).json()
    review = {
        "revision": run["revision"],
        "idempotency_key": str(uuid4()),
        "decision": "approve",
    }
    approved = client.post(f"/runs/{run['id']}/review", json=review, headers=AUTH)
    assert approved.status_code == 201
    assert approved.json()["actor_id"] == "api-user"
    assert client.get(f"/runs/{run['id']}", headers=AUTH).json()["state"] == "approved"
    again = {**review, "idempotency_key": str(uuid4()), "decision": "reject"}
    assert (
        client.post(f"/runs/{run['id']}/review", json=again, headers=AUTH).status_code
        == 409
    )


def test_partial_results_cannot_be_approved(client: TestClient) -> None:
    incident = _ingest(client, "ambiguous-two-candidates")
    run = _start(client, incident).json()
    body = {
        "revision": run["revision"],
        "idempotency_key": str(uuid4()),
        "decision": "approve",
    }
    response = client.post(f"/runs/{run['id']}/review", json=body, headers=AUTH)
    assert response.status_code == 409


def test_replayed_key_with_different_decision_is_rejected(client: TestClient) -> None:
    incident = _ingest(client, "sql-filter-change")
    run = _start(client, incident).json()
    key = str(uuid4())
    ok = {"revision": run["revision"], "idempotency_key": key, "decision": "reject"}
    assert (
        client.post(f"/runs/{run['id']}/review", json=ok, headers=AUTH).status_code
        == 201
    )
    assert (
        client.post(f"/runs/{run['id']}/review", json=ok, headers=AUTH).status_code
        == 201
    )
    changed = {**ok, "decision": "approve"}
    assert (
        client.post(f"/runs/{run['id']}/review", json=changed, headers=AUTH).status_code
        == 409
    )


def test_stale_revision_is_rejected(client: TestClient) -> None:
    incident = _ingest(client, "sql-filter-change")
    run = _start(client, incident).json()
    body = {
        "revision": run["revision"] + 5,
        "idempotency_key": str(uuid4()),
        "decision": "reject",
    }
    assert (
        client.post(f"/runs/{run['id']}/review", json=body, headers=AUTH).status_code
        == 409
    )


def test_request_investigation_creates_bounded_revisions(client: TestClient) -> None:
    incident = _ingest(client, "app-release-typeerror")
    run = _start(client, incident).json()
    revision = run["revision"]
    for _ in range(2):
        body = {
            "revision": revision,
            "idempotency_key": str(uuid4()),
            "decision": "request_investigation",
            "feedback": "Check the batch size metric",
        }
        response = client.post(f"/runs/{run['id']}/review", json=body, headers=AUTH)
        assert response.status_code == 201, response.text
        revision += 1
    current = client.get(f"/runs/{run['id']}", headers=AUTH).json()
    assert current["revision"] == revision
    body = {
        "revision": revision,
        "idempotency_key": str(uuid4()),
        "decision": "request_investigation",
        "feedback": "One more try",
    }
    assert (
        client.post(f"/runs/{run['id']}/review", json=body, headers=AUTH).status_code
        == 409
    )


def test_review_requires_a_valid_token(client: TestClient) -> None:
    incident = _ingest(client, "sql-filter-change")
    run = _start(client, incident).json()
    body = {
        "revision": run["revision"],
        "idempotency_key": str(uuid4()),
        "decision": "reject",
    }
    assert client.post(f"/runs/{run['id']}/review", json=body).status_code == 401


def test_unknown_run_is_not_found(client: TestClient) -> None:
    assert client.get(f"/runs/{uuid4()}", headers=AUTH).status_code == 404


def test_oversized_chunked_body_without_length_is_refused(client: TestClient) -> None:
    def chunks():
        for _ in range(11):
            yield b"x" * (1024 * 1024)

    response = client.post("/incidents", content=chunks(), headers=AUTH)
    assert response.status_code == 413


def test_non_numeric_content_length_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/incidents", content=b"{}", headers={**AUTH, "Content-Length": "abc"}
    )
    assert response.status_code == 400


# Review findings (PR #38) -----------------------------------------------------


def test_bearer_scheme_is_case_insensitive_and_whitespace_tolerant(
    client: TestClient,
) -> None:
    headers = {"Authorization": f"bearer    {TOKEN}"}
    # Authenticated, so the empty body fails validation instead of returning 401.
    assert client.post("/incidents", content=b"{}", headers=headers).status_code == 422


def test_equivalent_bundle_json_returns_the_same_incident(client: TestClient) -> None:
    data = json.loads(_bundle("pipeline-oom"))
    first = client.post("/incidents", content=json.dumps(data).encode(), headers=AUTH)
    reformatted = json.dumps(data, indent=3, sort_keys=True).encode()
    second = client.post("/incidents", content=reformatted, headers=AUTH)
    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["id"] == first.json()["id"]


def test_interactive_docs_are_closed_and_schema_needs_a_token(
    client: TestClient,
) -> None:
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 401
    schema = client.get("/openapi.json", headers=AUTH)
    assert schema.status_code == 200 and "paths" in schema.json()


def test_superseded_revisions_stay_retrievable(client: TestClient) -> None:
    run_id = _start(client, _ingest(client, "pipeline-oom")).json()["id"]
    review = client.post(
        f"/runs/{run_id}/review",
        json={
            "revision": 1,
            "idempotency_key": str(uuid4()),
            "decision": "request_investigation",
            "feedback": "check the upstream extract",
        },
        headers=AUTH,
    )
    assert review.status_code == 201, review.text
    current = client.get(f"/runs/{run_id}", headers=AUTH).json()
    assert current["revision"] == 2 and current["state"] == "awaiting_review"
    past = client.get(f"/runs/{run_id}/package?revision=1", headers=AUTH)
    assert past.status_code == 200 and past.json()["run"]["revision"] == 1
    assert (
        client.get(f"/runs/{run_id}/package?revision=9", headers=AUTH).status_code
        == 404
    )


def test_event_numbers_continue_across_revisions(client: TestClient) -> None:
    run_id = _start(client, _ingest(client, "pipeline-oom")).json()["id"]
    first_trace = client.get(f"/runs/{run_id}/trace?revision=1", headers=AUTH).json()
    last_first = max(event["sequence"] for event in first_trace["events"])
    client.post(
        f"/runs/{run_id}/review",
        json={
            "revision": 1,
            "idempotency_key": str(uuid4()),
            "decision": "request_investigation",
            "feedback": "more context",
        },
        headers=AUTH,
    )
    events = client.get(f"/runs/{run_id}/events?after={last_first}", headers=AUTH)
    assert events.status_code == 200
    assert events.json(), "a cursor from revision 1 must still see revision 2 events"
    assert min(event["sequence"] for event in events.json()) > last_first


def test_failed_rerun_leaves_the_run_unchanged() -> None:
    from causivern_agent.review import ReviewError, ReviewStore, RunRecord
    from causivern_contracts.models import ReviewRequest

    result = investigate(
        BundleAdapter.from_json(_bundle("pipeline-oom")), redact, run_id=uuid4()
    )
    store = ReviewStore()
    run_id = result.package.run.id
    store.add(RunRecord(result=result))

    def broken(revision: int, incident_id: UUID, sequence_start: int):
        raise RuntimeError("internal detail")

    request = ReviewRequest(
        revision=1,
        idempotency_key=uuid4(),
        decision="request_investigation",
        feedback="check again",
    )
    with pytest.raises(ReviewError) as caught:
        store.decide(run_id, request, "api-user", datetime.now(UTC), broken)
    assert caught.value.status == 500
    assert "internal detail" not in caught.value.message
    record = store.get(run_id)
    assert record.state == "awaiting_review"
    assert record.feedback == []


def test_failed_assembly_is_final_and_not_reviewable() -> None:
    from causivern_agent.review import ReviewError, ReviewStore, RunRecord
    from causivern_contracts.models import ReviewRequest

    result = investigate(
        BundleAdapter.from_json(_bundle("pipeline-oom")), redact, run_id=uuid4()
    )
    failed_run = result.package.run.model_copy(update={"state": "failed"})
    failed = InvestigationResult(
        package=result.package.model_copy(update={"run": failed_run}),
        trace=result.trace,
    )
    store = ReviewStore()
    store.add(RunRecord(result=failed))
    assert store.get(failed.package.run.id).run().state == "failed"
    request = ReviewRequest(revision=1, idempotency_key=uuid4(), decision="approve")
    with pytest.raises(ReviewError) as caught:
        store.decide(
            failed.package.run.id, request, "api-user", datetime.now(UTC), None
        )
    assert caught.value.status == 409


def test_no_second_run_while_a_revision_awaits_review(client: TestClient) -> None:
    incident = _ingest(client, "pipeline-oom")
    run_id = _start(client, incident).json()["id"]
    client.post(
        f"/runs/{run_id}/review",
        json={
            "revision": 1,
            "idempotency_key": str(uuid4()),
            "decision": "request_investigation",
            "feedback": "check again",
        },
        headers=AUTH,
    )
    # The superseded run is replaced by a revision that is still awaiting review.
    assert _start(client, incident).status_code == 409


# Durable state (#13, #19) and readable export (#18) ---------------------------


def _restart() -> None:
    """Drop the in-process service so the next request reloads everything from disk."""
    import causivern_api.main as api_main

    if api_main._service is not None:
        api_main._service.storage.close()
    api_main._service = None


def test_state_survives_a_restart(client: TestClient) -> None:
    original = _bundle("pipeline-oom")
    incident = client.post("/incidents", content=original, headers=AUTH).json()["id"]
    key = str(uuid4())
    run = _start(client, incident, key).json()
    review = client.post(
        f"/runs/{run['id']}/review",
        json={
            "revision": 1,
            "idempotency_key": str(uuid4()),
            "decision": "request_investigation",
            "feedback": "check the extract",
        },
        headers=AUTH,
    )
    assert review.status_code == 201, review.text

    _restart()

    current = client.get(f"/runs/{run['id']}", headers=AUTH).json()
    assert current["revision"] == 2 and current["state"] == "awaiting_review"
    assert (
        client.get(f"/runs/{run['id']}/package?revision=1", headers=AUTH).status_code
        == 200
    )
    # The start key and the active marker were persisted with the run.
    replay = _start(client, incident, key)
    assert replay.status_code == 200 and replay.json()["id"] == run["id"]
    assert _start(client, incident, str(uuid4())).status_code == 409
    # Reingesting the same bundle after a restart is recognized, not duplicated.
    again = client.post("/incidents", content=original, headers=AUTH)
    assert again.status_code == 200
    assert again.json()["id"] == incident


def test_restart_keeps_review_idempotency(client: TestClient) -> None:
    incident = _ingest(client, "pipeline-oom")
    run_id = _start(client, incident).json()["id"]
    body = {
        "revision": 1,
        "idempotency_key": str(uuid4()),
        "decision": "reject",
    }
    first = client.post(f"/runs/{run_id}/review", json=body, headers=AUTH)
    assert first.status_code == 201

    _restart()

    replay = client.post(f"/runs/{run_id}/review", json=body, headers=AUTH)
    assert replay.status_code == 201
    assert replay.json()["decided_at"] == first.json()["decided_at"]
    assert client.get(f"/runs/{run_id}", headers=AUTH).json()["state"] == "rejected"


def test_markdown_export_is_served_from_the_package(client: TestClient) -> None:
    incident = _ingest(client, "pipeline-oom")
    run_id = _start(client, incident).json()["id"]
    response = client.get(f"/runs/{run_id}/package.md", headers=AUTH)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/markdown")
    assert response.text.startswith(f"# Approval package for run {run_id}")
    assert "## Evidence index" in response.text
    evidence = client.get(f"/runs/{run_id}/package", headers=AUTH).json()["evidence"]
    assert evidence[0]["id"] in response.text


def test_markdown_export_escapes_submitted_text(client: TestClient) -> None:
    data = json.loads(_bundle("pipeline-oom"))
    data["signals"][0]["summary"] = "[click](https://example.invalid) *bold* <b>x</b>"
    data["bundle_id"] = "markdown-" + uuid4().hex
    created = client.post("/incidents", content=json.dumps(data).encode(), headers=AUTH)
    assert created.status_code == 201
    run_id = _start(client, created.json()["id"]).json()["id"]
    text = client.get(f"/runs/{run_id}/package.md", headers=AUTH).text
    assert "[click](https://example.invalid)" not in text
    assert "\\[click\\]" in text
    assert "<b>x</b>" not in text


def test_switching_database_closes_the_previous_connection(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import causivern_api.main as api_main

    previous = api_main._svc().storage
    monkeypatch.setenv("CAUSIVERN_DB_PATH", str(tmp_path / "other.sqlite3"))
    api_main._svc()
    with pytest.raises(sqlite3.ProgrammingError):
        previous._db.execute("SELECT 1")


def test_distinct_decimal_values_conflict(client):
    first = _bundle("pipeline-oom").replace(b'"content":', b'"content":', 1)
    data = json.loads(first)
    data["records"][0]["content"] = {"value": "PLACEHOLDER"}
    first = json.dumps(data).replace('"PLACEHOLDER"', "0.123456789012345678").encode()
    assert client.post("/incidents", content=first, headers=AUTH).status_code == 201
    changed = first.replace(b"0.123456789012345678", b"0.123456789012345679")
    assert client.post("/incidents", content=changed, headers=AUTH).status_code == 409


def test_review_body_limit_and_sensitive_feedback(client):
    incident = _ingest(client, "pipeline-oom")
    run = _start(client, incident).json()
    path = f"/runs/{run['id']}/review"
    assert (
        client.post(
            path,
            content=b"x",
            headers={**AUTH, "Content-Length": str(11 * 1024 * 1024)},
        ).status_code
        == 413
    )
    response = client.post(
        path,
        json={
            "revision": 1,
            "idempotency_key": str(uuid4()),
            "decision": "reject",
            "feedback": "password=synthetic-review-secret",
        },
        headers=AUTH,
    )
    assert response.status_code == 422
    assert "synthetic-review-secret" not in response.text
    assert (
        client.get(f"/runs/{run['id']}", headers=AUTH).json()["state"]
        == "awaiting_review"
    )


def test_database_persists_only_sanitized_content(client):
    from causivern_api import main

    data = json.loads(_bundle("pipeline-oom"))
    data["records"][0]["content"] = {
        "password": {"nested": "synthetic-private-value"},
        "message": "OOMKilled password=synthetic-inline-secret",
    }
    response = client.post("/incidents", json=data, headers=AUTH)
    assert response.status_code == 201
    row = main._svc().storage.get_incident(UUID(response.json()["id"]))
    assert row is not None
    assert b"synthetic-private-value" not in row[1]
    assert b"synthetic-inline-secret" not in row[1]
    _restart()
    assert _start(client, response.json()["id"]).status_code == 202


def test_failed_review_write_does_not_publish_state(client, monkeypatch):
    from causivern_api import main

    incident = _ingest(client, "pipeline-oom")
    run = _start(client, incident).json()
    body = {"revision": 1, "idempotency_key": str(uuid4()), "decision": "reject"}

    def fail(*args, **kwargs):
        raise OSError("disk failed")

    with monkeypatch.context() as patch:
        patch.setattr(main._svc().storage, "commit_run", fail)
        assert (
            client.post(
                f"/runs/{run['id']}/review", json=body, headers=AUTH
            ).status_code
            == 503
        )
    assert (
        client.get(f"/runs/{run['id']}", headers=AUTH).json()["state"]
        == "awaiting_review"
    )
    _restart()
    assert (
        client.post(f"/runs/{run['id']}/review", json=body, headers=AUTH).status_code
        == 201
    )


def test_padded_credential_and_phone_are_not_persisted(client):
    from causivern_api import main

    data = json.loads(_bundle("pipeline-oom"))
    data["records"][0]["content"] = {
        "x" * 120 + "_password": "synthetic-padded-value",
        "message": "call +1 202-555-0199",
    }
    response = client.post("/incidents", json=data, headers=AUTH)
    assert response.status_code == 201
    row = main._svc().storage.get_incident(UUID(response.json()["id"]))
    assert row is not None
    assert b"synthetic-padded-value" not in row[1]
    assert b"202-555-0199" not in row[1]


def test_list_incidents_and_runs_require_auth_and_paginate(client: TestClient) -> None:
    assert client.get("/incidents").status_code == 401
    inc_a = _ingest(client, "pipeline-oom")
    inc_b = _ingest(client, "schema-removed-field")
    assert client.get(f"/incidents/{inc_a}/runs").status_code == 401
    assert client.get(f"/incidents/{uuid4()}/runs", headers=AUTH).status_code == 404

    listed = client.get("/incidents?limit=1&offset=0", headers=AUTH)
    assert listed.status_code == 200
    assert listed.headers["cache-control"] == "no-store"
    assert [row["id"] for row in listed.json()] == [inc_b]

    second = client.get("/incidents?limit=1&offset=1", headers=AUTH)
    assert second.status_code == 200
    assert [row["id"] for row in second.json()] == [inc_a]

    assert client.get("/incidents?limit=201", headers=AUTH).status_code == 422
    assert (
        client.get("/incidents?offset=9223372036854775808", headers=AUTH).status_code
        == 422
    )

    run_id = _start(client, inc_a).json()["id"]
    runs = client.get(f"/incidents/{inc_a}/runs", headers=AUTH)
    assert runs.status_code == 200
    assert runs.headers["cache-control"] == "no-store"
    assert [row["id"] for row in runs.json()] == [run_id]

    md = client.get(f"/runs/{run_id}/package.md", headers=AUTH)
    assert md.status_code == 200
    assert md.headers["cache-control"] == "no-store"


def test_request_investigation_runs_feedback_guided_search(client: TestClient) -> None:
    incident = _ingest(client, "pipeline-oom")
    run_id = _start(client, incident).json()["id"]
    review = client.post(
        f"/runs/{run_id}/review",
        json={
            "revision": 1,
            "idempotency_key": str(uuid4()),
            "decision": "request_investigation",
            "feedback": "Please check 'OOMKilled' logs",
        },
        headers=AUTH,
    )
    assert review.status_code == 201
    trace = client.get(f"/runs/{run_id}/trace?revision=2", headers=AUTH)
    assert trace.status_code == 200
    events = trace.json()["events"]
    assert any("Feedback-guided read-only search" in e["summary"] for e in events)
    assert trace.json()["run"]["tool_calls"] == len(trace.json()["tool_events"])


def test_every_run_read_is_marked_no_store(client: TestClient) -> None:
    # Run, package, trace and event reads carry incident evidence; no cache may keep them.
    run_id = _start(client, _ingest(client, "pipeline-oom")).json()["id"]
    for path in ("", "/package", "/package.md", "/trace", "/events"):
        response = client.get(f"/runs/{run_id}{path}", headers=AUTH)
        assert response.status_code == 200, path
        assert response.headers["cache-control"] == "no-store", path
