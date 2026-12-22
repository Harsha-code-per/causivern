import { headers } from "next/headers";
import { getApiConfig, PAGE_SIZE } from "../lib/api";
import { webAuthStatus } from "../lib/web-auth";
import type { ReactNode } from "react";
import { InteractiveCausalGraph } from "../components/CausalGraph";
import { BundleUpload } from "../components/BundleUpload";
import { ReviewPanel } from "../components/ReviewPanel";
import { StartRunButton } from "../components/StartRunButton";
import {
  buildCausalGraph,
  type CausalGraphEdge,
} from "../lib/causal-graph";
import type {
  ApprovalPackage,
  BlastRadius,
  DependencyEdge,
  Evidence,
  Hypothesis,
  Run,
  TimelineEvent,
} from "../lib/contracts.generated";
import {
  RUN_STATE_LABEL,
  callTotals,
  causalEndpoints,
  citationAnchor,
  confidenceBand,
  evidenceCoverage,
  evidencePositions,
  failureClassLabel,
  firstParam,
} from "../lib/view";
import { type WorkspaceMode, loadWorkspace } from "../lib/workspace";

type SearchParams = Promise<{ view?: string | string[]; incident?: string | string[]; offset?: string | string[] }>;

const OUTCOME_LABEL = {
  incident: "Incident",
  false_alarm: "False alarm",
  uncertain: "Uncertain",
} as const;

const COMPLETION_LABEL = {
  complete: "Complete",
  partial: "Partial, evidence missing",
  false_alarm: "No incident found",
} as const;

const HYPOTHESIS_LABEL = {
  supported: "Supported",
  open: "Open",
  rejected: "Rejected",
} as const;

function CitationRefs({
  ids,
  positions,
}: {
  ids: readonly string[];
  positions: Map<string, number>;
}) {
  if (ids.length === 0) return null;
  return (
    <span className="chain-evidence">
      {" "}
      (evidence{" "}
      {ids.map((id, index) => {
        const anchor = citationAnchor(id, positions);
        return (
          <span key={id}>
            {index > 0 && ", "}
            {anchor ? <a href={anchor.href}>{anchor.position}</a> : "not in package"}
          </span>
        );
      })}
      )
    </span>
  );
}

function SummaryStrip({
  pkg,
  run,
  mode,
}: {
  pkg: ApprovalPackage;
  run: Run;
  mode: WorkspaceMode;
}) {
  const confidence = pkg.diagnosis?.confidence;
  const band = confidence !== undefined ? confidenceBand(confidence) : null;
  const cls = pkg.classification;
  return (
    <section aria-label="Reviewer summary" className="summary-strip">
      <div className="summary-item">
        <span className="summary-label">Outcome</span>
        <span className={`badge badge-outcome-${cls?.outcome ?? "uncertain"}`}>
          {cls ? OUTCOME_LABEL[cls.outcome] : "Unclassified"}
        </span>
      </div>
      <div className="summary-item">
        <span className="summary-label">Severity</span>
        <span className="summary-value">
          {cls ? cls.severity.toUpperCase() : "Unknown"}
        </span>
      </div>
      <div className="summary-item">
        <span className="summary-label">Class</span>
        <span className="summary-value">
          {cls ? failureClassLabel(cls.failure_class) : "Pending"}
        </span>
      </div>
      <div className="summary-item">
        <span className="summary-label">Confidence</span>
        {confidence !== undefined && band !== null ? (
          <div className="confidence-meter">
            <span className="summary-value">
              {confidence.toFixed(2)} ({band})
            </span>
            <div
              role="meter"
              aria-label="Diagnosis confidence"
              aria-valuemin={0}
              aria-valuemax={1}
              aria-valuenow={Number(confidence.toFixed(2))}
              aria-valuetext={`${confidence.toFixed(2)}, ${band} confidence`}
              className="meter-track"
            >
              <div
                className={`meter-fill meter-${band}`}
                style={{ width: `${Math.round(confidence * 100)}%` }}
              />
            </div>
          </div>
        ) : (
          <span className="summary-value">Not assigned</span>
        )}
      </div>
      <div className="summary-item">
        <span className="summary-label">Status</span>
        <span className={`badge badge-state-${run.state}`}>
          {RUN_STATE_LABEL[run.state]}
        </span>
      </div>
      <div className="summary-item">
        <span className="summary-label">Mode</span>
        <span className="summary-value">
          {mode === "live" ? "Live API" : "Synthetic fixtures"}
        </span>
      </div>
    </section>
  );
}

