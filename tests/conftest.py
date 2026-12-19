"""Shared test fixtures. Each test gets its own SQLite file, so runs never leak between tests."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolated_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CAUSIVERN_DB_PATH", str(tmp_path / "causivern-test.sqlite3"))
