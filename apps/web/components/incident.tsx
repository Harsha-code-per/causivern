// Incident detail: verdict first, then one tab per question a reviewer asks.
import type {
  ApprovalPackage,
  Evidence,
  PatchCheck,
  Run,
} from "../lib/contracts.generated";
import type { CSSProperties } from "react";
import { buildCausalGraph } from "../lib/causal-graph";
import {
  callTotals,
  causalEndpoints,
  citationCounts,
  confidenceBand,
  evidenceCoverage,
  decisionRecord,
  failureClassLabel,
  GUARD_RESULT,
  GUARD_VERSION,
  guardFacts,
  noChangeReason,
  noGuardReason,
  PATCH_CHECK_COPY,
  utcTime,
} from "../lib/view";
import type { WorkspaceMode } from "../lib/workspace";
import { InteractiveCausalGraph } from "./CausalGraph";
import { CopyPatch } from "./CopyPatch";
import { Dot, SeverityGlyph, StateDot } from "./glyphs";
import { TelemetryLane } from "./TelemetryLane";
import { ReviewPanel } from "./ReviewPanel";

export const TABS = [
  { id: "summary", label: "Summary" },
  { id: "investigation", label: "Investigation" },
  { id: "evidence", label: "Evidence" },
  { id: "change", label: "Proposed change" },
  { id: "guard", label: "Guard" },
  { id: "audit", label: "Audit" },
] as const;
export type TabId = (typeof TABS)[number]["id"];

export function parseTab(value: string | undefined): TabId {
  return TABS.some((tab) => tab.id === value) ? (value as TabId) : "summary";
}

const OUTCOME_LABEL = { incident: "Incident", false_alarm: "False alarm", uncertain: "Uncertain" } as const;
const COMPLETION_LABEL = {
  complete: "Evidence complete",
  partial: "Evidence missing",
  false_alarm: "No incident found",
} as const;
const HYPOTHESIS_LABEL = { supported: "Supported", open: "Open", rejected: "Rejected" } as const;

type Ctx = {
  pkg: ApprovalPackage;
  evidence: Map<string, { item: Evidence; position: number }>;
  href: (tab: TabId, hash?: string) => string;
};

/** A citation, drawn as a numbered evidence tag. Hover or focus previews the record. */
function EvidenceTag({ id, ctx }: { id: string; ctx: Ctx }) {
  const found = ctx.evidence.get(id);
  if (!found) return <span className="tag tag-missing">Not in package</span>;
  const { item, position } = found;
  return (
    <a className="tag" href={ctx.href("evidence", `ev-${id}`)}>
      <span className="tag-hole" aria-hidden="true" />
      Evidence {position}
      <span className="tag-peek" aria-hidden="true">
        <span className="tag-peek-head">
          {item.source} from {item.component}
        </span>
        <span className="tag-peek-body">{item.redacted_content.slice(0, 220)}</span>
      </span>
    </a>
  );
}

function Tags({ ids, ctx }: { ids: readonly string[] | undefined; ctx: Ctx }) {
  if (!ids || ids.length === 0) return null;
  return (
    <span className="tags">
      {ids.map((id) => (
        <EvidenceTag key={id} id={id} ctx={ctx} />
      ))}
    </span>
  );
}

function ConfidenceArc({ value, label }: { value: number; label: string }) {
  const band = confidenceBand(value);
  const pct = Math.round(value * 100);
  const circumference = 2 * Math.PI * 34;
  return (
    <div
      className={`arc arc-${band}`}
      role="meter"
      aria-label="Diagnosis confidence"
      aria-valuemin={0}
      aria-valuemax={1}
      aria-valuenow={Number(value.toFixed(2))}
      aria-valuetext={`${value.toFixed(2)}, ${band} confidence`}
    >
      <svg viewBox="0 0 80 80" aria-hidden="true" focusable="false">
        <circle cx="40" cy="40" r="34" className="arc-track" />
        <circle
          cx="40"
          cy="40"
          r="34"
          className="arc-fill"
          strokeDasharray={`${(circumference * pct) / 100} ${circumference}`}
        />
      </svg>
      <span className="arc-value">{pct}%</span>
      <span className="arc-label">{band} confidence, {label}</span>
    </div>
  );
}

