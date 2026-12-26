"""A small synthetic parcel pipeline that can really fail on demand.

The platform uses only the standard library and SQLite. Its exported evidence
folder holds logs, run history, metrics, configuration, SQL code, changes and
alerts; runtime control state stays outside that folder so the investigator
only ever reads the exported files. Choices are deliberately descriptive to an
operator but never written to the export.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from difflib import unified_diff
from pathlib import Path
from typing import Any

DEFAULT_ROOT = Path("data/demo-platform")
_GUARDS = "guards"
FAULTS = (
    "renamed-field",
    "wrong-join",
    "expired-credential",
    "memory-limit",
    "planned-maintenance",
)
Clock = Callable[[], datetime]

_RUNTIME_ENTRIES = (
    "control.json",
    "inbox",
    "platform.sqlite3",
    "platform.sqlite3-wal",
    "platform.sqlite3-shm",
    "export",
    "incident.zip",
    "report",
)
_SHIPMENTS = 400
_FRESHNESS_TARGET_MINUTES = 180
_REQUIRED_FIELDS = (
    "event_id",
    "shipment_id",
    "event_type",
    "origin",
    "destination",
    "weight_kg",
    "event_time",
)
_ROUTES = (
    ("MAA", "BLR"),
    ("BLR", "HYD"),
    ("DEL", "AMD"),
    ("PNQ", "BOM"),
    ("CCU", "DEL"),
)
_EVENT_TYPES = ("picked_up", "in_transit", "delivered")

HEALTHY_SQL = """-- Publish one row per shipment using its earliest event.
CREATE TABLE daily_shipments AS
WITH first_seen AS (
    SELECT shipment_id, MIN(event_time) AS event_time
    FROM shipment_events
    GROUP BY shipment_id
)
SELECT
    e.event_time,
    substr(e.event_time, 1, 10) AS shipment_date,
    e.shipment_id,
    e.origin,
    e.destination,
    e.weight_kg,
    e.event_type
FROM shipment_events AS e
JOIN first_seen AS f
  ON f.shipment_id = e.shipment_id
 AND f.event_time = e.event_time;
"""

WRONG_JOIN_SQL = """-- Publish one row per shipment using its earliest event.
CREATE TABLE daily_shipments AS
WITH first_seen AS (
    SELECT shipment_id, MIN(event_time) AS event_time
    FROM shipment_events
    GROUP BY shipment_id
)
SELECT
    e.event_time,
    substr(e.event_time, 1, 10) AS shipment_date,
    e.shipment_id,
    e.origin,
    e.destination,
    e.weight_kg,
    e.event_type
FROM shipment_events AS e
JOIN first_seen AS f
  ON f.shipment_id = e.shipment_id;
