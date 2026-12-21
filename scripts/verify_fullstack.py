"""Opt-in live full-stack smoke verifier: real FastAPI + real Next.js server (#22, #20).

Usage:
    CAUSIVERN_E2E_LIVE=1 uv run python scripts/verify_fullstack.py

Builds `apps/web` if `.next/BUILD_ID` is absent, starts multi-worker uvicorn
(scoped multiworker factory + temp SQLite DB + temp vault + checkpoints) and
the Next.js production server (`apps/web`) on free loopback ports, exercises:
  1. API /health (200) & unauthenticated 401 enforcement
  2. Incident ingestion + run start + checkpoint persistence + Markdown export
  3. Unauthenticated 401 on `/` and `/settings`; authenticated live SSR data
     with zero leakage of API token, vault key, or web Basic Auth password
  4. Cross-origin CSRF 403; live Next.js proxy review POST
     (request_investigation with feedback -> stale 409 -> approve)
  5. Revision 2 trace check for feedback-guided read-only search
Stops both process groups cleanly on exit and deletes temporary state.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = ROOT / "apps" / "web"
SAMPLE_BUNDLE = ROOT / "evaluations" / "dataset" / "scenarios" / "pipeline-oom.json"


def _check(condition: bool, message: str) -> None:
    """Explicit runtime assertion that is never stripped by `python -O`."""
    if not condition:
        raise RuntimeError(message)


def _reserve_port() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        sock.listen(128)
        return sock
    except BaseException:
        sock.close()
        raise


_NEXT_SERVER = """
const next = require('next');
const http = require('node:http');
const fd = Number(process.argv[1]);
const port = Number(process.argv[2]);
const app = next({dev: false, hostname: '127.0.0.1', port});
app.prepare().then(() => {
  http.createServer(app.getRequestHandler()).listen({fd});
}).catch(() => process.exit(1));
"""


def _tail(path: Path, max_chars: int = 2000) -> str:
    if not path.exists():
        return "(no log output)"
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    return text[-max_chars:] if text else "(empty log)"


def _wait_ready(
    client: httpx.Client,
    url: str,
    *,
    proc: subprocess.Popen[bytes],
    log_path: Path,
    expected_statuses: set[int],
    timeout_s: float = 25.0,
) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(
                f"Service exited early (code {proc.returncode}) for {url}:\n{_tail(log_path)}"
            )
        try:
            res = client.get(url, timeout=2.0)
            if res.status_code in expected_statuses:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise TimeoutError(f"Service did not become ready: {url}\n{_tail(log_path)}")


def _stop_group(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None:
        return
    try:
        pgid = os.getpgid(proc.pid)
    except ProcessLookupError:
        return
    try:
        if proc.poll() is None:
            os.killpg(pgid, signal.SIGTERM)
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=5)
    except ProcessLookupError:
        pass


def _ensure_web_build(pnpm_bin: str) -> None:
    if (WEB_DIR / ".next" / "BUILD_ID").exists():
        return
    # Static executable & argument list (no shell interpolation).
    # Executable comes from the local operator PATH; arguments are literals.
    result = subprocess.run(  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
        ["pnpm", "--filter", "@causivern/web", "build"],
        executable=pnpm_bin,
        cwd=str(ROOT),
        env={**os.environ, "NEXT_TELEMETRY_DISABLED": "1"},
        check=False,
    )
    _check(result.returncode == 0, "Failed to build @causivern/web production bundle")


def _verify() -> dict[str, object]:
    pnpm_bin = shutil.which("pnpm")
    if pnpm_bin is None:
        raise RuntimeError("pnpm executable not found on PATH")
    _ensure_web_build(pnpm_bin)

    node_bin = shutil.which("node")
    if node_bin is None:
        raise RuntimeError("node executable not found on PATH")
    api_socket = _reserve_port()
    web_socket = _reserve_port()
    api_port = int(api_socket.getsockname()[1])
    web_port = int(web_socket.getsockname()[1])
    api_url = f"http://127.0.0.1:{api_port}"
    web_url = f"http://127.0.0.1:{web_port}"
    token = secrets.token_urlsafe(32)
    web_pass = secrets.token_urlsafe(18)
    vault_key = base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")
    api_headers = {"Authorization": f"Bearer {token}"}

    tmp = Path(tempfile.mkdtemp(prefix="causivern-e2e-"))
    api_log = tmp / "api.log"
    web_log = tmp / "web.log"
    api_proc: subprocess.Popen[bytes] | None = None
    web_proc: subprocess.Popen[bytes] | None = None

    try:
        api_env = dict(os.environ)
        # Strip inherited policy/principal overrides that could block clean startup.
        for key in ("CAUSIVERN_POOL_POLICY_FILE", "CAUSIVERN_PRINCIPALS"):
            api_env.pop(key, None)
        api_env.update(
            {
                "CAUSIVERN_WORKSPACE_TOKENS": json.dumps({"demo-ws": token}),
                "CAUSIVERN_DB_PATH": str(tmp / "mw.sqlite3"),
                "CAUSIVERN_QUOTA_DB_PATH": str(tmp / "quotas.sqlite3"),
                "CAUSIVERN_VAULT_KEY": vault_key,
                "CAUSIVERN_VAULT_PATH": str(tmp / "vault.json"),
                "CAUSIVERN_CHECKPOINT_DIR": str(tmp / "ckpts"),
            }
        )
        with api_log.open("wb") as api_fh:
            # All arguments are internal constants or generated loopback ports; shell=False.
            api_proc = subprocess.Popen(  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
                [
                    "python",
                    "-m",
                    "uvicorn",
                    "causivern_api.multiworker:create_scoped_app_from_env",
                    "--factory",
                    "--app-dir",
                    "apps/api",
                    "--fd",
                    str(api_socket.fileno()),
                    "--workers",
                    "2",
                ],
                executable=sys.executable,
                cwd=str(ROOT),
                env=api_env,
                stdout=api_fh,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                pass_fds=(api_socket.fileno(),),
            )
        api_socket.close()

        with httpx.Client(trust_env=False) as client:
            _wait_ready(
                client,
                f"{api_url}/health",
                proc=api_proc,
                log_path=api_log,
                expected_statuses={200},
            )
            health = client.get(f"{api_url}/health", timeout=5.0)
            _check(
                health.status_code == 200, f"API /health returned {health.status_code}"
            )
            _check(
                health.json().get("status") == "ok",
                f"Unexpected /health payload: {health.text}",
            )

            # 1. API auth + ingestion + run
            _check(
                client.get(f"{api_url}/incidents", timeout=5.0).status_code == 401,
                "Unauthenticated /incidents did not return 401",
            )
            inc = client.post(
                f"{api_url}/incidents",
                content=SAMPLE_BUNDLE.read_bytes(),
                headers=api_headers,
                timeout=10.0,
            )
            _check(inc.status_code == 201, f"Incident ingest failed: {inc.text}")
            inc_id = str(inc.json()["id"])

            run = client.post(
                f"{api_url}/incidents/{inc_id}/runs",
                json={"idempotency_key": str(uuid4())},
                headers=api_headers,
                timeout=10.0,
            )
            _check(run.status_code == 202, f"Run start failed: {run.text}")
            run_id = str(run.json()["id"])
            _check(
                bool(list((tmp / "ckpts").glob("*.json"))),
                "Expected checkpoint files after run start",
            )

            # 2. Start production Next.js server against the live multi-worker API
            web_env = {
                **os.environ,
                "CAUSIVERN_API_URL": api_url,
                "CAUSIVERN_API_TOKEN": token,
                "CAUSIVERN_WEB_ACCESS_TOKEN": web_pass,
                "CAUSIVERN_WEB_ORIGIN": web_url,
                "NEXT_TELEMETRY_DISABLED": "1",
            }
            with web_log.open("wb") as web_fh:
                # Static executable & argument list (no shell interpolation).
                web_proc = subprocess.Popen(  # nosemgrep: python.lang.security.audit.dangerous-subprocess-use-audit
                    [
                        "node",
                        "-e",
                        _NEXT_SERVER,
                        str(web_socket.fileno()),
                        str(web_port),
                    ],
                    executable=node_bin,
                    cwd=str(WEB_DIR),
                    env=web_env,
                    stdout=web_fh,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                    pass_fds=(web_socket.fileno(),),
                )
            web_socket.close()
            _wait_ready(
                client,
                f"{web_url}/",
                proc=web_proc,
                log_path=web_log,
                expected_statuses={401},
            )

            # 3. Unauthenticated web access fails closed; authenticated renders live data
            _check(
                client.get(f"{web_url}/", timeout=5.0).status_code == 401,
                "Unauthenticated / did not return 401",
            )
            _check(
                client.get(f"{web_url}/settings", timeout=5.0).status_code == 401,
                "Unauthenticated /settings did not return 401",
            )
            web_auth = ("reviewer", web_pass)
            home = client.get(f"{web_url}/", auth=web_auth, timeout=10.0)
            _check(
                home.status_code == 200, f"Authenticated / returned {home.status_code}"
            )
            _check(
                "Live API (read-only sources)" in home.text,
                "Home SSR did not report live API mode",
            )
            _check(
                inc_id in home.text or run_id in home.text,
                "Home SSR did not render live incident/run data from the API",
            )
            for secret_name, secret_val in (
                ("API token", token),
                ("vault key", vault_key),
                ("web password", web_pass),
            ):
                _check(secret_val not in home.text, f"Home SSR leaked {secret_name}")

            settings = client.get(f"{web_url}/settings", auth=web_auth, timeout=10.0)
            _check(
                settings.status_code == 200,
                f"Authenticated /settings returned {settings.status_code}",
            )
            _check(
                "Live API (server-side vault)" in settings.text
                and "Not configured" in settings.text,
                "Settings SSR did not render live provider state from the API",
            )
            for secret_name, secret_val in (
                ("API token", token),
                ("vault key", vault_key),
                ("web password", web_pass),
            ):
                _check(
                    secret_val not in settings.text,
                    f"Settings SSR leaked {secret_name}",
                )

            # 4. Markdown export through web proxy
            md = client.get(
                f"{web_url}/api/runs/{run_id}/package.md?revision=1",
                auth=web_auth,
                timeout=10.0,
            )
            _check(md.status_code == 200, f"Markdown export returned {md.status_code}")
            _check(
                md.headers.get("x-content-type-options") == "nosniff",
                "Markdown export missing X-Content-Type-Options: nosniff",
            )
            _check(
                f"# Approval package for run {run_id}" in md.text,
                "Markdown export missing expected package header",
            )

            # 5. Cross-origin CSRF blocked; live feedback-guided rerun + stale 409 + approve
            csrf = client.post(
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
            _check(csrf.status_code == 403, f"CSRF test returned {csrf.status_code}")
            origin_headers = {"Origin": web_url}
            r1 = client.post(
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
            _check(r1.status_code == 201, f"Review rerun failed: {r1.text}")

            stale = client.post(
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
            _check(
                stale.status_code == 409, f"Stale review returned {stale.status_code}"
            )

            r2 = client.post(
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
            _check(r2.status_code == 201, f"Approval failed: {r2.text}")

            trace2_res = client.get(
                f"{api_url}/runs/{run_id}/trace?revision=2",
                headers=api_headers,
                timeout=10.0,
            )
            _check(
                trace2_res.status_code == 200,
                f"Trace rev 2 returned {trace2_res.status_code}",
            )
            trace2 = trace2_res.json()
            _check(
                any(
                    "Feedback-guided read-only search" in e["summary"]
                    for e in trace2["events"]
                ),
                "Revision 2 trace missing feedback-guided read-only search event",
            )

            return {
                "ok": True,
                "api_url": api_url,
                "web_url": web_url,
                "workers": 2,
                "incident_id": inc_id,
                "run_id": run_id,
                "feedback_search_verified": True,
                "stale_409_verified": True,
                "secret_leak_check": "clean",
            }
    finally:
        api_socket.close()
        web_socket.close()
        _stop_group(web_proc)
        _stop_group(api_proc)
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    if os.environ.get("CAUSIVERN_E2E_LIVE") != "1":
        print("Set CAUSIVERN_E2E_LIVE=1 to run the live local full-stack smoke test.")
        return 0
    print(json.dumps(_verify(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