function VerdictHeader({ pkg, run, Title }: { pkg: ApprovalPackage; run: Run; Title: "h1" | "h2" }) {
  const cls = pkg.classification;
  const diagnosis = pkg.diagnosis;
  const confidence = diagnosis?.confidence;
  const title =
    diagnosis?.root_cause?.statement ??
    (cls?.outcome === "false_alarm" ? "No incident found" : diagnosis?.symptom.statement ?? "No root cause yet");
  return (
    <section aria-labelledby="verdict-title" className="verdict glass">
      <div className="verdict-body">
        <p className="verdict-meta">
          <span className="meta-strong">{cls ? OUTCOME_LABEL[cls.outcome] : "Unclassified"}</span>
          {cls && <span>{failureClassLabel(cls.failure_class)}</span>}
          {cls && <SeverityGlyph severity={cls.severity} />}
          <StateDot state={run.state} />
          <span>Revision {run.revision}</span>
        </p>
        <Title id="verdict-title" className="verdict-title">
          {title}
        </Title>
        <dl className="verdict-facts">
          <div>
            <dt>Root cause location</dt>
            <dd>{diagnosis?.root_cause_location ? <code>{diagnosis.root_cause_location}</code> : "Not located"}</dd>
          </div>
          <div>
            <dt>First affected</dt>
            <dd>{cls?.first_affected_component ? <code>{cls.first_affected_component}</code> : "Not identified"}</dd>
          </div>
          <div>
            <dt>Impact</dt>
            <dd>{cls?.business_impact ?? "Not stated in the bundle"}{cls?.sla_impact ? `. SLA: ${cls.sla_impact}` : ""}</dd>
          </div>
        </dl>
      </div>
      {confidence !== undefined ? (
        <ConfidenceArc value={confidence} label={COMPLETION_LABEL[pkg.completion].toLowerCase()} />
      ) : (
        <p className="arc-none">{COMPLETION_LABEL[pkg.completion]}</p>
      )}
      <TelemetryLane
        events={(pkg.tool_events ?? []).map((event) => ({
          id: event.id,
          tool: event.tool,
          status: event.status,
          startedAt: event.started_at,
          finishedAt: event.finished_at,
          evidence: (event.evidence_ids ?? []).length,
        }))}
      />
    </section>
  );
}

function SummaryTab({ ctx }: { ctx: Ctx }) {
  const { pkg } = ctx;
  const diagnosis = pkg.diagnosis;
  const endpoints = causalEndpoints(pkg);
  const describe = (id: string) => endpoints.get(id) ?? { label: "Claim", statement: "Unknown endpoint" };
  return (
    <>
      <section aria-labelledby="diagnosis-title" className="panel glass">
        <h2 id="diagnosis-title" className="panel-title">Diagnosis</h2>
        {diagnosis ? (
          <dl className="diagnosis">
            <div>
              <dt>What failed</dt>
              <dd>
                {diagnosis.symptom.statement} <Tags ids={diagnosis.symptom.evidence_ids} ctx={ctx} />
              </dd>
            </div>
            <div>
              <dt>Why</dt>
              <dd>
                {diagnosis.root_cause ? (
                  <>
                    {diagnosis.root_cause.statement} <Tags ids={diagnosis.root_cause.evidence_ids} ctx={ctx} />
                  </>
                ) : (
                  "Not established. The evidence does not single out one cause."
                )}
              </dd>
            </div>
            <div>
              <dt>Why we think so</dt>
              <dd>{diagnosis.confidence_rationale}</dd>
            </div>
          </dl>
        ) : (
          <p className="prose">
            {pkg.classification?.rationale ?? "No diagnosis was produced."}{" "}
            <Tags ids={pkg.classification?.evidence_ids} ctx={ctx} />
          </p>
        )}
      </section>
      {diagnosis && (diagnosis.causal_chain ?? []).length > 0 && (
        <section aria-labelledby="chain-title" className="panel glass">
          <h2 id="chain-title" className="panel-title">Causal chain</h2>
          <ol className="chain">
            {(diagnosis.causal_chain ?? []).map((link, index) => {
              const cause = describe(link.cause_claim_id);
              const effect = describe(link.effect_claim_id);
              return (
                <li key={`${link.cause_claim_id}-${link.effect_claim_id}`} className="chain-link" style={{ "--i": index } as CSSProperties}>
                  <p className="chain-node">
                    <span className="chain-role">{cause.label}</span>
                    {cause.statement}
                  </p>
                  <p className="chain-arrow">
                    leads to <Tags ids={link.evidence_ids} ctx={ctx} />
                  </p>
                  <p className="chain-node">
                    <span className="chain-role">{effect.label}</span>
                    {effect.statement}
                  </p>
                </li>
              );
            })}
          </ol>
        </section>
      )}
      <MissingEvidence items={pkg.missing_evidence ?? []} />
    </>
  );
}