"""

_SCHEMA = """
CREATE TABLE IF NOT EXISTS shipment_events (
    event_id TEXT PRIMARY KEY,
    shipment_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    origin TEXT NOT NULL,
    destination TEXT NOT NULL,
    weight_kg REAL NOT NULL,
    event_time TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS published_daily (
    event_time TEXT,
    shipment_date TEXT,
    shipment_id TEXT,
    origin TEXT,
    destination TEXT,
    weight_kg REAL,
    event_type TEXT
);
"""


class PlatformError(RuntimeError):
    """The demo platform was used in an invalid state."""


class MemoryLimitExceeded(RuntimeError):
    """A real load exceeded the configured task memory ceiling."""


class _CredentialExpired(RuntimeError):
    pass


@dataclass(frozen=True)
class PipelineRun:
    status: str
    check_passed: bool
    alert_written: bool
    failed_stage: str | None
    metrics: dict[str, Any]
    blocked_by: tuple[str, ...] = ()


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _iso(value: datetime) -> str:
    return (
        value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    )


def _parse_iso(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8", newline="\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_json(path: Path, value: Any) -> None:
    _write_text(path, json.dumps(value, indent=2) + "\n")


def _export_dir(root: Path) -> Path:
    return root / "export"


def export_dir(root: Path = DEFAULT_ROOT) -> Path:
    """Return the evidence folder that is packed for investigation."""
    return _export_dir(Path(root))


def _remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def _clear_runtime(root: Path, *, keep_guards: bool = False) -> None:
    if root.is_symlink() or (root.exists() and not root.is_dir()):
        raise PlatformError(f"runtime path is not a directory: {root}")
    root.mkdir(parents=True, exist_ok=True)
    for name in _RUNTIME_ENTRIES:
        entry = root / name
        if entry.is_symlink() or entry.exists():
            _remove(entry)
    guards = root / _GUARDS
    if guards.is_dir() and not keep_guards:
        _remove(guards)


def _seed_events(now: datetime) -> str:
    events: list[dict[str, Any]] = []
    for index in range(_SHIPMENTS):
        shipment_id = f"SHP-{1000 + index}"
        origin, destination = _ROUTES[index % len(_ROUTES)]
        weight = round(0.8 + (index % 17) * 0.35, 2)
        first = now - timedelta(
            minutes=90 + (index % 60),
            seconds=index % 60,
        )
        for offset, event_type in enumerate(_EVENT_TYPES):
            events.append(
                {
                    "event_id": f"evt-{1000 + index}-{offset + 1}",
                    "shipment_id": shipment_id,
                    "event_type": event_type,
                    "origin": origin,
                    "destination": destination,
                    "weight_kg": weight,
                    "event_time": _iso(first + timedelta(minutes=20 * offset)),
                }
            )
    events.sort(key=lambda item: (str(item["event_time"]), str(item["event_id"])))
    return "".join(json.dumps(item, separators=(",", ":")) + "\n" for item in events)


def _healthy_config(now: datetime) -> dict[str, Any]:
    return {
        "service": "parcel-daily",
        "environment": "synthetic-demo",
        "deployed_at": _iso(now),
        "source": {
            "events_file": "inbox/shipment_events.jsonl",
            "required_fields": list(_REQUIRED_FIELDS),
        },
        "transform": {
            "sql_file": "code/parcel-daily.sql",
            "output_table": "daily_shipments",
        },
        "resources": {"task": "shipments-loader", "memory_limit_mb": 64},
        "credentials": {
            "name": "warehouse-writer",
            "key_expires": (now.date() + timedelta(days=30)).isoformat(),
        },
        "freshness_target_minutes": _FRESHNESS_TARGET_MINUTES,
        "expected_shipments": _SHIPMENTS,
    }


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _diff(before: str, after: str, name: str) -> str:
    return "\n".join(
        unified_diff(
            before.splitlines(),
            after.splitlines(),
            f"a/{name}",
            f"b/{name}",
            "",
            "",
            3,
            "",
        )
    )


def _append_change(
    path: Path, now: datetime, component: str, summary: str, diff: str | None = None
) -> None:
    document = _read_json(path)
    changes = document["changes"]
    changes.append(
        {
            "id": f"chg-{len(changes) + 1:03d}",
            "timestamp": _iso(now),
            "component": component,
            "summary": summary,
        }
        | ({"diff": diff} if diff else {})
    )
    _write_json(path, document)


def install_guard(package: Path, root: Path = DEFAULT_ROOT) -> str:
    """A person installs the guard from an approval package. Returns its title."""
    # Imported lazily: the platform itself runs without the agent.
    from causivern_contracts.models import ApprovalPackage

    try:
        guard = ApprovalPackage.model_validate_json(package.read_bytes()).guard
    except ValueError:
        raise PlatformError(f"{package} is not an approval package") from None
    if guard is None:
        raise PlatformError("this approval package has no guard to install")
    text = guard.model_dump_json(indent=2) + "\n"
    name = hashlib.sha256(text.encode()).hexdigest()[:12]
    (Path(root) / _GUARDS).mkdir(parents=True, exist_ok=True)
    _write_text(Path(root) / _GUARDS / f"{name}.json", text)
    return guard.title


def _blocked_by(root: Path, export: Path, now: datetime) -> list[str]:
    """Check the code and settings against every installed guard, without any model."""
    saved = sorted((root / _GUARDS).glob("*.json"))
    if not saved:
        return []
    from causivern_agent.guard import run_rule, watches
    from causivern_contracts.models import Guard

    files = [
        *sorted((export / "code").iterdir()),
        *sorted((export / "config").iterdir()),
    ]
    blocked = []
    for path in saved:
        guard = Guard.model_validate_json(path.read_bytes())
        for file in files:
            text = file.read_text(encoding="utf-8")
            name = file.relative_to(export).as_posix()
            if watches(guard.rule, name, text) and (
                run_rule(guard.rule, text, today=now.date()) == "blocked"
            ):
                blocked.append(f"{name}: {guard.title}")
    return blocked


def reset(
    root: Path = DEFAULT_ROOT, *, clock: Clock = _utc_now, keep_guards: bool = False
) -> Path:
    """Create a clean synthetic platform and its initial exportable settings."""
    root = Path(root)
    _clear_runtime(root, keep_guards=keep_guards)
    now = _utc(clock())
    export = _export_dir(root)
    for relative in (
        "logs",
        "runs",
        "metrics",
        "config",
        "code",
        "changes",
        "alerts",
    ):
        (export / relative).mkdir(parents=True, exist_ok=True)
    (root / "inbox").mkdir(parents=True, exist_ok=True)
    _write_json(root / "control.json", {"choice": None})
    _write_text(root / "inbox" / "shipment_events.jsonl", _seed_events(now))
    _write_json(export / "config" / "config.json", _healthy_config(now))
    _write_text(export / "code" / "parcel-daily.sql", HEALTHY_SQL)
    _write_json(
        export / "changes" / "changes.json",
        {
            "changes": [
                {
                    "id": "chg-001",
                    "timestamp": _iso(now),
                    "component": "parcel-daily",
                    "summary": "created daily shipment tables for parcel operations",
                }
            ]
        },
    )
    return root


def break_platform(
    choice: str,
    root: Path = DEFAULT_ROOT,
    *,
    clock: Clock = _utc_now,
) -> Path:
    """Reset and apply one of the five documented choices. Installed guards stay."""
    if choice not in FAULTS:
        raise PlatformError(f"unknown change choice: {choice}")
    reset(root, clock=clock, keep_guards=True)
    root = Path(root)
    now = _utc(clock())
    export = _export_dir(root)
    config_path = export / "config" / "config.json"
    changes_path = export / "changes" / "changes.json"
    inbox = root / "inbox" / "shipment_events.jsonl"
    if choice == "renamed-field":
        renamed: list[str] = []
        for line in inbox.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            item["shipment_ref"] = item.pop("shipment_id")
            renamed.append(json.dumps(item, separators=(",", ":")))
        _write_text(inbox, "\n".join(renamed) + "\n")
        _append_change(
            changes_path,
            now,
            "shipments-loader",
            "shipment feed v2 now sends shipment_ref instead of shipment_id",
        )
    elif choice == "wrong-join":
        _write_text(export / "code" / "parcel-daily.sql", WRONG_JOIN_SQL)
        _append_change(
            changes_path,
            now,
            "parcel-daily",
            "changed the first_seen JOIN in parcel-daily.sql from shipment_id and event_time to shipment_id",
            _diff(HEALTHY_SQL, WRONG_JOIN_SQL, "code/parcel-daily.sql"),
        )
    elif choice == "expired-credential":
        config = _read_json(config_path)
        config["credentials"]["key_expires"] = (
            now.date() - timedelta(days=1)
        ).isoformat()
        config["deployed_at"] = _iso(now)
        _write_json(config_path, config)
        _append_change(
            changes_path,
            now,
            "parcel-publish",
            "warehouse-writer credential passed its expiry date",
        )
    elif choice == "memory-limit":
        config = _read_json(config_path)
        healthy = config_path.read_text(encoding="utf-8")
        config["resources"]["memory_limit_mb"] = 0.1
        config["deployed_at"] = _iso(now)
        _write_json(config_path, config)
        _append_change(
            changes_path,
            now,
            "shipments-loader",
            "lowered task memory ceiling for shipments-loader to 0.1 MB",
            _diff(
                healthy, config_path.read_text(encoding="utf-8"), "config/config.json"
            ),
        )
    elif choice == "planned-maintenance":
        _write_text(inbox, "")
        _append_change(
            changes_path,
            now,
            "parcel-daily",
            "scheduled maintenance window "
            f"{_iso(now - timedelta(hours=1))} to {_iso(now + timedelta(hours=1))}: "
            "shipment feed paused for warehouse upgrade, an empty daily table is expected",
        )
    _write_json(root / "control.json", {"choice": choice})
    return root


def _log(export: Path, component: str, now: datetime, message: str) -> None:
    path = export / "logs" / f"{component}.log"
    path.parent.mkdir(parents=True, exist_ok=True)
    level = "ERROR" if " failed" in message else "INFO"
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(f"{_iso(now)} {level:<5} {message}\n")


def _row_bytes(row: dict[str, Any]) -> int:
    """Bytes retained by one loaded row, without touching global profiling."""
    return sys.getsizeof(row) + sum(sys.getsizeof(value) for value in row.values())


def _load_events(
    path: Path, limit_mb: float, required: tuple[str, ...]
) -> list[dict[str, Any]]:
    limit_bytes = limit_mb * 1024 * 1024
    rows: list[dict[str, Any]] = []
    retained = 0
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except ValueError:
                raise ValueError("malformed shipment event record") from None
            if not isinstance(item, dict):
                raise TypeError("shipment event record is not an object")
            for field in required:
                if field not in item:
                    raise KeyError(field)
            row = {field: item[field] for field in required}
            rows.append(row)
            retained += _row_bytes(row)
            if retained > limit_bytes:
                raise MemoryLimitExceeded(
                    f"out of memory; load working set exceeded {limit_mb:g} MB"
                )
    return rows


def _table_metrics(
    db: sqlite3.Connection,
    now: datetime,
    target_minutes: int,
    expected_shipments: int,
) -> dict[str, Any]:
    expected = expected_shipments
    rows, unique, latest = db.execute(
        "SELECT COUNT(*), COUNT(DISTINCT shipment_id), MAX(event_time) FROM published_daily"
    ).fetchone()
    rows = int(rows)
    unique = int(unique)
    freshness_minutes: float | None = None
    if latest:
        age = (now - _parse_iso(str(latest))).total_seconds() / 60
        freshness_minutes = round(max(0.0, age), 1)
    freshness_ok = freshness_minutes is not None and freshness_minutes <= target_minutes
    completeness_ok = expected > 0 and rows == expected and unique == expected
    return {
        "component": "parcel-daily",
        "timestamp": _iso(now),
        "expected_shipments": expected,
        "published_rows": rows,
        "published_shipments": unique,
        "freshness_minutes": freshness_minutes,
        "freshness_target_minutes": target_minutes,
        "freshness_passed": freshness_ok,
        "completeness_passed": completeness_ok,
        "check_passed": freshness_ok and completeness_ok,
    }


def _append_run(
    export: Path,
    now: datetime,
    status: str,
    failed_stage: str | None,
    check_passed: bool,
) -> None:
    path = export / "runs" / "history.json"
    if path.exists():
        document = _read_json(path)
    else:
        document = {"runs": []}
    runs = document["runs"]
    runs.append(
        {
            "run_id": f"run-{len(runs) + 1:03d}",
            "pipeline": "parcel-daily",
            "status": status,
            "started_at": _iso(now),
            "finished_at": _iso(now),
            "failed_stage": failed_stage,
            "check_passed": check_passed,
        }
    )
    _write_json(path, document)


def _alert(now: datetime) -> dict[str, Any]:
    return {
        "title": "parcel-daily freshness and completeness check failed",
        "component": "parcel-daily",
        "message": "daily shipment table did not meet its freshness and completeness target",
        "fired_at": _iso(now),
        "severity": "high",
    }


def run_pipeline(root: Path = DEFAULT_ROOT, *, clock: Clock = _utc_now) -> PipelineRun:
    """Run the pipeline for real against SQLite and write its exported evidence."""
    root = Path(root)
    export = _export_dir(root)
    config_path = export / "config" / "config.json"
    if not config_path.is_file():
        raise PlatformError("platform is not initialized; run reset first")
    now = _utc(clock())
    # Before anything is loaded or cleared, so the last published table stays as it was.
    if blocked := _blocked_by(root, export, now):
        for reason in blocked:
            _log(export, "guards", now, f"run stopped by a guard, {reason}")
        return PipelineRun(
            status="BLOCKED",
            check_passed=False,
            alert_written=False,
            failed_stage=None,
            metrics={},
            blocked_by=tuple(blocked),
        )
    config = _read_json(config_path)
    alerts_dir = export / "alerts"
    if alerts_dir.exists():
        for old_alert in alerts_dir.iterdir():
            if old_alert.is_file() or old_alert.is_symlink():
                old_alert.unlink()
    db_path = root / "platform.sqlite3"
    failed_stage: str | None = None
    metrics: dict[str, Any]
    db = sqlite3.connect(db_path)
    try:
        db.executescript(_SCHEMA)
        db.execute("DELETE FROM shipment_events")
        db.execute("DELETE FROM published_daily")
        db.execute("DROP TABLE IF EXISTS daily_shipments")
        db.commit()
        inbox = root / "inbox" / "shipment_events.jsonl"
        received = 0
        if inbox.exists():
            with inbox.open("r", encoding="utf-8") as handle:
                received = sum(1 for line in handle if line.strip())
        _log(export, "shipments-loader", now, f"received {received} shipment event(s)")
        rows: list[dict[str, Any]] | None = None
        try:
            rows = _load_events(
                inbox,
                float(config["resources"]["memory_limit_mb"]),
                tuple(str(field) for field in config["source"]["required_fields"]),
            )
        except MemoryLimitExceeded as exc:
            failed_stage = "load_shipments"
            _log(
                export,
                "shipments-loader",
                now,
                f"load_shipments failed: exited 137 ({exc})",
            )
        except KeyError as exc:
            failed_stage = "load_shipments"
            _log(
                export,
                "shipments-loader",
                now,
                f"load_shipments failed: KeyError: {exc} is missing from a received event",
            )
        except (OSError, ValueError, TypeError) as exc:
            failed_stage = "load_shipments"
            _log(
                export,
                "shipments-loader",
                now,
                f"load_shipments failed: {type(exc).__name__}: {exc}",
            )
        if rows is not None:
            try:
                records = [
                    (
                        str(row["event_id"]),
                        str(row["shipment_id"]),
                        str(row["event_type"]),
                        str(row["origin"]),
                        str(row["destination"]),
                        float(row["weight_kg"]),
                        str(row["event_time"]),
                    )
                    for row in rows
                ]
                db.executemany(
                    """INSERT INTO shipment_events
                       (event_id, shipment_id, event_type, origin, destination,
                        weight_kg, event_time)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    records,
                )
                db.commit()
            except (KeyError, TypeError, ValueError, sqlite3.Error) as exc:
                failed_stage = "load_shipments"
                db.rollback()
                _log(
                    export,
                    "shipments-loader",
                    now,
                    f"load_shipments failed: {type(exc).__name__}: {exc}",
                )
            else:
                _log(
                    export,
                    "shipments-loader",
                    now,
                    f"loaded {len(rows)} rows into shipment_events",
                )
                try:
                    sql = (export / "code" / "parcel-daily.sql").read_text(
                        encoding="utf-8"
                    )
                    db.executescript("DROP TABLE IF EXISTS daily_shipments;\n" + sql)
                    transformed = int(
                        db.execute("SELECT COUNT(*) FROM daily_shipments").fetchone()[0]
                    )
                    _log(
                        export,
                        "parcel-daily",
                        now,
                        f"transformed daily_shipments: {transformed} rows",
                    )
                except (OSError, sqlite3.Error) as exc:
                    failed_stage = "transform_shipments"
                    _log(
                        export,
                        "parcel-daily",
                        now,
                        f"transform_shipments failed: {exc}",
                    )
                else:
                    try:
                        expires = date.fromisoformat(
                            str(config["credentials"]["key_expires"])
                        )
                        if expires < now.date():
                            raise _CredentialExpired(
                                "401 Unauthorized: token expired (invalid_grant)"
                            )
                        db.execute("DELETE FROM published_daily")
                        db.execute(
                            """INSERT INTO published_daily
                               (event_time, shipment_date, shipment_id, origin,
                                destination, weight_kg, event_type)
                               SELECT event_time, shipment_date, shipment_id, origin,
                                      destination, weight_kg, event_type
                               FROM daily_shipments"""
                        )
                        db.commit()
                        published = int(
                            db.execute(
                                "SELECT COUNT(*) FROM published_daily"
                            ).fetchone()[0]
                        )
                        _log(
                            export,
                            "parcel-publish",
                            now,
                            f"published {published} rows to published_daily",
                        )
                    except _CredentialExpired as exc:
                        failed_stage = "publish_daily"
                        _log(
                            export,
                            "parcel-publish",
                            now,
                            f"publish_daily failed: {exc}",
                        )
                    except sqlite3.Error as exc:
                        failed_stage = "publish_daily"
                        _log(
                            export,
                            "parcel-publish",
                            now,
                            f"publish_daily failed: database error: {exc}",
                        )
        _metrics = _table_metrics(
            db,
            now,
            int(config["freshness_target_minutes"]),
            int(config["expected_shipments"]),
        )
        metrics = _metrics
    finally:
        db.close()
    check_passed = bool(metrics["check_passed"])
    alert_written = False
    if not check_passed:
        _write_json(alerts_dir / "parcel-daily-alert.json", _alert(now))
        alert_written = True
        _log(
            export,
            "parcel-daily",
            now,
            "check failed: published_rows="
            f"{metrics['published_rows']}, expected_shipments={metrics['expected_shipments']}, "
            f"freshness_minutes={metrics['freshness_minutes']}",
        )
    else:
        _log(
            export,
            "parcel-daily",
            now,
            f"check passed: published_rows={metrics['published_rows']}, "
            f"freshness_minutes={metrics['freshness_minutes']}",
        )
    _write_json(export / "metrics" / "parcel-daily.json", metrics)
    status = "SUCCESS" if failed_stage is None and check_passed else "FAILED"
    _append_run(export, now, status, failed_stage, check_passed)
    return PipelineRun(
        status=status,
        check_passed=check_passed,
        alert_written=alert_written,
        failed_stage=failed_stage,
        metrics=metrics,
    )
