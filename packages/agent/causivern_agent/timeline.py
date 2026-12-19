"""Timeline and dependency graph from retrieved evidence (#8).

Every timeline event and dependency edge cites the evidence record it came from.
Dependencies come only from records that declare them as JSON
`{"depends_on": [...]}`. Cycles are reported, not followed.
"""

import json
from collections.abc import Sequence
from uuid import NAMESPACE_URL, UUID, uuid5

from causivern_contracts.models import (
    BlastRadius,
    DependencyEdge,
    Evidence,
    TimelineEvent,
    dependency_reachability,
)
from pydantic import ValidationError

TIMELINE_NAMESPACE: UUID = uuid5(NAMESPACE_URL, "causivern:timeline:v1")


def clock_conflicts(items: Sequence[Evidence]) -> tuple[Evidence, ...]:
    """Records whose observed time is later than the moment they were retrieved.

    The source clock disagrees with ours, so their time cannot place an event.
    """
    return tuple(
        item
        for item in items
        if item.observed_at is not None and item.observed_at > item.retrieved_at
    )


def build_timeline(items: Sequence[Evidence]) -> tuple[TimelineEvent, ...]:
    """Timeline events from records with a consistent clock. Conflicts are excluded."""
    timed = [
        item
        for item in items
        if item.observed_at is not None and item.observed_at <= item.retrieved_at
    ]
    timed.sort(key=lambda item: (item.observed_at, str(item.id)))
    return tuple(
        TimelineEvent(
            id=uuid5(TIMELINE_NAMESPACE, str(item.id)),
            occurred_at=item.observed_at,  # type: ignore[arg-type]
            component=item.component,
            description=f"{item.source.value} record from {item.component}",
            evidence_ids=(item.id,),
        )
        for item in timed
    )


def build_dependencies(
    items: Sequence[Evidence],
) -> tuple[tuple[DependencyEdge, ...], tuple[str, ...]]:
    """Return declared edges and human-readable notes about cycles."""
    edges: list[DependencyEdge] = []
    for item in items:
        try:
            payload = json.loads(item.redacted_content)
        except ValueError:
            continue
        if not isinstance(payload, dict):
            continue
        depends_on = payload.get("depends_on")
        if not isinstance(depends_on, list):
            continue
        for upstream in depends_on:
            if not isinstance(upstream, str) or not upstream.strip():
                continue
            try:
                edge = DependencyEdge(
                    upstream=upstream,
                    downstream=item.component,
                    relation="depends_on",
                    evidence_ids=(item.id,),
                )
            except ValidationError:
                # An invalid declared name is skipped; it must not abort the investigation.
                continue
            edges.append(edge)
    return tuple(edges), find_cycles(edges)


def build_blast_radius(
    origin: str,
    edges: Sequence[DependencyEdge],
    cycles: Sequence[str] | None = None,
    *,
    complete_read: bool = True,
) -> BlastRadius:
    """Walk declared depends_on edges around the first affected component.

    `upstream` are components the origin depends on; `downstream` are components
    that depend on the origin. `evidence_ids` cites the records behind every
    traversed edge. Cycles and an origin with no declared edges are limits.
    The traversal is iterative, so deep chains cannot hit recursion limits.
    """
    upstream, downstream, cited = dependency_reachability(origin, edges)
    reachable = {origin, *upstream, *downstream}
    relevant_edges = tuple(
        edge
        for edge in edges
        if edge.upstream in reachable and edge.downstream in reachable
    )
    limits = [
        f"Cycles limit blast-radius traversal: {cycle}"[:16384]
        for cycle in find_cycles(relevant_edges)
    ]
    if not upstream and not downstream:
        limits.append(
            f"No declared dependency edges connect to {origin}; additional dependencies may exist"
        )
    if not complete_read:
        limits.append(
            "Dependency evidence is incomplete; additional components may exist"
        )
    return BlastRadius(
        origin=origin,
        upstream=tuple(sorted(upstream)),
        downstream=tuple(sorted(downstream)),
        evidence_ids=tuple(sorted(cited, key=str)),
        limits=tuple(limits),
    )


def find_cycles(edges: Sequence[DependencyEdge]) -> tuple[str, ...]:
    """Report each cycle once. Iterative, so chain depth is not limited by recursion."""
    graph: dict[str, set[str]] = {}
    for edge in edges:
        graph.setdefault(edge.downstream, set()).add(edge.upstream)
    notes: list[str] = []
    done: set[str] = set()
    for start in sorted(graph):
        if start in done:
            continue
        path = [start]
        on_path = {start}
        stack = [iter(sorted(graph.get(start, ())))]
        while stack:
            nxt = next(stack[-1], None)
            if nxt is None:
                stack.pop()
                node = path.pop()
                on_path.discard(node)
                done.add(node)
            elif nxt in on_path:
                cycle = path[path.index(nxt) :] + [nxt]
                notes.append(
                    "dependency cycle: "
                    + " -> ".join(cycle[:20])
                    + (
                        f" -> … ({len(cycle) - 20} more nodes)"
                        if len(cycle) > 20
                        else ""
                    )
                )
            elif nxt not in done:
                path.append(nxt)
                on_path.add(nxt)
                stack.append(iter(sorted(graph.get(nxt, ()))))
    return tuple(dict.fromkeys(notes))
