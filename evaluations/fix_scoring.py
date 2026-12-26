"""Evaluator-only scoring for proposed fixes (#118).

Expected fixes live in a separate file from the unseen incident labels and are
read only by evaluation code. Product code under ``apps/`` and ``packages/``
must never refer to them.

The scorer reports right action, right target, whether the required change is
described, the deterministic patch-check result (when present), changed-line
count, and presence of justification, risks, validation and rollback. False
alarms are scored separately: the expected answer is no proposed patch.
"""

from __future__ import annotations

import json
import re
import statistics
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from causivern_agent.patch_check import is_diff, without_headers

ACTIONS = frozenset(
    {
        "code",
        "configuration",
        "infrastructure",
        "permission",
        "data",
        "wait",
        "escalate",
    }
)
PATCH_CHECK_STATUSES = ("supported", "unsupported", "not_checked", "missing")
RATINGS = ("would fix it", "partly", "would not")
INCIDENT_CRITERIA = (
    "right_action",
    "right_target",
    "right_change",
    "patch_check_ok",
    "has_justification",
    "has_risks",
    "has_validation",
    "has_rollback",
)
EXPECTED_FIX_KEYS = (
    "no_patch",
    "allowed_actions",
    "accepted_targets",
    "must_change",
)


def _nonblank_strings(
    value: Any, label: str, *, allow_empty: bool = False
) -> list[str]:
    if not isinstance(value, list) or not all(
        isinstance(item, str) and item.strip() for item in value
    ):
        raise ValueError(f"{label} must be a list of non-blank strings")
    if not allow_empty and not value:
        raise ValueError(f"{label} must not be empty")
    return [item.strip() for item in value]