function Inbox({
  packages,
  latestRuns,
  selectedId,
  offset = 0,
  mode,
}: {
  packages: ApprovalPackage[];
  latestRuns: Record<string, Run>;
  selectedId: string;
  offset?: number;
  mode: WorkspaceMode;
}) {
  return (
    <nav aria-label="Incidents" className="inbox">
      <h2 className="section-title">Incidents ({packages.length})</h2>
      <ol className="inbox-list">
        {packages.map((pkg) => {
          const current = pkg.incident.id === selectedId;
          const run = latestRuns[pkg.incident.id] ?? pkg.run;
          return (
            <li key={pkg.incident.id}>
              <a
                href={`?offset=${offset}&incident=${encodeURIComponent(pkg.incident.id)}`}
                aria-current={current ? "page" : undefined}
                className="inbox-item"
              >
                <span className="inbox-summary">{pkg.incident.signals[0]?.summary}</span>
                <span className="inbox-meta">
                  {pkg.classification ? OUTCOME_LABEL[pkg.classification.outcome] : "Unclassified"}
                  {" · "}
                  {COMPLETION_LABEL[pkg.completion]}
                  {" · "}
                  {RUN_STATE_LABEL[run.state]}
                </span>
              </a>
            </li>
          );
        })}
      </ol>
      {mode === "live" && <BundleUpload heading="Add incident bundle" compact offset={offset} />}
    </nav>
  );
}

function Answer({
  pkg,
  positions,
}: {
  pkg: ApprovalPackage;
  positions: Map<string, number>;
}) {
  const diagnosis = pkg.diagnosis;
  const recommendation = pkg.recommendations?.[0];
  if (!diagnosis) {
    return (
      <section aria-labelledby="answer-title" className="answer">
        <h2 id="answer-title" className="answer-title">
          {pkg.classification?.outcome === "false_alarm"
            ? "No incident found"
            : "No root cause yet"}
        </h2>
        <p className="prose">{pkg.classification?.rationale}</p>
        {pkg.missing_evidence && pkg.missing_evidence.length > 0 && (
          <MissingEvidence items={pkg.missing_evidence} />
        )}
      </section>
    );
  }
  const graph = buildCausalGraph(pkg);
  return (
    <section aria-labelledby="answer-title" className="answer">
      <h2 id="answer-title" className="answer-title">
        {diagnosis.root_cause?.statement ?? diagnosis.symptom.statement}
      </h2>
      <dl className="answer-facts">
        <div>
          <dt>What failed</dt>
          <dd>{diagnosis.symptom.statement}</dd>
        </div>
        <div>
          <dt>Where</dt>
          <dd>{diagnosis.root_cause_location ?? "Not located"}</dd>
        </div>
        <div>
          <dt>Proposed change (not applied)</dt>
          <dd>{recommendation?.description ?? "None proposed"}</dd>
        </div>
        <div>
          <dt>Confidence rationale</dt>
          <dd>{diagnosis.confidence_rationale}</dd>
        </div>
      </dl>
      {pkg.classification && (
        <p className="prose">
          <strong>Impact:</strong>{" "}
          {pkg.classification.business_impact ?? "Not specified in incident bundle."}
          {pkg.classification.sla_impact && (
            <>
              {" "}
              <strong>SLA:</strong> {pkg.classification.sla_impact}
            </>
          )}
          {pkg.classification.first_affected_component && (
            <>
              {" "}
              <strong>First affected:</strong>{" "}
              <code>{pkg.classification.first_affected_component}</code>
            </>
          )}
        </p>
      )}
      {graph.nodes.length > 0 && (
        <>
          <InteractiveCausalGraph
            key={pkg.run.id + ":" + pkg.run.revision}
            graph={graph}
            evidenceIndexes={Object.fromEntries(positions)}
          />
          {graph.edges.length > 0 && (
            <CausalChain pkg={pkg} edges={graph.edges} positions={positions} />
          )}
        </>
      )}
      {pkg.missing_evidence && pkg.missing_evidence.length > 0 && (
        <MissingEvidence items={pkg.missing_evidence} />
      )}
    </section>
  );
}

