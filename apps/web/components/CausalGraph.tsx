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
};

function EvidenceRefs({
  ids,
  evidenceIndexes,
}: {
  ids: readonly string[];
  evidenceIndexes: Record<string, number>;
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
              <a href={`#ev-${id}`}>{position}</a>
            )}
          </span>
        );
      })}
      )
    </span>
  );
}

export function InteractiveCausalGraph({ graph, evidenceIndexes }: Props) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  if (graph.nodes.length === 0) return null;

  const detail = selectedNodeDetail(graph, selectedId);
  const connected = connectedNodeIds(graph, selectedId);
  const nodeById = new Map(graph.nodes.map((node) => [node.id, node]));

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
                      <span className="chain-role">{node.role}</span>
                      <span className="causal-node-statement">
                        {node.statement}
                      </span>
                    </button>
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
