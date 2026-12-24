"""Self-service accounts: private workspaces, limits and no operator powers (#104)."""

from __future__ import annotations

import io
import json
import os
import zipfile
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
from causivern_agent.byok import ByokSettingsService, EncryptedCredentialVault
from causivern_api import accounts as accounts_module
from causivern_api.multiworker import (
    PostgresWorkspaceStore,
    RelationalWorkspaceStore,
    SqliteWorkspaceStore,
    WorkspaceAuthenticator,
    create_scoped_app,
)
from fastapi.testclient import TestClient

_OPERATOR = {"Authorization": "Bearer operator-token-000001"}
_PASSWORD = "correct horse battery"
_SCENARIOS = (
    Path(__file__).resolve().parents[1] / "evaluations" / "dataset" / "scenarios"
)


@pytest.fixture(params=["sqlite", "postgres"])
def store(
    request: pytest.FixtureRequest, tmp_path: Path
) -> Iterator[RelationalWorkspaceStore]:
    created: RelationalWorkspaceStore
    if request.param == "postgres":
        dsn = os.environ.get("CAUSIVERN_TEST_POSTGRES_URL")
        if not dsn:
            pytest.skip("requires an empty disposable PostgreSQL database")
        created = PostgresWorkspaceStore(dsn, b"f" * 32)
    else:
        created = SqliteWorkspaceStore(tmp_path / "accounts.sqlite3")
    yield created
    created.close()


@pytest.fixture
def client(store: RelationalWorkspaceStore) -> TestClient:
    return TestClient(
        create_scoped_app(
            store,
            WorkspaceAuthenticator({"operator": "operator-token-000001"}),
            byok_service=ByokSettingsService(EncryptedCredentialVault(b"k" * 32)),
        )
    )


def _email() -> str:
    return f"{uuid4().hex}@example.test"


def _join(client: TestClient, email: str | None = None) -> dict[str, str]:
    body = {"email": email or _email(), "password": _PASSWORD}
    answer = client.post("/accounts", json=body, headers=_OPERATOR)
    assert answer.status_code == 201
    return {"Authorization": f"Bearer {answer.json()['token']}"}


def _scenario(name: str) -> bytes:
    return (_SCENARIOS / f"{name}.json").read_bytes()


def _start(client: TestClient, incident: str, who: dict[str, str]) -> int:
    return client.post(
        f"/incidents/{incident}/runs",
        json={"idempotency_key": str(uuid4())},
        headers=who,
    ).status_code


def test_each_account_sees_only_its_own_incidents(client: TestClient) -> None:
    ann, ben = _join(client), _join(client)
    added = client.post("/incidents", content=_scenario("pipeline-oom"), headers=ann)
    incident = added.json()["id"]
    assert added.status_code == 201
    assert _start(client, incident, ann) == 202
    run = client.get(f"/incidents/{incident}/runs", headers=ann).json()[0]["id"]

    assert len(client.get("/incidents", headers=ann).json()) == 1
    assert client.get("/incidents", headers=ben).json() == []
    assert _start(client, incident, ben) == 404
    for path in ("", "/trace", "/events", "/package", "/package.md"):
        assert client.get(f"/runs/{run}{path}", headers=ann).status_code == 200
        assert client.get(f"/runs/{run}{path}", headers=ben).status_code == 404


def test_sign_in_needs_the_right_password_and_sign_out_ends_the_session(
    client: TestClient,
) -> None:
    email = _email()
    _join(client, email)
    again = {"email": email.upper(), "password": _PASSWORD}
    assert client.post("/accounts", json=again, headers=_OPERATOR).status_code == 409
    wrong = {"email": email, "password": "wrong horse battery"}
    unknown = {"email": _email(), "password": _PASSWORD}
    for body in (wrong, unknown):
        refused = client.post("/sessions", json=body, headers=_OPERATOR)
        assert (refused.status_code, refused.json()) == (
            401,
            {"detail": "wrong email or password"},
        )
    token = client.post("/sessions", json=again, headers=_OPERATOR).json()["token"]
    session = {"Authorization": f"Bearer {token}"}
    assert client.get("/incidents", headers=session).status_code == 200
    out = client.delete("/sessions", headers=_OPERATOR | {"X-Session": token})
    assert out.status_code == 204
    assert client.get("/incidents", headers=session).status_code == 401


