"""An existing single-token volume keeps its history under the scoped API (#95)."""

from pathlib import Path
from uuid import uuid4

import pytest
from causivern_api.main import app
from causivern_api.multiworker import create_scoped_app_from_env
from fastapi.testclient import TestClient

# Quotes and a backslash broke the token map when Compose built the JSON itself.
TOKEN = 'quote"back\\slash-token-01'
HEAD = {"Authorization": f"Bearer {TOKEN}"}
BUNDLE = (
    Path(__file__).parents[1]
    / "evaluations"
    / "dataset"
    / "scenarios"
    / "pipeline-oom.json"
).read_bytes()


@pytest.fixture
def _env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "CAUSIVERN_WORKSPACE_TOKENS",
        "CAUSIVERN_PRINCIPALS",
        "CAUSIVERN_DATABASE_URL",
        "CAUSIVERN_REQUIRE_POSTGRES",
        "CAUSIVERN_VAULT_KEY",
        "CAUSIVERN_FREE_MODELS",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CAUSIVERN_API_TOKEN", TOKEN)
    monkeypatch.setenv("CAUSIVERN_DB_PATH", str(tmp_path / "causivern.sqlite3"))
    monkeypatch.setenv("CAUSIVERN_CHECKPOINT_DIR", str(tmp_path / "checkpoints"))


@pytest.mark.usefixtures("_env")
def test_legacy_runs_and_reviews_stay_visible_and_reviewable() -> None:
    key = str(uuid4())
    with TestClient(app) as legacy:
        incident = legacy.post("/incidents", content=BUNDLE, headers=HEAD).json()["id"]
        url = f"/incidents/{incident}/runs"
        run = legacy.post(url, json={"idempotency_key": key}, headers=HEAD).json()["id"]
        before = legacy.get(f"/runs/{run}/package", headers=HEAD).json()

    client = TestClient(create_scoped_app_from_env())
    listed = client.get("/incidents", headers=HEAD).json()
    assert [item["id"] for item in listed] == [incident]
    assert client.get(f"/runs/{run}/package", headers=HEAD).json() == before
    # The same bundle and key still mean the same incident and run.
    again = client.post("/incidents", content=BUNDLE, headers=HEAD)
    assert again.json()["id"] == incident
    replay = client.post(url, json={"idempotency_key": key}, headers=HEAD)
    assert replay.json()["id"] == run
    review = {"revision": 1, "idempotency_key": str(uuid4()), "decision": "approve"}
    assert (
        client.post(f"/runs/{run}/review", json=review, headers=HEAD).status_code == 201
    )

    # A second start imports nothing and does not undo the decision.
    restarted = TestClient(create_scoped_app_from_env())
    assert len(restarted.get("/incidents", headers=HEAD).json()) == 1
    assert restarted.get(f"/runs/{run}", headers=HEAD).json()["state"] == "approved"


@pytest.mark.usefixtures("_env")
def test_hosted_mode_never_falls_back_to_the_single_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CAUSIVERN_REQUIRE_POSTGRES", "1")
    with pytest.raises(ValueError, match="CAUSIVERN_WORKSPACE_TOKENS"):
        create_scoped_app_from_env()
