import { BrandMark } from "../components/AppShell";
import type { ApprovalPackage } from "../lib/contracts.generated";
import { failureClassLabel } from "../lib/view";
import fixtures from "../lib/workspace-fixtures.json";
import proof from "../lib/proof.json";

// Public landing page. Static: it reads only the committed sample package and proof data.
const sample = (fixtures.packages as unknown as ApprovalPackage[]).find((pkg) => pkg.completion === "complete")!;

const STEPS = [
  { title: "Observe", text: "Separates real incidents from false alarms, groups related alerts and finds the first affected component." },
  { title: "Investigate", text: "Calls read-only tools for logs, metrics, config and recent changes, and weighs competing hypotheses." },
  { title: "Diagnose", text: "Builds the causal chain from symptom to root cause. Every link cites the record it rests on." },
  { title: "Recommend", text: "Proposes the smallest fix, with its risks, how to validate it and how to roll it back." },
  { title: "Review", text: "A person approves, rejects or asks for more investigation. The decision is recorded, nothing is executed." },
];

function VerdictCard() {
  const diagnosis = sample.diagnosis!;
  const evidence = sample.evidence ?? [];
  const position = (id: string) => evidence.findIndex((item) => item.id === id) + 1;
  const cited = [...new Set([...diagnosis.symptom.evidence_ids, ...(diagnosis.root_cause?.evidence_ids ?? [])])];
  return (
    <figure className="hero-card" aria-label="Example diagnosis from the sample incident">
      <p className="hero-card-head">
        <span className="badge badge-outcome-incident">Incident</span>
        <span className="badge">{failureClassLabel(sample.classification!.failure_class)}</span>
        <span className="badge badge-sev-high">Severity {sample.classification!.severity}</span>
      </p>
      <p className="hero-card-label">Root cause</p>
      <p className="hero-card-cause">{diagnosis.root_cause?.statement}</p>
      <p className="hero-card-label">Because</p>
      <ul className="hero-card-tags">
        {cited.map((id, index) => (
          <li key={id} className="tag tag-static" style={{ animationDelay: `${600 + index * 220}ms` }}>
            <span className="tag-hole" aria-hidden="true" />
            Evidence {position(id)}
          </li>
        ))}
      </ul>
      <p className="hero-card-fix">
        <span className="not-applied-dot" aria-hidden="true" />
        Proposed change ready for review. Not applied.
      </p>
    </figure>
  );
}

export default function Landing() {
  const pct = (value: number) => `${Math.round(value * 100)}%`;
  return (
    <>
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <header className="site-bar">
        <a href="/" className="brand brand-light">
          <BrandMark />
          <span>Causivern</span>
        </a>
        <nav aria-label="Site" className="site-nav">
          <a href="/demo">Sample demo</a>
          <a href="/proof">Proof</a>
          <a href="/workspace" className="site-nav-cta">Reviewer sign-in</a>
        </nav>
      </header>
      <main id="main">
        <section className="hero" aria-labelledby="hero-title">
          <div className="hero-copy">
            <h1 id="hero-title" className="hero-title">
              Find the root cause. Prove every sentence.
            </h1>
            <p className="hero-lede">
              Causivern reads your alerts, logs, metrics and config changes without writing to any
              of them. It works out what broke first and hands your reviewer a cited diagnosis and
              a proposed fix to approve or reject.
            </p>
            <p className="hero-actions">
              <a className="btn btn-sodium" href={`/demo?incident=${sample.incident.id}`}>
                Open the sample incident
              </a>
              <a className="btn btn-ghost" href="/proof">
                See how it scores
              </a>
            </p>
          </div>
          <VerdictCard />
        </section>

        <section className="rules" aria-labelledby="rules-title">
          <div className="rules-intro">
            <h2 id="rules-title" className="section-heading">Three rules it does not break</h2>
            <p className="prose">
              Incident tools that guess lose trust on the first wrong answer. Causivern is built so a
              reviewer can check every step.
            </p>
            <img
              className="rules-photo"
              src="/images/sorting-hall.webp"
              alt="An empty parcel conveyor line running down a lit sorting hall"
              width={1100}
              height={1243}
              loading="lazy"
            />
          </div>
          <dl className="rules-list">
            <div>
              <dt>Evidence or silence</dt>
              <dd>
                Each claim links to the exact log line, metric or config record that a tool retrieved.
                When the evidence runs out, the diagnosis says so and lists what is missing.
              </dd>
            </div>
            <div>
              <dt>Read-only, always</dt>
              <dd>
                It never writes to the systems it investigates, not even after approval. Retrieved
                text is treated as untrusted and secrets are masked before anything is stored or shown.
              </dd>
            </div>
            <div>
              <dt>A person decides</dt>
              <dd>
                Fixes are proposals with risk, validation and rollback steps. A reviewer approves,
                rejects or sends it back for another bounded investigation.
              </dd>
            </div>
          </dl>
        </section>

        <section className="flow" aria-labelledby="flow-title">
          <h2 id="flow-title" className="section-heading">From alert to signed-off diagnosis</h2>
          <ol className="flow-steps">
            {STEPS.map((step) => (
              <li key={step.title}>
                <h3>{step.title}</h3>
                <p>{step.text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section className="measured" aria-labelledby="measured-title">
          <h2 id="measured-title" className="section-heading">Measured on held-out incidents</h2>
          <p className="prose">
            {proof.scenarios} synthetic incidents across all nine failure classes, scored offline against
            labels the product never reads.
          </p>
          <ul className="measured-list">
            <li><strong>{proof.cited_claims} of {proof.claims}</strong> claims cite retrieved evidence</li>
            <li><strong>{pct(proof.root_cause_accuracy)}</strong> root cause accuracy on {proof.eligible_root_cases} eligible cases</li>
            <li><strong>{proof.secret_leaks}</strong> secrets leaked into any output</li>
            <li><strong>{proof.adversarial.passed} of {proof.adversarial.total}</strong> adversarial cases handled</li>
          </ul>
          <p className="text-link-row">
            <a href="/proof" className="text-link">Read the full evaluation</a>
          </p>
        </section>
      </main>
      <footer className="site-footer">
        <p>Causivern, built for the Shaastra 2027 FedEx Hackathon. Runs locally at zero cost.</p>
        <p>
          Photos from Unsplash: highway interchange by Ishan (@seefromthesky), sorting hall by Alberto Rodriguez.
        </p>
      </footer>
    </>
  );
}
