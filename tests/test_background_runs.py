"""Runs that continue after the response, with live events and recovery (#85)."""

import json
import threading
import time
from pathlib import Path
from uuid import uuid4

import pytest
from causivern_agent.model_gateway import Completion
from causivern_agent.orchestrator import FileCheckpointStore
from causivern_api.multiworker import (
    SqliteWorkspaceStore,
    WorkspaceAuthenticator,
    create_scoped_app,
)
from causivern_contracts.models import Usage
from fastapi.testclient import TestClient
from reasoning_fakes import answer

HEAD = {"Authorization": "Bearer background-token-0001"}
ASYNC = HEAD | {"Prefer": "respond-async"}
BUNDLE = (
    Path(__file__).parents[1]
    / "evaluations"
    / "dataset"
    / "scenarios"
    / "pipeline-oom.json"
).read_bytes()


class GatedPool:
    """Blocks inside the model step until the test releases it."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.entered = threading.Event()

    async def complete(self, messages, output, budget, **kwargs):  # type: ignore[no-untyped-def]
        self.entered.set()
        assert self.release.wait(10)
        budget.reserve(1)
        usage = Usage(
            provider="fixture",
            model="gated",
            prompt_version=kwargs["prompt_version"],
            model_calls=1,
            tool_calls=0,
            elapsed_ms=0,
        )
        budget.usage.append(usage)
        return Completion(output.model_validate(answer(messages[0].content)), usage)


def _client(tmp_path: Path, pool: GatedPool | None) -> TestClient:
    return TestClient(
        create_scoped_app(
            SqliteWorkspaceStore(tmp_path / "runs.db"),
            WorkspaceAuthenticator({"ws": "background-token-0001"}),
            checkpoints=FileCheckpointStore(tmp_path / "checkpoints"),
            free_pool=pool,  # type: ignore[arg-type]
        )
    )


def _start(client: TestClient) -> tuple[str, str]:
    incident = client.post("/incidents", content=BUNDLE, headers=HEAD).json()["id"]
    response = client.post(
        f"/incidents/{incident}/runs",
        json={"idempotency_key": str(uuid4())},
        headers=ASYNC,
    )
    assert response.status_code == 202, response.text
    assert response.json()["state"] == "investigating"
    return incident, response.json()["id"]


def _wait_until_done(client: TestClient, run_id: str) -> str:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        state = client.get(f"/runs/{run_id}", headers=HEAD).json()["state"]
        if state != "investigating":
            return state
        time.sleep(0.02)
    pytest.fail("the run did not finish")


def test_run_reports_progress_before_it_finishes(tmp_path: Path) -> None:
    pool = GatedPool()
    client = _client(tmp_path, pool)
    incident, run_id = _start(client)
    assert pool.entered.wait(10)

    events = client.get(f"/runs/{run_id}/events", headers=HEAD).json()
    assert any(event["kind"] == "tool" for event in events)
    assert client.get(f"/runs/{run_id}/package", headers=HEAD).status_code == 409
    review = client.post(
        f"/runs/{run_id}/review",
        json={"revision": 1, "idempotency_key": str(uuid4()), "decision": "approve"},
        headers=HEAD,
    )
    assert review.status_code == 409
    second = client.post(
        f"/incidents/{incident}/runs",
        json={"idempotency_key": str(uuid4())},
        headers=ASYNC,
    )
    assert second.status_code == 409

    pool.release.set()
    assert _wait_until_done(client, run_id) == "awaiting_review"
    package = client.get(f"/runs/{run_id}/package", headers=HEAD).json()
    assert package["diagnosis"]["root_cause"]
    final = client.get(f"/runs/{run_id}/events", headers=HEAD).json()
    sequences = [event["sequence"] for event in final]
    assert sequences == sorted(set(sequences))
    assert len(final) > len(events)


def test_run_left_behind_by_a_stopped_process_is_picked_up(tmp_path: Path) -> None:
    first = _client(tmp_path, None)
    incident = first.post("/incidents", content=BUNDLE, headers=HEAD).json()["id"]
    # Store the pending run exactly as a process that stopped before working on it.
    stopped = pytest.MonkeyPatch()
    stopped.setattr(
        "causivern_api.multiworker.ThreadPoolExecutor.submit", lambda *a, **k: None
    )
    run_id = first.post(
        f"/incidents/{incident}/runs",
        json={"idempotency_key": str(uuid4())},
        headers=ASYNC,
    ).json()["id"]
    stopped.undo()

    second = _client(tmp_path, None)
    assert _wait_until_done(second, run_id) == "awaiting_review"


def test_failed_background_run_is_reported_not_stuck(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def explode(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("synthetic failure")

    client = _client(tmp_path, None)
    monkeypatch.setattr(
        "causivern_api.multiworker.run_resumable_investigation", explode
    )
    _, run_id = _start(client)
    assert _wait_until_done(client, run_id) == "failed"


def test_same_key_replays_the_same_run(tmp_path: Path) -> None:
    client = _client(tmp_path, None)
    incident = client.post("/incidents", content=BUNDLE, headers=HEAD).json()["id"]
    body = json.dumps({"idempotency_key": str(uuid4())})
    url = f"/incidents/{incident}/runs"
    runs = [
        client.post(
            url, content=body, headers=ASYNC | {"Content-Type": "application/json"}
        )
        for _ in range(2)
    ]
    assert runs[0].json()["id"] == runs[1].json()["id"]
    assert runs[1].status_code == 200


def test_unfamiliar_json_export_is_accepted_and_masked(tmp_path: Path) -> None:
    export = {
        "alert": {"service": "orders-api", "message": "error rate is high"},
        "logs": [
            {
                "timestamp": "2026-12-20T08:00:00Z",
                "service": "orders-api",
                "message": "connection refused password=hunter2-very-secret",
            }
        ],
    }
    store = SqliteWorkspaceStore(tmp_path / "state.sqlite3")
    app = create_scoped_app(
        store,
        WorkspaceAuthenticator({"team": "background-token-0001"}),
        checkpoints=FileCheckpointStore(tmp_path / "checkpoints"),
    )
    with TestClient(app) as client:
        first = client.post("/incidents", json=export, headers=HEAD)
        again = client.post("/incidents", json=export, headers=HEAD)
        assert first.status_code == 201, first.text
        assert again.json()["id"] == first.json()["id"]
        run = client.post(
            f"/incidents/{first.json()['id']}/runs",
            json={"idempotency_key": str(uuid4())},
            headers=HEAD,
        ).json()
        package = client.get(f"/runs/{run['id']}/package", headers=HEAD)
        assert "connection refused" in package.text
        assert "hunter2" not in package.text

        # A document that says it is a v1 bundle is checked as one, never guessed around.
        broken = client.post(
            "/incidents", json=export | {"schema_version": "1.0"}, headers=HEAD
        )
        assert broken.status_code == 422
