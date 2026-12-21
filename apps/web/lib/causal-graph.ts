// Pure causal graph model for the investigation workspace. No React, so it can be tested directly.
import type { ApprovalPackage, Claim } from "./contracts.generated";

export type CausalGraphNode = {
  id: string;
  role: string;
  statement: string;
  evidence_ids: string[];
  layer: number;
};

export type CausalGraphEdge = {
  id: string;
  cause_claim_id: string;
  effect_claim_id: string;
  evidence_ids: string[];
};

export type CausalGraph = {
  nodes: CausalGraphNode[];
  edges: CausalGraphEdge[];
  layers: CausalGraphNode[][];
};

const ROLE_PRIORITY: Record<string, number> = {
  "Root cause": 0,
  "Intermediate cause": 1,
  Symptom: 2,
};

function rolePriority(role: string): number {
  return ROLE_PRIORITY[role] ?? 3;
}

/**
 * Build a layered DAG view from the validated diagnosis claims and causal links.
 * Causes are placed in earlier layers than their effects. Contract validation
 * rejects cycles, but the fallback keeps rendering defensive if given bad data.
 */
export function buildCausalGraph(pkg: ApprovalPackage): CausalGraph {
  const diagnosis = pkg.diagnosis;
  if (!diagnosis) return { nodes: [], edges: [], layers: [] };

  const entries = new Map<string, Omit<CausalGraphNode, "layer">>();
  const add = (claim: Claim, role: string) => {
    if (entries.has(claim.id)) return;
    entries.set(claim.id, {
      id: claim.id,
      role,
      statement: claim.statement,
      evidence_ids: [...claim.evidence_ids],
    });
  };
  add(diagnosis.symptom, "Symptom");
  if (diagnosis.root_cause) add(diagnosis.root_cause, "Root cause");
  for (const claim of diagnosis.causal_claims ?? []) add(claim, "Intermediate cause");

  const order = new Map([...entries.keys()].map((id, index) => [id, index]));
  const compare = (a: string, b: string) => {
    const left = entries.get(a);
    const right = entries.get(b);
    return (
      rolePriority(left?.role ?? "") - rolePriority(right?.role ?? "") ||
      (order.get(a) ?? 0) - (order.get(b) ?? 0)
    );
  };

  const rootCauseId = diagnosis.root_cause?.id;
  const symptomId = diagnosis.symptom.id;
  const edges: CausalGraphEdge[] = (diagnosis.causal_chain ?? [])
    .map((link, index) => ({
      id: `edge-${index}`,
      cause_claim_id: link.cause_claim_id,
      effect_claim_id: link.effect_claim_id,
      evidence_ids: [...link.evidence_ids],
    }))
    .filter(
      (edge) =>
        entries.has(edge.cause_claim_id) &&
        entries.has(edge.effect_claim_id) &&
        // Contract validation enforces acyclicity but not claim roles. Ignore
        // links that would present the root cause downstream or the symptom as
        // a cause, rather than contradicting the assigned roles.
        edge.effect_claim_id !== rootCauseId &&
        edge.cause_claim_id !== symptomId,
    );

  const adjacency = new Map<string, string[]>();
  const indegree = new Map<string, number>();
  for (const id of entries.keys()) {
    adjacency.set(id, []);
    indegree.set(id, 0);
  }
  for (const edge of edges) {
    adjacency.get(edge.cause_claim_id)?.push(edge.effect_claim_id);
    indegree.set(
      edge.effect_claim_id,
      (indegree.get(edge.effect_claim_id) ?? 0) + 1,
    );
  }

  const sortedIds = [...entries.keys()].sort(compare);
  const queue = sortedIds.filter((id) => (indegree.get(id) ?? 0) === 0);
  const layerById = new Map<string, number>(queue.map((id) => [id, 0]));

  while (queue.length > 0) {
    queue.sort(compare);
    const id = queue.shift() as string;
    const currentLayer = layerById.get(id) ?? 0;
    for (const next of adjacency.get(id) ?? []) {
      layerById.set(next, Math.max(layerById.get(next) ?? 0, currentLayer + 1));
      const remaining = (indegree.get(next) ?? 0) - 1;
      indegree.set(next, remaining);
      if (remaining === 0) queue.push(next);
    }
  }
  // Defensive fallback: cycles are rejected by the contract, but never drop nodes.
  for (const id of sortedIds) {
    if (!layerById.has(id)) layerById.set(id, 0);
  }

  const nodes: CausalGraphNode[] = sortedIds.map((id) => ({
    ...(entries.get(id) as Omit<CausalGraphNode, "layer">),
    layer: layerById.get(id) ?? 0,
  }));
  const byLayer = new Map<number, CausalGraphNode[]>();
  for (const node of nodes) {
    const bucket = byLayer.get(node.layer) ?? [];
    bucket.push(node);
    byLayer.set(node.layer, bucket);
  }
  const layers = [...byLayer.keys()]
    .sort((a, b) => a - b)
    .map((layer) =>
      (byLayer.get(layer) ?? []).sort(
        (a, b) =>
          rolePriority(a.role) - rolePriority(b.role) ||
          (order.get(a.id) ?? 0) - (order.get(b.id) ?? 0),
      ),
    );

  return { nodes, edges, layers };
}

/** Selecting the active node again clears the selection. */
export function toggleSelectedNode(
  current: string | null,
  clicked: string,
): string | null {
  return current === clicked ? null : clicked;
}

export type CausalNodeDetail = {
  node: CausalGraphNode;
  incoming: CausalGraphEdge[];
  outgoing: CausalGraphEdge[];
};

export function selectedNodeDetail(
  graph: CausalGraph,
  selectedId: string | null,
): CausalNodeDetail | null {
  if (selectedId === null) return null;
  const node = graph.nodes.find((item) => item.id === selectedId);
  if (!node) return null;
  return {
    node,
    incoming: graph.edges.filter((edge) => edge.effect_claim_id === selectedId),
    outgoing: graph.edges.filter((edge) => edge.cause_claim_id === selectedId),
  };
}

/** The selected node plus its direct causal neighbors, for highlighting. */
export function connectedNodeIds(
  graph: CausalGraph,
  selectedId: string | null,
): Set<string> {
  const connected = new Set<string>();
  if (selectedId === null) return connected;
  if (!graph.nodes.some((node) => node.id === selectedId)) return connected;
  connected.add(selectedId);
  for (const edge of graph.edges) {
    if (edge.cause_claim_id === selectedId) connected.add(edge.effect_claim_id);
    if (edge.effect_claim_id === selectedId) connected.add(edge.cause_claim_id);
  }
  return connected;
}
