"use client";

import { Fragment, useState } from "react";
import {
  connectedNodeIds,
  selectedNodeDetail,
  toggleSelectedNode,
  type CausalGraph as CausalGraphModel,
} from "../lib/causal-graph";

type Props = {
  graph: CausalGraphModel;
  evidenceIndexes: Record<string, number>;
  /** Page that lists the evidence, when it is not this page. */
  evidenceHref?: string;
};

function EvidenceRefs({
  ids,
  evidenceIndexes,
  evidenceHref = "",
}: {
  ids: readonly string[];
  evidenceIndexes: Record<string, number>;
  evidenceHref?: string;
}) {
  if (ids.length === 0) return null;
  return (
    <span className="chain-evidence">
      {" "}
      (evidence{" "}
      {ids.map((id, index) => {
        const position = evidenceIndexes[id];
        return (
          <span key={id}>
            {index > 0 && ", "}
            {position === undefined ? (
              "not in package"
            ) : (
              <a href={`${evidenceHref}#ev-${id}`}>{position}</a>
            )}
          </span>
        );
      })}
      )
    </span>
  );
}

export function InteractiveCausalGraph({ graph, evidenceIndexes, evidenceHref }: Props) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  if (graph.nodes.length === 0) return null;

  const detail = selectedNodeDetail(graph, selectedId);
  const connected = connectedNodeIds(graph, selectedId);
  const nodeById = new Map(graph.nodes.map((node) => [node.id, node]));
  const claimNumber = new Map(graph.layers.flat().map((node, index) => [node.id, index + 1]));
  const outgoing = new Map<string, string[]>();
  const incoming = new Map<string, string[]>();
  for (const edge of graph.edges) {
    const next = outgoing.get(edge.cause_claim_id) ?? [];
    next.push(edge.effect_claim_id);
    outgoing.set(edge.cause_claim_id, next);
    const previous = incoming.get(edge.effect_claim_id) ?? [];
    previous.push(edge.cause_claim_id);
    incoming.set(edge.effect_claim_id, previous);
  }

  return (
    <section aria-labelledby="causal-graph-title" className="causal-graph">
      <h3 id="causal-graph-title" className="section-title">
        Interactive causal graph
      </h3>
      <p className="note" id="causal-graph-help">
        Select a claim node with Enter or Space to inspect its causal links and
        cited evidence. Select it again to clear. The full textual chain follows
        below when causal links are recorded.
      </p>
      <div className="causal-graph-canvas">
        {graph.layers.map((layerNodes, layerIndex) => (
          <Fragment key={`layer-${layerIndex}`}>
            {layerIndex > 0 && (
              <p className="causal-layer-connector" aria-hidden="true">
                Layer {layerIndex + 1}
              </p>
            )}
            <ol
              className="causal-layer"
              aria-label={`Causal layer ${layerIndex + 1} of ${graph.layers.length}`}
            >
              {layerNodes.map((node) => {
                const selected = node.id === selectedId;
                const linked = connected.has(node.id) && !selected;
                return (
                  <li key={node.id}>
                    <button
                      type="button"
                      className={`causal-node${selected ? " causal-node-selected" : ""}${linked ? " causal-node-linked" : ""}`}
                      aria-pressed={selected}
                      aria-controls="causal-detail"
                      aria-describedby="causal-graph-help"
                      onClick={() =>
                        setSelectedId((current) =>
                          toggleSelectedNode(current, node.id),
                        )
                      }
                    >
                      <span className="chain-role">Claim {claimNumber.get(node.id)} · {node.role}</span>
                      <span className="causal-node-statement">
                        {node.statement}
                      </span>
                    </button>
                    {(outgoing.get(node.id)?.length || incoming.get(node.id)?.length) ? (
                      <div className="causal-node-connections">
                        {incoming.get(node.id)?.map((id) => <span key={id}>← From claim {claimNumber.get(id)}</span>)}
                        {outgoing.get(node.id)?.map((id) => <span key={id}>→ To claim {claimNumber.get(id)}</span>)}
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ol>
          </Fragment>
        ))}
      </div>
      <div id="causal-detail" className="causal-detail" aria-live="polite">
        {detail ? (
          <>
            <p className="chain-role">{detail.node.role}</p>
            <p className="causal-detail-statement">{detail.node.statement}</p>
            <p className="note">
              Claim evidence
              <EvidenceRefs
                ids={detail.node.evidence_ids}
                evidenceIndexes={evidenceIndexes}
                evidenceHref={evidenceHref}
              />
            </p>
            {detail.incoming.length > 0 && (
              <div className="causal-link-group">
                <p className="causal-detail-label">Caused by</p>
                <ul>
                  {detail.incoming.map((edge) => (
                    <li key={edge.id}>
                      {nodeById.get(edge.cause_claim_id)?.statement ??
                        "Unknown claim"}
                      <EvidenceRefs
                        ids={edge.evidence_ids}
                        evidenceIndexes={evidenceIndexes}
                evidenceHref={evidenceHref}
                      />
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {detail.outgoing.length > 0 && (
              <div className="causal-link-group">
                <p className="causal-detail-label">Leads to</p>
                <ul>
                  {detail.outgoing.map((edge) => (
                    <li key={edge.id}>
                      {nodeById.get(edge.effect_claim_id)?.statement ??
                        "Unknown claim"}
                      <EvidenceRefs
                        ids={edge.evidence_ids}
                        evidenceIndexes={evidenceIndexes}
                evidenceHref={evidenceHref}
                      />
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        ) : (
          <p className="note">
            No claim selected. Choose a node above to see its causes, effects and
            citations.
          </p>
        )}
      </div>
    </section>
  );
}
