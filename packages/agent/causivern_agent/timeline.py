"""Timeline and dependency graph from retrieved evidence (#8).

Every timeline event and dependency edge cites the evidence record it came from.
Dependencies come only from records that declare them as JSON
`{"depends_on": [...]}`. Cycles are reported, not followed.
"""

import json
from collections import deque
from collections.abc import Sequence
from uuid import NAMESPACE_URL, UUID, uuid5

from causivern_contracts.models import (
    BlastRadius,
    DependencyEdge,
    Evidence,
    TimelineEvent,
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
) -> BlastRadius:
    """Walk declared depends_on edges around the first affected component.

    `upstream` are components the origin depends on; `downstream` are components
    that depend on the origin. `evidence_ids` cites the records behind every
    traversed edge. Cycles and an origin with no declared edges are limits.
    The traversal is iterative, so deep chains cannot hit recursion limits.
    """
    upstream_edges: dict[str, list[tuple[str, tuple[UUID, ...]]]] = {}
    downstream_edges: dict[str, list[tuple[str, tuple[UUID, ...]]]] = {}
    connected: set[str] = set()
    for edge in edges:
        upstream_edges.setdefault(edge.downstream, []).append(
            (edge.upstream, edge.evidence_ids)
        )
        downstream_edges.setdefault(edge.upstream, []).append(
            (edge.downstream, edge.evidence_ids)
        )
        connected.update((edge.upstream, edge.downstream))

    def walk(
        adjacency: dict[str, list[tuple[str, tuple[UUID, ...]]]],
    ) -> tuple[list[str], list[UUID]]:
        seen = {origin}
        found: list[str] = []
        cited: list[UUID] = []
        queue: deque[str] = deque([origin])
        while queue:
            current = queue.popleft()
            for neighbor, evidence_ids in sorted(
                adjacency.get(current, ()), key=lambda pair: pair[0]
            ):
                for evidence_id in evidence_ids:
                    if evidence_id not in cited:
                        cited.append(evidence_id)
                if neighbor not in seen:
                    seen.add(neighbor)
                    found.append(neighbor)
                    queue.append(neighbor)
        return found, cited

    upstream, upstream_ids = walk(upstream_edges)
    downstream, downstream_ids = walk(downstream_edges)
    evidence_ids = tuple(dict.fromkeys((*upstream_ids, *downstream_ids)))
    cycle_notes = tuple(cycles) if cycles is not None else find_cycles(edges)
    limits = [f"Cycles limit blast-radius traversal: {cycle}" for cycle in cycle_notes]
    if origin not in connected:
        limits.append(
            f"No declared dependency edges connect to {origin}; "
            f"blast radius is limited to {origin}"
        )
    return BlastRadius(
        origin=origin,
        upstream=tuple(sorted(upstream)),
        downstream=tuple(sorted(downstream)),
        evidence_ids=evidence_ids,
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
                notes.append("dependency cycle: " + " -> ".join(cycle))
            elif nxt not in done:
                path.append(nxt)
                on_path.add(nxt)
                stack.append(iter(sorted(graph.get(nxt, ()))))
    return tuple(dict.fromkeys(notes))