function CausalChain({
  pkg,
  edges,
  positions,
}: {
  pkg: ApprovalPackage;
  edges: CausalGraphEdge[];
  positions: Map<string, number>;
}) {
  const endpoints = causalEndpoints(pkg);
  const describe = (id: string) =>
    endpoints.get(id) ?? { label: "Claim", statement: "Unknown endpoint" };
  return (
    <section aria-labelledby="chain-title" className="chain">
      <h3 id="chain-title" className="section-title">
        Causal chain
      </h3>
      <ol className="chain-flow">
        {edges.map((link) => {
          const cause = describe(link.cause_claim_id);
          const effect = describe(link.effect_claim_id);
          return (
            <li
              key={link.id}
              className="chain-step"
            >
              <div className="chain-node">
                <span className="chain-role">{cause.label}</span>
                <p>{cause.statement}</p>
              </div>
              <span className="chain-arrow">
                <span aria-hidden="true">leads to →</span>
                <span className="visually-hidden">leads to</span>
              </span>
              <div className="chain-node">
                <span className="chain-role">{effect.label}</span>
                <p>{effect.statement}</p>
              </div>
              <div className="chain-cite">
                <CitationRefs ids={link.evidence_ids} positions={positions} />
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function Recommendations({
  pkg,
  positions,
}: {
  pkg: ApprovalPackage;
  positions: Map<string, number>;
}) {
  const recs = pkg.recommendations ?? [];
  if (recs.length === 0) return null;
  return (
    <section aria-labelledby="rec-title" className="recommendation">
      <h3 id="rec-title" className="section-title">
        Proposed change, not applied
      </h3>
      {recs.map((rec, index) => (
        <div key={`${rec.action}-${index}`} className="rec-item">
          <p className="prose">
            <span className="badge badge-proposed">Proposed only</span>{" "}
            {rec.description}
            <CitationRefs ids={rec.evidence_ids} positions={positions} />
          </p>
          <dl className="rec-facts">
            <div>
              <dt>Action</dt>
              <dd>{failureClassLabel(rec.action)}</dd>
            </div>
            <div>
              <dt>Location</dt>
              <dd>{rec.location ? <code>{rec.location}</code> : "Not specified"}</dd>
            </div>
            <div>
              <dt>Impacted components</dt>
              <dd>
                {rec.impacted_components.length > 0
                  ? rec.impacted_components.join(", ")
                  : "None listed"}
              </dd>
            </div>
            <div>
              <dt>Risks</dt>
              <dd>
                <ul>
                  {rec.risks.map((risk) => (
                    <li key={risk}>{risk}</li>
                  ))}
                </ul>
              </dd>
            </div>
            <div>
              <dt>Validate with</dt>
              <dd>{rec.validation.join("; ")}</dd>
            </div>
            <div>
              <dt>Roll back with</dt>
              <dd>{rec.rollback.join("; ")}</dd>
            </div>
          </dl>
          {rec.proposed_patch && (
            <details className="disclosure">
              <summary>View proposed patch (read-only preview)</summary>
              <pre className="ev-content patch-preview">{rec.proposed_patch}</pre>
            </details>
          )}
        </div>
      ))}
    </section>
  );
}

function TimelineAndGraph({
  timeline,
  dependencies,
  blastRadius,
  positions,
}: {
  timeline: TimelineEvent[];
  dependencies: DependencyEdge[];
  blastRadius: BlastRadius | null | undefined;
  positions: Map<string, number>;
}) {
  if (timeline.length === 0 && dependencies.length === 0 && !blastRadius) return null;
  return (
    <section aria-label="Timeline and dependencies" className="disclosure-group">
      {blastRadius && (
        <details className="disclosure" open>
          <summary>Blast radius from {blastRadius.origin}</summary>
          <dl className="rec-facts">
            <div>
              <dt>Upstream</dt>
              <dd>
                {blastRadius.upstream && blastRadius.upstream.length > 0
                  ? blastRadius.upstream.join(", ")
                  : "None declared"}
              </dd>
            </div>
            <div>
              <dt>Downstream</dt>
              <dd>
                {blastRadius.downstream && blastRadius.downstream.length > 0
                  ? blastRadius.downstream.join(", ")
                  : "None declared"}
              </dd>
            </div>
          </dl>
          {blastRadius.limits && blastRadius.limits.length > 0 && (
            <p className="note">Limits: {blastRadius.limits.join("; ")}</p>
          )}
          {blastRadius.evidence_ids && blastRadius.evidence_ids.length > 0 && (
            <p className="note">
              <CitationRefs ids={blastRadius.evidence_ids} positions={positions} />
            </p>
          )}
        </details>
      )}
      {timeline.length > 0 && (
        <details className="disclosure">
          <summary>Investigation timeline ({timeline.length} events)</summary>
          <ol className="timeline-list">
            {timeline.map((event) => (
              <li key={event.id}>
                <time dateTime={event.occurred_at} className="timeline-time">
                  {event.occurred_at}
                </time>{" "}
                <strong>{event.component}</strong>: {event.description}
                <CitationRefs ids={event.evidence_ids} positions={positions} />
              </li>
            ))}
          </ol>
        </details>
      )}
      {dependencies.length > 0 && (
        <details className="disclosure">
          <summary>Declared dependencies ({dependencies.length} edges)</summary>
          <ul className="timeline-list">
            {dependencies.map((edge, index) => (
              <li key={`${edge.upstream}-${edge.downstream}-${index}`}>
                <code>{edge.upstream}</code> → <code>{edge.downstream}</code> ({edge.relation})
                <CitationRefs ids={edge.evidence_ids} positions={positions} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

function Hypotheses({
  items,
  positions,
}: {
  items: Hypothesis[];
  positions: Map<string, number>;
}) {
  if (items.length === 0) return null;
  return (
    <section aria-labelledby="hyp-title" className="hypotheses">
      <details className="disclosure" open>
        <summary id="hyp-title" className="section-summary">
          Hypotheses ({items.length})
        </summary>
        <ul className="hyp-list">
          {items.map((hyp) => (
            <li key={hyp.id}>
              <span className={`status status-${hyp.status}`}>
                {HYPOTHESIS_LABEL[hyp.status]}
              </span>{" "}
              {hyp.statement}
              {hyp.supporting_evidence_ids && hyp.supporting_evidence_ids.length > 0 && (
                <span className="hyp-meta">
                  {" "}
                  Supporting
                  <CitationRefs ids={hyp.supporting_evidence_ids} positions={positions} />
                </span>
              )}
              {hyp.refuting_evidence_ids && hyp.refuting_evidence_ids.length > 0 && (
                <span className="hyp-meta">
                  {" "}
                  Refuting
                  <CitationRefs ids={hyp.refuting_evidence_ids} positions={positions} />
                </span>
              )}
              {hyp.missing_evidence && hyp.missing_evidence.length > 0 && (
                <span className="hyp-missing">
                  Missing: {hyp.missing_evidence.join("; ")}.
                </span>
              )}
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}

function MissingEvidence({ items }: { items: string[] }) {
  return (
    <section aria-labelledby="missing-title" className="missing">
      <h3 id="missing-title" className="section-title">
        Missing evidence
      </h3>
      <ul>
        {items.map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>
    </section>
  );
}

function EvidenceList({ items }: { items: Evidence[] }) {
  return (
    <section aria-labelledby="evidence-title" className="evidence">
      <h2 id="evidence-title" className="section-title">
        Evidence ({items.length})
      </h2>
      {items.length === 0 ? (
        <p className="prose">No evidence was retrieved for this incident.</p>
      ) : (
        <ul className="evidence-list">
          {items.map((item, index) => (
            <li key={item.id} id={`ev-${item.id}`} className="ev-card">
              <p className="ev-head">
                <span className="ev-number">{index + 1}.</span>{" "}
                <span className="ev-source">{item.source}</span> from{" "}
                <code>{item.component}</code>
              </p>
              <pre className="ev-content">{item.redacted_content}</pre>
              <p className="ev-locator">
                <code>{item.locator}</code>
              </p>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function TrustLedger({
  pkg,
  mode,
}: {
  pkg: ApprovalPackage;
  mode: WorkspaceMode;
}) {
  const { cited, total } = evidenceCoverage(pkg);
  const { modelCalls, toolCalls } = callTotals(pkg);
  const models = (pkg.usage ?? []).map((record) => `${record.provider} ${record.model}`);
  return (
    <section aria-labelledby="ledger-title" className="ledger">
      <details className="disclosure">
        <summary id="ledger-title" className="section-summary">
          Trust &amp; audit ledger ({cited}/{total} claims cited)
        </summary>
        <dl>
          <div>
            <dt>Writes possible</dt>
            <dd>None. Investigated systems are read-only.</dd>
          </div>
          <div>
            <dt>Claims with evidence</dt>
            <dd>
              {cited} of {total} claims cite evidence
            </dd>
          </div>
          <div>
            <dt>Model calls</dt>
            <dd>{modelCalls}</dd>
          </div>
          <div>
            <dt>Tool calls</dt>
            <dd>{toolCalls}</dd>
          </div>
          <div>
            <dt>Provenance</dt>
            <dd>
              {models.length > 0 ? models.join(", ") : "None"}.{" "}
              {mode === "live" ? "Live API run." : "Offline synthetic fixture data."}
            </dd>
          </div>
        </dl>
      </details>
    </section>
  );
}

function Shell({
  mode,
  children,
}: {
  mode: WorkspaceMode;
  children: ReactNode;
}) {
  return (
    <>
      <a href="#main" className="skip-link">
        Skip to investigation
      </a>
      <header className="masthead">
        <div className="masthead-brand">
          <p className="product">Causivern</p>
          <nav aria-label="Workspace navigation" className="masthead-nav">
            <a href="/" className="nav-link" aria-current="page">
              Reviews
            </a>
            <a href="/settings" className="nav-link">
              Providers
            </a>
          </nav>
        </div>
        <p className={`mode-pill mode-${mode}`}>
          {mode === "live" ? "Live API (read-only sources)" : "Offline synthetic fixtures"}
        </p>
      </header>
      {children}
    </>
  );
}

export default async function Page({ searchParams }: { searchParams: SearchParams }) {
  const params = await searchParams;
  if (getApiConfig() && webAuthStatus((await headers()).get("authorization")) !== 200) {
    return <main id="main"><h1>Reviewer authentication required</h1></main>;
  }
  const offsetText = firstParam(params.offset) ?? "0";
  const offset = /^\d{1,8}$/.test(offsetText) ? Number(offsetText) : 0;
  const result = await loadWorkspace(firstParam(params.view), offset);
  const paging = result.page && <nav aria-label="Incident pages">
    {result.page.offset > 0 && <a className="btn btn-secondary" href={`?offset=${Math.max(0, result.page.offset - PAGE_SIZE)}`}>Previous incidents</a>}
    {result.page.hasMore && <a className="btn btn-secondary" href={`?offset=${result.page.offset + PAGE_SIZE}`}>Next incidents</a>}
    {result.page.unavailable.length > 0 && <ul className="unstarted-list">{result.page.unavailable.map(({incident, status}) => <li key={incident.id} className="unstarted-item"><span>{incident.signals[0]?.summary ?? incident.id} — {status === "unstarted" ? "No investigation run" : "Unavailable"}</span>{status === "unstarted" && result.mode === "live" && <StartRunButton incidentId={incident.id} offset={offset} />}</li>)}</ul>}
  </nav>;

  if (result.status === "error") {
    return (
      <Shell mode={result.mode}>
        <main id="main" className="state">
          <h1>Incidents unavailable</h1>
          <p role="alert">{result.message}</p>
          {paging}
          {result.mode === "live" && <BundleUpload offset={offset} />}
          <a href="?" className="btn btn-secondary">
            Try again
          </a>
        </main>
      </Shell>
    );
  }

  if (result.status === "empty") {
    return (
      <Shell mode={result.mode}>
        <main id="main" className="state">
          <h1>No incidents on this page</h1>
          {paging}
          {result.mode === "live" ? (
            <BundleUpload heading="Upload an incident bundle to start an investigation" offset={offset} />
          ) : (
            <p>Connect a live API server to upload incident bundles and start investigations.</p>
          )}
        </main>
      </Shell>
    );
  }

  const requested = firstParam(params.incident);
  if (requested && !result.packages.some((pkg) => pkg.incident.id === requested)) {
    return <Shell mode={result.mode}><main id="main" className="state"><h1>Requested incident unavailable on this page</h1>{paging}<a href={`?offset=${offset}`}>Return to incident list</a></main></Shell>;
  }
  const selected =
    result.packages.find((pkg) => pkg.incident.id === requested) ?? result.packages[0];
  const selectedRun = result.latestRuns[selected.incident.id] ?? selected.run;
  const positions = evidencePositions(selected.evidence ?? []);

  // Answer first on small screens: main, evidence, then incident switching.
  // Desktop placement is set in CSS, so the visual order stays inbox, answer, evidence.
  return (
    <Shell mode={result.mode}>
      {result.notice && (
        <p role="status" className="review-notice">
          {result.notice}
        </p>
      )}
      {paging}
      <SummaryStrip pkg={selected} run={selectedRun} mode={result.mode} />
      <div className="workspace">
        <main id="main" className="investigation" tabIndex={-1}>
          <h1 className="visually-hidden">Incident investigation and review</h1>
          <Answer pkg={selected} positions={positions} />
          <Recommendations pkg={selected} positions={positions} />
          <ReviewPanel
            mode={result.mode}
            runId={selectedRun.id}
            revision={selectedRun.revision}
            state={selectedRun.state}
            completion={selected.completion}
          />
          <TimelineAndGraph
            timeline={selected.timeline ?? []}
            dependencies={selected.dependencies ?? []}
            blastRadius={selected.blast_radius}
            positions={positions}
          />
          <Hypotheses items={selected.hypotheses ?? []} positions={positions} />
          <TrustLedger pkg={selected} mode={result.mode} />
        </main>
        <aside aria-label="Evidence" className="side">
          <EvidenceList items={selected.evidence ?? []} />
        </aside>
        <Inbox
          packages={result.packages}
          latestRuns={result.latestRuns}
          selectedId={selected.incident.id}
          offset={offset}
          mode={result.mode}
        />
      </div>
    </Shell>
  );
}
