import type { ReactNode } from "react";
import type { ApprovalPackage, Evidence, Hypothesis } from "../lib/contracts.generated";
import { loadWorkspace } from "../lib/workspace";

type SearchParams = Promise<{ view?: string; incident?: string }>;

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

function confidenceBand(value: number): string {
  if (value >= 0.8) return "high";
  if (value >= 0.5) return "moderate";
  return "low";
}

function evidenceCount(pkg: ApprovalPackage): { cited: number; total: number } {
  // Count only claims that exist in this package.
  const claims: string[][] = [];
  if (pkg.classification) claims.push(pkg.classification.evidence_ids);
  if (pkg.diagnosis) {
    claims.push(pkg.diagnosis.symptom.evidence_ids);
    if (pkg.diagnosis.root_cause) claims.push(pkg.diagnosis.root_cause.evidence_ids);
  }
  const cited = claims.filter((ids) => ids.length > 0).length;
  return { cited, total: claims.length };
}

function Inbox({ packages, selectedId }: { packages: ApprovalPackage[]; selectedId: string }) {
  return (
    <nav aria-label="Incidents" className="inbox">
      <h2 className="section-title">Incidents</h2>
      <ol className="inbox-list">
        {packages.map((pkg) => {
          const current = pkg.incident.id === selectedId;
          return (
            <li key={pkg.incident.id}>
              <a
                href={`?incident=${pkg.incident.id}`}
                aria-current={current ? "page" : undefined}
                className="inbox-item"
              >
                <span className="inbox-summary">{pkg.incident.signals[0]?.summary}</span>
                <span className="inbox-meta">
                  {pkg.classification ? OUTCOME_LABEL[pkg.classification.outcome] : "Unclassified"}
                  {" · "}
                  {COMPLETION_LABEL[pkg.completion]}
                </span>
              </a>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

function Answer({ pkg }: { pkg: ApprovalPackage }) {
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
          <dt>Proposed change</dt>
          <dd>{recommendation?.description ?? "None proposed"}</dd>
        </div>
        <div>
          <dt>Confidence</dt>
          <dd>
            {diagnosis.confidence.toFixed(2)}, {confidenceBand(diagnosis.confidence)}.{" "}
            {diagnosis.confidence_rationale}
          </dd>
        </div>
      </dl>
      {pkg.classification && (
        <p className="prose">
          Severity: <strong>{pkg.classification.severity}</strong>.{" "}
          {pkg.classification.business_impact}
        </p>
      )}
      {diagnosis.causal_chain && diagnosis.causal_chain.length > 0 && (
        <CausalChain pkg={pkg} />
      )}
      {pkg.missing_evidence && pkg.missing_evidence.length > 0 && (
        <MissingEvidence items={pkg.missing_evidence} />
      )}
    </section>
  );
}

function CausalChain({ pkg }: { pkg: ApprovalPackage }) {
  const claims = new Map((pkg.diagnosis?.causal_claims ?? []).map((c) => [c.id, c.statement]));
  // Evidence is cited by its position in the list, which is easier to read than an ID.
  const position = new Map((pkg.evidence ?? []).map((item, index) => [item.id, index + 1]));
  return (
    <section aria-labelledby="chain-title" className="chain">
      <h3 id="chain-title" className="section-title">
        Causal chain
      </h3>
      <ol className="chain-list">
        {pkg.diagnosis?.causal_chain?.map((link) => (
          <li key={`${link.cause_claim_id}-${link.effect_claim_id}`}>
            <span>{claims.get(link.cause_claim_id) ?? "Unknown cause"}</span>
            <span> leads to </span>
            <span>{claims.get(link.effect_claim_id) ?? "Unknown effect"}</span>
            <span className="chain-evidence">
              {" "}
              (evidence{" "}
              {link.evidence_ids.map((id, index) => (
                <span key={id}>
                  {index > 0 && ", "}
                  <a href={`#ev-${id}`}>{position.get(id) ?? "unknown"}</a>
                </span>
              ))}
              )
            </span>
          </li>
        ))}
      </ol>
    </section>
  );
}

function Hypotheses({ items }: { items: Hypothesis[] }) {
  if (items.length === 0) return null;
  return (
    <section aria-labelledby="hyp-title" className="hypotheses">
      <h3 id="hyp-title" className="section-title">
        Hypotheses
      </h3>
      <ul className="hyp-list">
        {items.map((hyp) => (
          <li key={hyp.id}>
            <span className={`status status-${hyp.status}`}>{HYPOTHESIS_LABEL[hyp.status]}</span>{" "}
            {hyp.statement}
            {hyp.missing_evidence && hyp.missing_evidence.length > 0 && (
              <span className="hyp-missing"> Missing: {hyp.missing_evidence.join("; ")}.</span>
            )}
          </li>
        ))}
      </ul>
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
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </section>
  );
}

function Recommendation({ pkg }: { pkg: ApprovalPackage }) {
  const rec = pkg.recommendations?.[0];
  if (!rec) return null;
  return (
    <section aria-labelledby="rec-title" className="recommendation">
      <h3 id="rec-title" className="section-title">
        Proposed change, not applied
      </h3>
      <p className="prose">{rec.description}</p>
      <dl className="rec-facts">
        <div>
          <dt>Location</dt>
          <dd>{rec.location ?? "Not specified"}</dd>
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
      <p className="note">Causivern does not apply changes. Approval is not connected yet.</p>
    </section>
  );
}

function EvidenceList({ items }: { items: Evidence[] }) {
  return (
    <section aria-labelledby="evidence-title" className="evidence">
      <h2 id="evidence-title" className="section-title">
        Evidence
      </h2>
      {items.length === 0 ? (
        <p className="prose">No evidence was retrieved for this incident.</p>
      ) : (
        <ul className="evidence-list">
          {items.map((item) => (
            <li key={item.id} id={`ev-${item.id}`}>
              <p className="ev-head">
                <span className="ev-source">{item.source}</span> from {item.component}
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

function TrustLedger({ pkg }: { pkg: ApprovalPackage }) {
  const { cited, total } = evidenceCount(pkg);
  const usage = pkg.usage?.[0];
  return (
    <section aria-labelledby="ledger-title" className="ledger">
      <h2 id="ledger-title" className="section-title">
        Trust
      </h2>
      <dl>
        <div>
          <dt>Writes possible</dt>
          <dd>None. Sources are read-only.</dd>
        </div>
        <div>
          <dt>Claims with evidence</dt>
          <dd>
            {cited} of {total} claims cite evidence
          </dd>
        </div>
        <div>
          <dt>Model calls</dt>
          <dd>{usage?.model_calls ?? 0}</dd>
        </div>
        <div>
          <dt>Tool calls</dt>
          <dd>{usage?.tool_calls ?? pkg.run.tool_calls}</dd>
        </div>
        <div>
          <dt>Model</dt>
          <dd>
            {usage ? `${usage.provider} ${usage.model}` : "None"}. Synthetic fixture data.
          </dd>
        </div>
      </dl>
    </section>
  );
}

function Shell({ children }: { children: ReactNode }) {
  return (
    <>
      <a href="#main" className="skip-link">
        Skip to investigation
      </a>
      <header className="masthead">
        <p className="product">Causivern</p>
        <p className="tagline">Incident investigation</p>
      </header>
      {children}
    </>
  );
}

export default async function Page({ searchParams }: { searchParams: SearchParams }) {
  const params = await searchParams;
  const result = loadWorkspace(params.view);

  if (result.status === "error") {
    return (
      <Shell>
        <main id="main" className="state">
          <h1>Incidents unavailable</h1>
          <p role="alert">{result.message}</p>
          <a href="?">Try again</a>
        </main>
      </Shell>
    );
  }

  if (result.status === "empty") {
    return (
      <Shell>
        <main id="main" className="state">
          <h1>No incidents yet</h1>
          <p>Add an incident bundle to start an investigation.</p>
        </main>
      </Shell>
    );
  }

  const selected =
    result.packages.find((pkg) => pkg.incident.id === params.incident) ?? result.packages[0];

  return (
    <Shell>
      <div className="workspace">
        <Inbox packages={result.packages} selectedId={selected.incident.id} />
        <main id="main" className="investigation" tabIndex={-1}>
          <h1 className="visually-hidden">Investigation</h1>
          <Answer pkg={selected} />
          <Recommendation pkg={selected} />
          <Hypotheses items={selected.hypotheses ?? []} />
          <TrustLedger pkg={selected} />
        </main>
        <aside aria-label="Evidence" className="side">
          <EvidenceList items={selected.evidence ?? []} />
        </aside>
      </div>
    </Shell>
  );
}
