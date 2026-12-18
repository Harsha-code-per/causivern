"""Run API: auth, ingestion, run lifecycle, package/trace access and review rules."""

import json
from uuid import uuid4

import pytest
from causivern_api.main import app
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
