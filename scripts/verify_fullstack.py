"""Opt-in live full-stack smoke verifier: real FastAPI + real Next.js server (#22, #20).

Usage:
    CAUSIVERN_E2E_LIVE=1 uv run python scripts/verify_fullstack.py

Starts uvicorn (scoped multiworker factory + temp SQLite DB + temp vault + checkpoints)
and Next.js production server (`apps/web`) on free loopback ports, exercises:
  1. API /health & unauthenticated 401 enforcement
  2. Incident ingestion + run start + package + trace + events + Markdown export
  3. Authenticated live SSR HTML at `/` and `/settings` with zero token leakage
  4. Live Next.js proxy review POST (request_investigation with feedback -> approve)
  5. Stale revision 409 & Markdown attachment header check
Stops both subprocesses cleanly on exit and deletes temporary state.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_BUNDLE = ROOT / "evaluations" / "dataset" / "scenarios" / "pipeline-oom.json"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_ready(
    url: str, *, timeout_s: float = 20.0, headers: dict[str, str] | None = None
) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            res = httpx.get(url, headers=headers or {}, timeout=2.0)
            if res.status_code < 500:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise TimeoutError(f"Service did not become ready: {url}")


def _verify() -> dict[str, object]:
    api_port = _free_port()
    web_port = _free_port()
    api_url = f"http://127.0.0.1:{api_port}"
    web_url = f"http://127.0.0.1:{web_port}"
    token = secrets.token_urlsafe(32)
    web_pass = secrets.token_urlsafe(18)
    vault_key = base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")
    api_headers = {"Authorization": f"Bearer {token}"}

    tmp = Path(tempfile.mkdtemp(prefix="causivern-e2e-"))
    api_proc: subprocess.Popen[bytes] | None = None
    web_proc: subprocess.Popen[bytes] | None = None
    try:
        api_env = {
            **os.environ,
            "CAUSIVERN_WORKSPACE_TOKENS": json.dumps({"demo-ws": token}),
            "CAUSIVERN_DB_PATH": str(tmp / "mw.sqlite3"),
            "CAUSIVERN_QUOTA_DB_PATH": str(tmp / "quotas.sqlite3"),
            "CAUSIVERN_VAULT_KEY": vault_key,
            "CAUSIVERN_VAULT_PATH": str(tmp / "vault.json"),
            "CAUSIVERN_CHECKPOINT_DIR": str(tmp / "ckpts"),
        }
        api_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "causivern_api.multiworker:create_scoped_app_from_env",
                "--factory",
                "--app-dir",
                "apps/api",
                "--host",
                "127.0.0.1",
                "--port",
                str(api_port),
            ],
            cwd=str(ROOT),
            env=api_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_ready(f"{api_url}/health")

        # 1. API auth + ingestion + run
        assert httpx.get(f"{api_url}/incidents", timeout=5.0).status_code == 401
        inc = httpx.post(
            f"{api_url}/incidents",
            content=SAMPLE_BUNDLE.read_bytes(),
            headers=api_headers,
            timeout=10.0,
        )
        assert inc.status_code == 201, inc.text
        inc_id = inc.json()["id"]
        run = httpx.post(
            f"{api_url}/incidents/{inc_id}/runs",
            json={"idempotency_key": str(uuid4())},
            headers=api_headers,
            timeout=10.0,
        )
        assert run.status_code == 202, run.text
        run_id = run.json()["id"]
        assert list((tmp / "ckpts").glob("*.json"))

        # 2. Start production Next.js server against the live API
        web_env = {
            **os.environ,
            "CAUSIVERN_API_URL": api_url,
            "CAUSIVERN_API_TOKEN": token,
            "CAUSIVERN_WEB_ACCESS_TOKEN": web_pass,
            "CAUSIVERN_WEB_ORIGIN": web_url,
            "NEXT_TELEMETRY_DISABLED": "1",
        }
        web_proc = subprocess.Popen(
            [
                "pnpm",
                "--filter",
                "@causivern/web",
                "exec",
                "next",
                "start",
                "--hostname",
                "127.0.0.1",
                "--port",
                str(web_port),
            ],
            cwd=str(ROOT),
            env=web_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_ready(f"{web_url}/")

        # 3. Unauthenticated web access fails closed; authenticated renders live data
        assert httpx.get(f"{web_url}/", timeout=5.0).status_code == 401
        web_auth = ("reviewer", web_pass)
        home = httpx.get(f"{web_url}/", auth=web_auth, timeout=10.0)
        assert home.status_code == 200
        assert "Live API" in home.text
        assert token not in home.text
        assert vault_key not in home.text

        settings = httpx.get(f"{web_url}/settings", auth=web_auth, timeout=10.0)
        assert settings.status_code == 200
        assert "Model providers" in settings.text
        assert token not in settings.text
        assert vault_key not in settings.text

        # 4. Markdown export through web proxy
        md = httpx.get(
            f"{web_url}/api/runs/{run_id}/package.md?revision=1",
            auth=web_auth,
            timeout=10.0,
        )
        assert md.status_code == 200
        assert md.headers.get("x-content-type-options") == "nosniff"
        assert f"# Approval package for run {run_id}" in md.text

        # 5. Live feedback-guided rerun + stale 409 + approve through web proxy
        # 5. Cross-origin CSRF blocked; live feedback-guided rerun + stale 409 + approve
        csrf = httpx.post(
            f"{web_url}/api/runs/{run_id}/review",
            auth=web_auth,
            headers={"Origin": "https://evil.example"},
            json={
                "revision": 1,
                "idempotency_key": str(uuid4()),
                "decision": "approve",
            },
            timeout=10.0,
        )
        assert csrf.status_code == 403
        origin_headers = {"Origin": web_url}
        r1 = httpx.post(
            f"{web_url}/api/runs/{run_id}/review",
            auth=web_auth,
            headers=origin_headers,
            json={
                "revision": 1,
                "idempotency_key": str(uuid4()),
                "decision": "request_investigation",
                "feedback": "Please check 'OOMKilled' logs",
            },
            timeout=10.0,
        )
        assert r1.status_code == 201, r1.text

        stale = httpx.post(
            f"{web_url}/api/runs/{run_id}/review",
            auth=web_auth,
            headers=origin_headers,
            json={
                "revision": 1,
                "idempotency_key": str(uuid4()),
                "decision": "approve",
            },
            timeout=10.0,
        )
        assert stale.status_code == 409

        r2 = httpx.post(
            f"{web_url}/api/runs/{run_id}/review",
            auth=web_auth,
            headers=origin_headers,
            json={
                "revision": 2,
                "idempotency_key": str(uuid4()),
                "decision": "approve",
            },
            timeout=10.0,
        )
        assert r2.status_code == 201, r2.text

        trace2 = httpx.get(
            f"{api_url}/runs/{run_id}/trace?revision=2",
            headers=api_headers,
            timeout=10.0,
        ).json()
        assert any(
            "Feedback-guided read-only search" in e["summary"] for e in trace2["events"]
        )

        return {
            "ok": True,
            "api_url": api_url,
            "web_url": web_url,
            "incident_id": inc_id,
            "run_id": run_id,
            "feedback_search_verified": True,
            "stale_409_verified": True,
            "secret_leak_check": "clean",
        }
    finally:
        for proc in (web_proc, api_proc):
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    if os.environ.get("CAUSIVERN_E2E_LIVE") != "1":
        print("Set CAUSIVERN_E2E_LIVE=1 to run the live local full-stack smoke test.")
        return 0
    print(json.dumps(_verify(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