def validate_expected_fixes(
    payload: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    """Validate and normalize the evaluator-only expected-fix file."""
    if not isinstance(payload, Mapping) or "cases" not in payload:
        raise ValueError("expected-fix file requires a cases mapping")
    if "schema_version" in payload and payload["schema_version"] != 1:
        raise ValueError("expected-fix schema_version must be 1")
    raw_cases = payload["cases"]
    if not isinstance(raw_cases, Mapping) or not raw_cases:
        raise ValueError("expected-fix cases must be a non-empty mapping")
    expected: dict[str, dict[str, Any]] = {}
    for case_id, entry in raw_cases.items():
        if not isinstance(case_id, str) or not case_id.strip():
            raise ValueError("expected-fix case ids must be non-blank strings")
        if not isinstance(entry, Mapping):
            raise TypeError(f"expected fix {case_id} must be an object")
        missing = [key for key in EXPECTED_FIX_KEYS if key not in entry]
        if missing:
            raise ValueError(f"expected fix {case_id} is missing keys: {missing}")
        if type(entry["no_patch"]) is not bool:
            raise ValueError(f"expected fix {case_id}: no_patch must be a boolean")
        no_patch = entry["no_patch"]
        actions = _nonblank_strings(
            entry["allowed_actions"],
            f"expected fix {case_id}: allowed_actions",
            allow_empty=no_patch,
        )
        targets = _nonblank_strings(
            entry["accepted_targets"],
            f"expected fix {case_id}: accepted_targets",
            allow_empty=no_patch,
        )
        raw_groups = entry["must_change"]
        if not isinstance(raw_groups, list):
            raise TypeError(
                f"expected fix {case_id}: must_change must be a list of alternatives"
            )
        groups: list[list[str]] = []
        for index, group in enumerate(raw_groups):
            groups.append(
                _nonblank_strings(
                    group,
                    f"expected fix {case_id}: must_change[{index}]",
                )
            )
        if no_patch:
            if actions or targets or groups:
                raise ValueError(
                    f"expected fix {case_id}: a no-patch expectation cannot list a fix"
                )
        else:
            if not actions or not targets or not groups:
                raise ValueError(
                    f"expected fix {case_id}: incidents need allowed actions, "
                    "accepted targets and must-change groups"
                )
            unknown = sorted(set(actions) - ACTIONS)
            if unknown:
                raise ValueError(f"expected fix {case_id}: unknown actions: {unknown}")
        if case_id != case_id.strip():
            raise ValueError(f"expected-fix case id has outer spaces: {case_id!r}")
        expected[case_id] = {
            "no_patch": no_patch,
            "allowed_actions": actions,
            "accepted_targets": targets,
            "must_change": groups,
        }
    return expected


def load_expected_fixes(path: Path) -> dict[str, dict[str, Any]]:
    return validate_expected_fixes(json.loads(path.read_text(encoding="utf-8")))


def validate_ratings(
    payload: Mapping[str, Any] | None,
    expected: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Validate human fix ratings with a one-line reason each."""
    if payload is None:
        return {"rater": None, "run": None, "ratings": {}}
    if not isinstance(payload, Mapping):
        raise TypeError("ratings file must be an object")
    rater = payload.get("rater")
    if rater is not None and (not isinstance(rater, str) or not rater.strip()):
        raise ValueError("ratings rater must be a non-blank string or null")
    run = payload.get("run")
    if run is not None and (not isinstance(run, str) or not run.strip()):
        raise ValueError("ratings run must name a results file or be null")
    raw_ratings = payload.get("ratings", {})
    if not isinstance(raw_ratings, Mapping):
        raise TypeError("ratings.ratings must be a mapping")
    ratings: dict[str, dict[str, str]] = {}
    for case_id, entry in raw_ratings.items():
        if case_id not in expected:
            raise ValueError(f"rating references unknown case: {case_id}")
        if expected[case_id]["no_patch"]:
            raise ValueError(
                f"rating references a false alarm, which has no fix: {case_id}"
            )
        if not isinstance(entry, Mapping):
            raise TypeError(f"rating for {case_id} must be an object")
        rating = entry.get("rating")
        if rating not in RATINGS:
            raise ValueError(
                f"rating for {case_id} must be one of: {', '.join(RATINGS)}"
            )
        reason = entry.get("reason")
        if (
            not isinstance(reason, str)
            or not reason.strip()
            or "\n" in reason
            or "\r" in reason
        ):
            raise ValueError(f"rating for {case_id} needs a non-blank one-line reason")
        ratings[str(case_id)] = {"rating": str(rating), "reason": reason.strip()}
    if ratings and (not isinstance(rater, str) or not rater.strip()):
        raise ValueError("ratings with entries require a non-blank rater")
    if ratings and not run:
        raise ValueError("ratings with entries must name the results file they judge")
    return {
        "rater": rater.strip() if isinstance(rater, str) else None,
        "run": run,
        "ratings": ratings,
    }


def load_ratings(
    path: Path, expected: Mapping[str, Mapping[str, Any]], results: str | None
) -> dict[str, Any]:
    """Ratings for one results file. A person judged those fixes, not a later run's."""
    if not path.exists():
        return validate_ratings(None, expected)
    ratings = validate_ratings(json.loads(path.read_text(encoding="utf-8")), expected)
    return ratings if ratings["run"] == results else validate_ratings(None, expected)


def serialize_recommendations(recommendations: Iterable[Any]) -> list[dict[str, Any]]:
    """Convert validated recommendations into JSON-safe result rows."""
    payloads: list[dict[str, Any]] = []
    for item in recommendations:
        if hasattr(item, "model_dump"):
            payload = item.model_dump(mode="json")
        elif isinstance(item, Mapping):
            payload = dict(item)
        else:
            raise TypeError("recommendation must be a contract model or mapping")
        if not isinstance(payload, Mapping):
            raise TypeError("serialized recommendation must be a mapping")
        payloads.append(json.loads(json.dumps(payload)))
    return payloads


def _norm(value: str) -> str:
    return " ".join(value.casefold().replace("\\", "/").split())


def _rate(hits: int, total: int) -> float:
    return round(hits / total, 4) if total else 0.0


def _recommendations(prediction: Any) -> list[Mapping[str, Any]] | None:
    """Return recommendation mappings, or None when there is no usable prediction.

    Only an explicit empty list means "no fix proposed". Anything malformed is missing, so
    it never earns the credit a false alarm gets for having no patch.
    """
    if isinstance(prediction, Mapping):
        raw = None if "error" in prediction else prediction.get("recommendations")
    else:
        raw = prediction
    if not isinstance(raw, list) or not all(isinstance(item, Mapping) for item in raw):
        return None
    return raw


def _target_matches(targets: Sequence[str], location: Any) -> bool:
    if not isinstance(location, str) or not location.strip():
        return False
    normalized_location = _norm(location)

    def whole_name(value: str) -> bool:
        # `telemetry_raw` is not `telemetry_raw_backup`, and neither `orders.sql` nor
        # `orders` is `orders.sql.bak`.
        name = _norm(value)
        suffix = r"\.\w" if re.search(r"\.\w{1,5}$", name) else r"\.\w+\.\w"
        return bool(
            re.search(
                rf"(?<![\w-]){re.escape(name)}(?![\w-]|{suffix})", normalized_location
            )
        )

    return any(whole_name(value) for value in targets)


def _change_text(recommendation: Mapping[str, Any]) -> str:
    """What the fix says and adds. Removed and unchanged diff lines are not the change."""
    parts = [
        value
        for key in ("description", "justification")
        if isinstance(value := recommendation.get(key), str)
    ]
    patch = recommendation.get("proposed_patch")
    if isinstance(patch, str):
        lines = patch.splitlines()
        parts += (
            [line[1:] for line in without_headers(lines) if line.startswith("+")]
            if is_diff(lines)
            else lines
        )
    return _norm("\n".join(parts))


def _has_text(recommendation: Mapping[str, Any], key: str) -> bool:
    value = recommendation.get(key)
    return isinstance(value, str) and bool(value.strip())


def _has_items(recommendation: Mapping[str, Any], key: str) -> bool:
    value = recommendation.get(key)
    return isinstance(value, list) and any(
        isinstance(item, str) and item.strip() for item in value
    )


def _patch_check(recommendation: Mapping[str, Any]) -> tuple[str, list[str]]:
    raw = recommendation.get("patch_check")
    if isinstance(raw, Mapping):
        status = raw.get("status")
        if status in ("supported", "unsupported", "not_checked"):
            raw_notes = raw.get("notes", [])
            notes = (
                [str(item) for item in raw_notes] if isinstance(raw_notes, list) else []
            )
            return str(status), notes
    return "missing", []


def count_changed_lines(patch: Any) -> int:
    """Count added and removed diff lines, excluding file headers. A snippet has none."""
    if not isinstance(patch, str) or not is_diff(patch.splitlines()):
        return 0
    return sum(
        line.startswith(("+", "-")) for line in without_headers(patch.splitlines())
    )


def score_fix_case(
    case_id: str,
    expected: Mapping[str, Any],
    prediction: Any,
) -> dict[str, Any]:
    recommendations = _recommendations(prediction)
    missing = recommendations is None
    items = recommendations or []
    if expected["no_patch"]:
        has_patch = any(
            isinstance(rec.get("proposed_patch"), str)
            and bool(rec["proposed_patch"].strip())
            for rec in items
        )
        correct = not missing and not has_patch
        return {
            "id": case_id,
            "false_alarm": True,
            "missing": missing,
            "recommendation_count": len(items),
            "proposed_patch": has_patch,
            "no_patch_correct": correct,
            "fix_score": 1.0 if correct else 0.0,
        }

    rec = items[0] if items else {}
    action = rec.get("action") if isinstance(rec.get("action"), str) else None
    location = rec.get("location") if isinstance(rec.get("location"), str) else None
    change_text = _change_text(rec)
    right_change = all(
        any(_norm(term) in change_text for term in group)
        for group in expected["must_change"]
    )
    patch_status, patch_notes = _patch_check(rec)
    proposed_patch = rec.get("proposed_patch")
    has_patch = isinstance(proposed_patch, str) and bool(proposed_patch.strip())
    patch_check_ok = (
        patch_status == "supported" if has_patch else patch_status == "not_checked"
    )
    criteria = {
        "right_action": action in expected["allowed_actions"],
        "right_target": _target_matches(expected["accepted_targets"], location),
        "right_change": right_change,
        "patch_check_ok": patch_check_ok,
        "has_justification": _has_text(rec, "justification"),
        "has_risks": _has_items(rec, "risks"),
        "has_validation": _has_items(rec, "validation"),
        "has_rollback": _has_items(rec, "rollback"),
    }
    if missing:
        criteria = {key: False for key in INCIDENT_CRITERIA}
    score = 0.0
    if not missing:
        score = round(sum(criteria.values()) / len(criteria), 4)
    return {
        "id": case_id,
        "false_alarm": False,
        "missing": missing,
        "recommendation_count": len(items),
        "action": action,
        "location": location,
        "right_action": criteria["right_action"],
        "right_target": criteria["right_target"],
        "right_change": criteria["right_change"],
        "has_patch": has_patch,
        "patch_check_status": patch_status,
        "patch_check_notes": patch_notes,
        "patch_check_ok": criteria["patch_check_ok"],
        "changed_lines": count_changed_lines(proposed_patch),
        "has_justification": criteria["has_justification"],
        "has_risks": criteria["has_risks"],
        "has_validation": criteria["has_validation"],
        "has_rollback": criteria["has_rollback"],
        "fix_score": score,
    }


def evaluate_fix_predictions(
    expected: Mapping[str, Mapping[str, Any]],
    predictions: Mapping[str, Any],
    ratings: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Score every expected fix and report misses, ratings and false alarms."""
    validated_ratings = validate_ratings(ratings, expected)
    cases = [
        score_fix_case(case_id, expected[case_id], predictions.get(case_id))
        for case_id in sorted(expected)
    ]
    incidents = [case for case in cases if not case["false_alarm"]]
    false_alarms = [case for case in cases if case["false_alarm"]]
    criteria = {
        key: {
            "count": sum(bool(case[key]) for case in incidents),
            "rate": _rate(sum(bool(case[key]) for case in incidents), len(incidents)),
        }
        for key in INCIDENT_CRITERIA
    }
    patch_counts = Counter(case["patch_check_status"] for case in incidents)
    changed = [case["changed_lines"] for case in incidents]
    incident_misses = [
        {
            "id": case["id"],
            "kind": "incident",
            "fix_score": case["fix_score"],
            "failed": [key for key in INCIDENT_CRITERIA if not case[key]],
            "action": case["action"],
            "location": case["location"],
            "has_patch": case["has_patch"],
            "patch_check_status": case["patch_check_status"],
            "changed_lines": case["changed_lines"],
        }
        for case in incidents
        if case["fix_score"] < 1.0
    ]
    false_alarm_misses = [
        {
            "id": case["id"],
            "kind": "false_alarm",
            "fix_score": case["fix_score"],
            "failed": ["missing_prediction" if case["missing"] else "proposed_patch"],
        }
        for case in false_alarms
        if not case["no_patch_correct"]
    ]
    incident_ids = {case["id"] for case in incidents}
    for case in cases:
        rated = validated_ratings["ratings"].get(case["id"])
        case["human_rating"] = rated["rating"] if rated else None
        case["human_reason"] = rated["reason"] if rated else None
    rating_entries = [
        {
            "id": case_id,
            "rating": entry["rating"],
            "reason": entry["reason"],
        }
        for case_id, entry in sorted(validated_ratings["ratings"].items())
    ]
    rated_ids = {entry["id"] for entry in rating_entries}
    unrated = sorted(incident_ids - rated_ids)
    if len(rated_ids) == len(incident_ids) and incident_ids:
        rating_status = "recorded"
    elif rated_ids:
        rating_status = "partial"
    else:
        rating_status = "pending"
    rating_counts = {
        value: sum(entry["rating"] == value for entry in rating_entries)
        for value in RATINGS
    }
    mean_score = (
        round(statistics.mean(case["fix_score"] for case in incidents), 4)
        if incidents
        else 0.0
    )
    return {
        "sample_size": len(cases),
        "incident_cases": len(incidents),
        "false_alarm_cases": len(false_alarms),
        "missing_cases": sorted(case["id"] for case in cases if case["missing"]),
        "incident_metrics": {
            "mean_fix_score": mean_score,
            "criteria": criteria,
            "patch_check_statuses": {
                status: patch_counts.get(status, 0) for status in PATCH_CHECK_STATUSES
            },
            "patches_proposed": sum(case["has_patch"] for case in incidents),
            "changed_lines": {
                "total": sum(changed),
                "mean": round(statistics.mean(changed), 2) if changed else 0.0,
                "median": (round(statistics.median(changed), 2) if changed else 0.0),
                "max": max(changed) if changed else 0,
            },
            "misses": incident_misses,
        },
        "false_alarms": {
            "sample_size": len(false_alarms),
            "no_patch_correct": sum(case["no_patch_correct"] for case in false_alarms),
            "rate": _rate(
                sum(case["no_patch_correct"] for case in false_alarms),
                len(false_alarms),
            ),
            "misses": false_alarm_misses,
        },
        "human_ratings": {
            "status": rating_status,
            "rater": (
                validated_ratings["rater"] if validated_ratings["ratings"] else None
            ),
            "sample_size": len(incident_ids),
            "rated_cases": len(rating_entries),
            "unrated_cases": unrated,
            "counts": rating_counts,
            "entries": rating_entries,
        },
        "misses": sorted(
            (*incident_misses, *false_alarm_misses), key=lambda item: item["id"]
        ),
        "cases": cases,
    }