def test_sessions_expire(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(accounts_module, "SESSION_SECONDS", 0)
    assert client.get("/incidents", headers=_join(client)).status_code == 401


def test_an_account_has_no_operator_powers(client: TestClient) -> None:
    ann = _join(client)
    body = {"email": _email(), "password": _PASSWORD}
    assert client.post("/accounts", json=body).status_code == 401
    assert client.post("/accounts", json=body, headers=ann).status_code == 403
    assert client.post("/sessions", json=body, headers=ann).status_code == 403
    assert client.get("/settings/providers", headers=_OPERATOR).status_code == 200
    assert client.get("/settings/providers", headers=ann).status_code == 403
    bind = {"env_var": "GROQ_API_KEY"}
    path = "/settings/providers/groq/env-reference"
    assert client.put(path, json=bind, headers=ann).status_code == 403


def test_neither_email_nor_password_nor_token_is_stored(
    client: TestClient, store: RelationalWorkspaceStore
) -> None:
    email = _email()
    token = _join(client, email)["Authorization"].removeprefix("Bearer ")
    saved = "".join(
        str(tuple(row))
        for table in ("mw_accounts", "mw_sessions")
        for row in store._db.execute(f"SELECT * FROM {table}").fetchall()
    )
    for secret in (email, _PASSWORD, token):
        assert secret not in saved


def test_daily_limit_covers_new_runs_and_repeat_investigations(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(accounts_module, "DAILY_RUNS", 2)
    ann = _join(client)
    ids = [
        client.post("/incidents", content=_scenario(name), headers=ann).json()["id"]
        for name in ("pipeline-oom", "injection-in-log")
    ]
    assert _start(client, ids[0], ann) == 202
    run = client.get(f"/incidents/{ids[0]}/runs", headers=ann).json()[0]["id"]

    def ask_again(revision: int) -> int:
        return client.post(
            f"/runs/{run}/review",
            json={
                "revision": revision,
                "idempotency_key": str(uuid4()),
                "decision": "request_investigation",
                "feedback": "Look at the loader again.",
            },
            headers=ann,
        ).status_code

    assert ask_again(1) == 201
    assert ask_again(2) == 429
    assert _start(client, ids[1], ann) == 429
    # The operator's own workspace has no such limit.
    for _ in range(3):
        bundle = json.loads(_scenario("pipeline-oom")) | {"bundle_id": uuid4().hex}
        added = client.post("/incidents", content=json.dumps(bundle), headers=_OPERATOR)
        assert _start(client, added.json()["id"], _OPERATOR) == 202


def test_storage_limit_refuses_new_incidents_but_not_repeats(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ann = _join(client)
    first = _scenario("pipeline-oom")
    assert client.post("/incidents", content=first, headers=ann).status_code == 201
    monkeypatch.setattr(accounts_module, "MAX_STORED_BYTES", 1)
    assert client.post("/incidents", content=first, headers=ann).status_code == 200
    second = _scenario("injection-in-log")
    assert client.post("/incidents", content=second, headers=ann).status_code == 507


def test_password_guessing_is_slowed_down(client: TestClient) -> None:
    email = _email()
    _join(client, email)
    body = {"email": email, "password": "wrong horse battery", "client": "192.0.2.1"}
    codes = [
        client.post("/sessions", json=body, headers=_OPERATOR).status_code
        for _ in range(11)
    ]
    assert codes == [401] * 10 + [429]
    # Someone else's guesses do not lock the owner out.
    owner = {"email": email, "password": _PASSWORD, "client": "192.0.2.2"}
    assert client.post("/sessions", json=owner, headers=_OPERATOR).status_code == 201


def test_a_zip_of_plain_files_is_accepted(client: TestClient) -> None:
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as archive:
        archive.writestr(
            "logs/loader.log", "2026-12-18T06:00:00Z ERROR loader OOMKilled limit 2Gi\n"
        )
        archive.writestr("alerts.json", '[{"summary": "loader failed"}]')
    ann = _join(client)
    added = client.post("/incidents", content=packed.getvalue(), headers=ann)
    assert added.status_code == 201
    broken = client.post("/incidents", content=b"PK\x03\x04 broken", headers=ann)
    assert broken.status_code == 422


def test_public_samples_are_bundles_without_their_answers() -> None:
    root = Path(__file__).resolve().parents[1]
    unseen = [
        json.loads(path.read_text())["bundle"]
        for path in (root / "evaluations" / "unseen").glob("*.json")
    ]
    samples = list((root / "apps" / "web" / "public" / "samples").glob("*.json"))
    assert len(samples) == 3
    for sample in samples:
        assert json.loads(sample.read_text()) in unseen