function MissingEvidence({ items }: { items: readonly string[] }) {
  if (items.length === 0) return null;
  return (
    <section aria-labelledby="missing-title" className="panel glass panel-warn">
      <h2 id="missing-title" className="panel-title">Missing evidence</h2>
      <p className="prose">Causivern did not guess past these gaps.</p>
      <ul>
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </section>
  );
}

function InvestigationTab({ ctx }: { ctx: Ctx }) {
  const { pkg } = ctx;
  const hypotheses = pkg.hypotheses ?? [];
  const timeline = pkg.timeline ?? [];
  const dependencies = pkg.dependencies ?? [];
  const blast = pkg.blast_radius;
  const graph = buildCausalGraph(pkg);
  return (
    <>
      <section aria-labelledby="hyp-title" className="panel glass">
        <h2 id="hyp-title" className="panel-title">Hypotheses considered ({hypotheses.length})</h2>
        {hypotheses.length === 0 ? (
          <p className="prose">No hypotheses were recorded.</p>
        ) : (
          <ul className="hyp-board">
            {hypotheses.map((hyp) => (
              <li key={hyp.id} className={`hyp hyp-${hyp.status}`}>
                <Dot tone={hyp.status === "supported" ? "live" : hyp.status === "rejected" ? "fault" : "warn"}>{HYPOTHESIS_LABEL[hyp.status]}</Dot>
                <p>{hyp.statement}</p>
                {(hyp.supporting_evidence_ids ?? []).length > 0 && (
                  <p className="hyp-meta">
                    Supports: <Tags ids={hyp.supporting_evidence_ids} ctx={ctx} />
                  </p>
                )}
                {(hyp.refuting_evidence_ids ?? []).length > 0 && (
                  <p className="hyp-meta">
                    Refutes: <Tags ids={hyp.refuting_evidence_ids} ctx={ctx} />
                  </p>
                )}
                {(hyp.missing_evidence ?? []).length > 0 && (
                  <p className="hyp-missing">Missing: {(hyp.missing_evidence ?? []).join("; ")}</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
      {graph.nodes.length > 0 && (
        <section aria-labelledby="graph-title" className="panel glass">
          <h2 id="graph-title" className="panel-title">Claim graph</h2>
          <InteractiveCausalGraph
            key={pkg.run.id + ":" + pkg.run.revision}
            graph={graph}
            evidenceIndexes={Object.fromEntries([...ctx.evidence].map(([id, v]) => [id, v.position]))}
            evidenceHref={ctx.href("evidence")}
          />
        </section>
      )}
      <section aria-labelledby="timeline-title" className="panel glass">
        <h2 id="timeline-title" className="panel-title">Timeline ({timeline.length} events)</h2>
        {timeline.length === 0 ? (
          <p className="prose">No timestamped events were retrieved.</p>
        ) : (
          <ol className="timeline">
            {timeline.map((event) => (
              <li
                key={event.id}
                className={event.component === pkg.classification?.first_affected_component ? "timeline-first" : undefined}
              >
                <time dateTime={event.occurred_at}>{utcTime(event.occurred_at)}</time>
                <p>
                  <code>{event.component}</code> {event.description} <Tags ids={event.evidence_ids} ctx={ctx} />
                </p>
              </li>
            ))}
          </ol>
        )}
      </section>
      {(blast || dependencies.length > 0) && (
        <section aria-labelledby="blast-title" className="panel glass">
          <h2 id="blast-title" className="panel-title">Blast radius and dependencies</h2>
          {blast && (
            <div className="blast">
              <p className="blast-row">
                <span className="blast-label">Upstream</span>
                {(blast.upstream ?? []).length > 0 ? (blast.upstream ?? []).map((c) => <code key={c}>{c}</code>) : "None declared"}
              </p>
              <p className="blast-row blast-origin">
                <span className="blast-label">Origin</span>
                <code>{blast.origin}</code> <Tags ids={blast.evidence_ids} ctx={ctx} />
              </p>
              <p className="blast-row">
                <span className="blast-label">Downstream</span>
                {(blast.downstream ?? []).length > 0 ? (blast.downstream ?? []).map((c) => <code key={c}>{c}</code>) : "None declared"}
              </p>
              {(blast.limits ?? []).length > 0 && <p className="note">Limits: {(blast.limits ?? []).join("; ")}</p>}
            </div>
          )}
          {dependencies.length > 0 && (
            <ul className="deps">
              {dependencies.map((edge) => (
                <li key={`${edge.upstream}-${edge.downstream}-${edge.relation}`}>
                  <code>{edge.downstream}</code> {edge.relation.replaceAll("_", " ")} <code>{edge.upstream}</code>{" "}
                  <Tags ids={edge.evidence_ids} ctx={ctx} />
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </>
  );
}

function EvidenceTab({ ctx }: { ctx: Ctx }) {
  const items = [...ctx.evidence.values()];
  const counts = citationCounts(ctx.pkg);
  return (
    <section aria-labelledby="evidence-title" className="panel glass">
      <h2 id="evidence-title" className="panel-title">Evidence retrieved ({items.length})</h2>
      <p className="prose">Read-only tools retrieved every record below. Secrets are redacted before display.</p>
      {items.length === 0 ? (
        <p className="prose">No evidence was retrieved for this incident.</p>
      ) : (
        <ol className="evidence-list">
          {items.map(({ item, position }) => (
            <li key={item.id} id={`ev-${item.id}`} className="ev-card" tabIndex={-1}>
              <p className="ev-head">
                <span className="tag tag-static">
                  <span className="tag-hole" aria-hidden="true" />
                  Evidence {position}
                </span>
                <span className="ev-source">{item.source.replaceAll("_", " ")}</span>
                <code>{item.component}</code>
                <span className="ev-cited">
                  {counts.get(item.id) ? `Cited ${counts.get(item.id)} time${counts.get(item.id) === 1 ? "" : "s"}` : "Not cited"}
                </span>
              </p>
              <pre className="ev-content">{item.redacted_content}</pre>
              <p className="ev-locator">
                <code>{item.locator}</code>
              </p>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function PatchCheckNote({ check }: { check: PatchCheck }) {
  const { icon, label } = PATCH_CHECK_COPY[check.status];
  return (
    <div className={`patch-check patch-check-${check.status}`}>
      <p>
        <span aria-hidden="true">{icon}</span> Patch check: <strong>{label}</strong>
      </p>
      {(check.notes ?? []).length > 0 && <ul>{check.notes?.map((note) => <li key={note}>{note}</li>)}</ul>}
    </div>
  );
}

function ChangeTab({ ctx }: { ctx: Ctx }) {
  const recs = ctx.pkg.recommendations ?? [];
  if (recs.length === 0) {
    return (
      <section aria-labelledby="change-title" className="panel glass">
        <h2 id="change-title" className="panel-title">Proposed change</h2>
        <p className="prose">{noChangeReason(ctx.pkg)}</p>
      </section>
    );
  }
  return (
    <>
      {recs.map((rec, index) => (
        <section key={`${rec.action}-${index}`} aria-labelledby={`change-title-${index}`} className="panel glass">
          <p className="not-applied">Proposed only. Nothing has been changed in your systems.</p>
          <h2 id={`change-title-${index}`} className="panel-title">
            {failureClassLabel(rec.action)}
          </h2>
          <p className="prose">
            {rec.description} <Tags ids={rec.evidence_ids} ctx={ctx} />
          </p>
          {rec.location && (
            <p className="prose">
              Where: <code>{rec.location}</code>
            </p>
          )}
          {rec.justification && (
            <>
              <h3 className="change-why">Why this fix</h3>
              <p className="prose">{rec.justification}</p>
            </>
          )}
          {rec.proposed_patch ? (
            <>
              <pre className="patch" tabIndex={0} role="region" aria-label="Proposed patch, read-only preview">
                {rec.proposed_patch.split("\n").map((line, i) => (
                  <span key={i} className={line.startsWith("+") ? "patch-add" : line.startsWith("-") ? "patch-del" : undefined}>
                    {line}
                    {"\n"}
                  </span>
                ))}
              </pre>
              <CopyPatch patch={rec.proposed_patch} />
            </>
          ) : (
            <p className="note">No patch is proposed.</p>
          )}
          {rec.patch_check && <PatchCheckNote check={rec.patch_check} />}
          <div className="checklists">
            <div>
              <h3>Risks</h3>
              <ul>{rec.risks.map((r) => <li key={r}>{r}</li>)}</ul>
            </div>
            <div>
              <h3>Validate with</h3>
              <ul>{rec.validation.map((r) => <li key={r}>{r}</li>)}</ul>
            </div>
            <div>
              <h3>Roll back with</h3>
              <ul>{rec.rollback.map((r) => <li key={r}>{r}</li>)}</ul>
            </div>
            {rec.impacted_components.length > 0 && (
              <div>
                <h3>Affected systems</h3>
                <ul>{rec.impacted_components.map((c) => <li key={c}><code>{c}</code></li>)}</ul>
              </div>
            )}
          </div>
        </section>
      ))}
    </>
  );
}

function GuardTab({ ctx }: { ctx: Ctx }) {
  const guard = ctx.pkg.guard;
  if (!guard) {
    return (
      <section aria-labelledby="guard-title" className="panel glass">
        <h2 id="guard-title" className="panel-title">Guard against a repeat</h2>
        <p className="prose">{noGuardReason(ctx.pkg)}</p>
      </section>
    );
  }
  const minutes = guard.minutes_before_alert;
  return (
    <section aria-labelledby="guard-title" className="panel glass">
      <p className="not-applied">Proposed only. Nothing has been installed in your systems.</p>
      <h2 id="guard-title" className="panel-title">{guard.title}</h2>
      <p className="prose">
        A small check that runs before each new version goes live. It is plain code and never asks a model.{" "}
        <Tags ids={guard.evidence_ids} ctx={ctx} />
      </p>
      {minutes ? (
        <p className="guard-lead">
          It would have stopped this incident <strong>{minutes} minute{minutes === 1 ? "" : "s"} before the first alert</strong>.
        </p>
      ) : null}
      <h3 className="change-why">
        {guard.status === "proven" ? "Proven on this incident\u2019s own records" : "Partly proven on this incident\u2019s own records"}
      </h3>
      <ul className="guard-checks">
        {guard.checks.map((check) => (
          <li key={check.version} className={`guard-${check.result}`}>
            <span>{GUARD_VERSION[check.version]}</span>
            <strong><span aria-hidden="true">{GUARD_RESULT[check.result].icon}</span> {GUARD_RESULT[check.result].label}</strong>
          </li>
        ))}
      </ul>
      {(guard.missing ?? []).map((note) => <p key={note} className="note">{note}.</p>)}
      <h3 className="change-why">The rule</h3>
      <dl className="ledger">
        {guardFacts(guard.rule).map(([name, value]) => (
          <div key={name}><dt>{name}</dt><dd><code>{value}</code></dd></div>
        ))}
      </dl>
      <p className="note">
        To use it, download the JSON package and run this on a new version of the file before it goes live. It exits with an error when the guard stops it.
      </p>
      <pre className="patch" tabIndex={0} role="region" aria-label="Command that runs the guard">python -m causivern_agent.guard package.json PATH_TO_FILE</pre>
    </section>
  );
}

function DecisionRecord({ pkg }: { pkg: ApprovalPackage }) {
  const entries = decisionRecord(pkg);
  return (
    <section aria-labelledby="decisions-title" className="review-panel decisions">
      <h2 id="decisions-title" className="section-title">Decision record</h2>
      {entries.length === 0 ? (
        <p className="note">No decision is recorded in this package.</p>
      ) : (
        <ol>
          {entries.map((entry) => (
            <li key={`${entry.at}-${entry.revision}`}>
              <strong>{entry.what}</strong>, revision {entry.revision}
              <p className="note">
                <time dateTime={entry.at}>{entry.when}</time> by <code>{entry.who}</code>
              </p>
              {entry.guard && <p className="note">{entry.guard}</p>}
              {entry.note && <p className="decision-note">{entry.note}</p>}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function AuditTab({ ctx, mode }: { ctx: Ctx; mode: WorkspaceMode }) {
  const { pkg } = ctx;
  const { cited, total } = evidenceCoverage(pkg);
  const { modelCalls, toolCalls } = callTotals(pkg);
  const toolEvents = pkg.tool_events ?? [];
  const usage = pkg.usage ?? [];
  return (
    <>
      <section aria-labelledby="ledger-title" className="panel glass">
        <h2 id="ledger-title" className="panel-title">Trust ledger</h2>
        <dl className="ledger">
          <div><dt>Writes to your systems</dt><dd>None. Every tool is read-only.</dd></div>
          <div><dt>Claims citing evidence</dt><dd>{cited} of {total}</dd></div>
          <div><dt>Tool calls</dt><dd>{toolCalls}</dd></div>
          <div><dt>Model calls</dt><dd>{modelCalls}</dd></div>
          <div><dt>Data source</dt><dd>{mode === "live" ? "Live API run" : "Synthetic sample data"}</dd></div>
        </dl>
      </section>
      <section aria-labelledby="tools-title" className="panel glass">
        <h2 id="tools-title" className="panel-title">Tool calls ({toolEvents.length})</h2>
        {toolEvents.length === 0 ? (
          <p className="prose">No tool calls were recorded.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr><th scope="col">Tool</th><th scope="col">Result</th><th scope="col">Duration</th><th scope="col">Evidence</th></tr>
              </thead>
              <tbody>
                {toolEvents.map((event) => (
                  <tr key={event.id}>
                    <td><code>{event.tool}</code></td>
                    <td><Dot tone={event.status === "success" ? "live" : event.status === "timeout" ? "warn" : "fault"}>{event.status}</Dot>{event.error_code ? ` ${event.error_code}` : ""}</td>
                    <td>{Math.max(0, Date.parse(event.finished_at) - Date.parse(event.started_at))} ms</td>
                    <td>{(event.evidence_ids ?? []).length}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      <section aria-labelledby="usage-title" className="panel glass">
        <h2 id="usage-title" className="panel-title">Model usage</h2>
        {usage.length === 0 ? (
          <p className="prose">No model was called. The diagnosis comes from the deterministic playbooks alone.</p>
        ) : (
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr><th scope="col">Provider</th><th scope="col">Model</th><th scope="col">Prompt</th><th scope="col">Calls</th><th scope="col">Tokens in / out</th><th scope="col">Cost</th></tr>
              </thead>
              <tbody>
                {usage.map((record) => (
                  <tr key={`${record.provider}-${record.model}-${record.prompt_version}`}>
                    <td>{record.provider}</td>
                    <td><code>{record.model}</code></td>
                    <td><code>{record.prompt_version}</code></td>
                    <td>{record.model_calls}</td>
                    <td>{record.input_tokens ?? "n/a"} / {record.output_tokens ?? "n/a"}</td>
                    <td>{record.cost_microusd === 0 ? "$0" : "Not recorded"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

export function IncidentDetail({
  pkg,
  run,
  mode,
  tab,
  href,
  titleLevel = "h1",
}: {
  pkg: ApprovalPackage;
  run: Run;
  mode: WorkspaceMode;
  tab: TabId;
  href: (tab: TabId, hash?: string) => string;
  /** The landing page shows a preview under its own h1. */
  titleLevel?: "h1" | "h2";
}) {
  const ctx: Ctx = {
    pkg,
    evidence: new Map((pkg.evidence ?? []).map((item, index) => [item.id, { item, position: index + 1 }])),
    href,
  };
  return (
    <>
      <VerdictHeader pkg={pkg} run={run} Title={titleLevel} />
      <nav aria-label="Incident sections" className="tabs glass">
        {TABS.map((t) => (
          <a key={t.id} href={href(t.id)} className="tab" aria-current={t.id === tab ? "page" : undefined}>
            {t.label}
          </a>
        ))}
      </nav>
      <div className="detail-grid">
        <div className="detail-main">
          {tab === "summary" && <SummaryTab ctx={ctx} />}
          {tab === "investigation" && <InvestigationTab ctx={ctx} />}
          {tab === "evidence" && <EvidenceTab ctx={ctx} />}
          {tab === "change" && <ChangeTab ctx={ctx} />}
          {tab === "guard" && <GuardTab ctx={ctx} />}
          {tab === "audit" && <AuditTab ctx={ctx} mode={mode} />}
        </div>
        <aside className="detail-side" aria-label="Review">
          <ReviewPanel
            mode={mode}
            runId={run.id}
            revision={run.revision}
            state={run.state}
            completion={pkg.completion}
            hasGuard={Boolean(pkg.guard)}
          />
          <DecisionRecord pkg={pkg} />
        </aside>
      </div>
    </>
  );
}
