"""Timeline and dependency graph from retrieved evidence (#8).

Every timeline event and dependency edge cites the evidence record it came from.
Dependencies come only from records that declare them as JSON
`{"depends_on": [...]}`. Cycles are reported, not followed.
"""

import json
from collections.abc import Sequence
from uuid import NAMESPACE_URL, UUID, uuid5

from causivern_contracts.models import DependencyEdge, Evidence, TimelineEvent

TIMELINE_NAMESPACE: UUID = uuid5(NAMESPACE_URL, "causivern:timeline:v1")


def build_timeline(items: Sequence[Evidence]) -> tuple[TimelineEvent, ...]:
    timed = [item for item in items if item.observed_at is not None]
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
            if isinstance(upstream, str) and upstream.strip():
                edges.append(
                    DependencyEdge(
                        upstream=upstream,
                        downstream=item.component,
                        relation="depends_on",
                        evidence_ids=(item.id,),
                    )
                )
    return tuple(edges), find_cycles(edges)


def find_cycles(edges: Sequence[DependencyEdge]) -> tuple[str, ...]:
    graph: dict[str, set[str]] = {}
    for edge in edges:
        graph.setdefault(edge.downstream, set()).add(edge.upstream)
    notes: list[str] = []
    done: set[str] = set()

    def visit(node: str, path: list[str]) -> None:
        if node in path:
            cycle = path[path.index(node) :] + [node]
            notes.append("dependency cycle: " + " -> ".join(cycle))
            return
        if node in done:
            return
        for nxt in sorted(graph.get(node, ())):
            visit(nxt, [*path, node])
        done.add(node)

    for start in sorted(graph):
        visit(start, [])
    return tuple(dict.fromkeys(notes))
