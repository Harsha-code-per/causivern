"""Credential-free scripted model answers for the reasoning loop."""

import json
import re
from typing import Any


def records(prompt: str) -> list[dict[str, Any]]:
    return [
        json.loads(line) for line in prompt.splitlines() if line.startswith('{"ref"')
    ]


def plan(**overrides: Any) -> dict[str, Any]:
    return {
        "hypotheses": [
            {
                "failure_class": "pipeline",
                "component": "orders-extract",
                "statement": "The extract task ran out of memory",
                "searches": ["OOMKilled"],
            }
        ]
    } | overrides


def diagnosis(prompt: str, **overrides: Any) -> dict[str, Any]:
    """A fully cited answer that quotes the first non-alert record in the prompt."""
    item = next(r for r in records(prompt) if r["source"] != "alert")
    cite = [{"ref": item["ref"], "quote": item["content"][:60]}]
    return {
        "outcome": "incident",
        "outcome_reason": "A task was killed",
        "outcome_citations": cite,
        "failure_class": "pipeline",
        "severity": "high",
        "root_cause": "The extract task exceeded its memory limit",
        "root_cause_component": item["component"],
        "root_cause_citations": cite,
        "causal_steps": [],
        "hypotheses": [
            {
                "failure_class": "pipeline",
                "statement": "The extract task ran out of memory",
                "status": "supported",
                "citations": cite,
            }
        ],
        "confidence": 0.9,
        "confidence_reason": "The kill is logged.",
        "missing_evidence": [],
        "follow_up_searches": [],
        "fix": {
            "action": "configuration",
            "description": "Raise the memory limit",
            "location": item["component"],
            "proposed_patch": "- memory: 2Gi\n+ memory: 4Gi",
            "risks": ["Higher cost"],
            "validation": ["Rerun in staging"],
            "rollback": ["Restore 2Gi"],
        },
    } | overrides


def fix(prompt: str, **overrides: Any) -> dict[str, Any]:
    """A fix that needs no line from the records."""
    return {
        "action": "configuration",
        "description": "Raise the memory limit",
        "location": "orders-extract",
        "proposed_patch": "memory: 4Gi",
        "justification": "The task needs more memory than its limit allows.",
        "risks": ["Higher cost"],
        "validation": ["Rerun in staging and expect success"],
        "rollback": ["Restore 2Gi"],
    } | overrides


def guard(prompt: str, **overrides: Any) -> dict[str, Any]:
    """A guard that code cannot prove, so the package has none."""
    return {
        "title": "Stop a memory limit that is too low",
        "kind": "limit",
        "place": "orders-extract",
        "change_ref": "none",
    } | overrides


def is_guard(prompt: str) -> bool:
    return prompt.startswith("You write one guard for a solved incident")


def answer(prompt: str) -> dict[str, Any]:
    if is_plan(prompt):
        return plan()
    if is_guard(prompt):
        return guard(prompt)
    return fix(prompt) if is_fix(prompt) else diagnosis(prompt)


def is_fix(prompt: str) -> bool:
    return prompt.startswith("You write one fix for an incident")


def is_plan(prompt: str) -> bool:
    return re.search(r"Propose 2 to 4 competing hypotheses", prompt) is not None
