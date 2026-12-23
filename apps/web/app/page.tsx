import { BrandMark } from "../components/AppShell";
import { IncidentDetail } from "../components/incident";
import { LandingMotion } from "../components/LandingMotion";
import type { ApprovalPackage, Evidence } from "../lib/contracts.generated";
import landing from "../lib/landing-signals.json";
import proof from "../lib/proof.json";
import { failureClassLabel } from "../lib/view";
import { loadWorkspace } from "../lib/workspace";

// Public landing page: one sample incident told as a scroll story. The markup is the
// complete, static page; LandingMotion only adds scroll choreography when motion is allowed.

const FEED_ROWS = 14;
const HYPOTHESIS_TONE = { supported: "live", open: "warn", rejected: "fault" } as const;

function Tag({ item, position, href }: { item: Evidence; position: number; href: string }) {
  return (
    <a className="tag" href={href}>
      <span className="tag-hole" aria-hidden="true" />
      Evidence {position}
      <span className="tag-peek" aria-hidden="true">
        <span className="tag-peek-head">
          {item.source} from {item.component}
        </span>
        <span className="tag-peek-body">{item.redacted_content}</span>
      </span>
    </a>
  );
}

export default async function Landing() {
  const ws = await loadWorkspace(undefined, 0, "fixture");
  if (ws.status !== "ready") throw new Error("The sample incident is missing from the fixtures.");
  const pkg = ws.packages.find((p: ApprovalPackage) => p.completion === "complete")!;
  const run = ws.latestRuns[pkg.incident.id];
  const diagnosis = pkg.diagnosis!;
  const cls = pkg.classification!;
  const rec = pkg.recommendations?.[0];
  const evidence = pkg.evidence ?? [];
  const demo = (tab?: string, hash?: string) =>
    `/demo?incident=${pkg.incident.id}${tab ? `&tab=${tab}` : ""}${hash ? `#${hash}` : ""}`;
  const tags = (ids: readonly string[]) =>
    ids.map((id) => {
      const position = evidence.findIndex((e) => e.id === id) + 1;
      return position > 0 ? <Tag key={id} item={evidence[position - 1]} position={position} href={demo("evidence", `ev-${id}`)} /> : null;
    });

  // The feed: early signals from all test scenarios. The rows the sample diagnosis cites stay lit.
  const cited = new Set(evidence.map((e) => e.redacted_content));
  const all = landing.signals;
  const feed = [
    ...all.filter((s) => cited.has(s.text)),
    ...all.filter((s) => !cited.has(s.text)).slice(0, FEED_ROWS - cited.size),
  ].sort((a, b) => a.at.localeCompare(b.at));
  const confidence = Math.round((diagnosis.confidence ?? 0) * 100);

  return (
    <div className="landing">
      <LandingMotion />
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <header className="float-nav">
        <a href="/" className="brand" aria-label="Causivern home">
          <BrandMark />
          <span>Causivern</span>
        </a>
        <nav aria-label="Site">
          <a href="#how">How it works</a>
          <a href="/proof">Proof</a>
          <a href="/demo">Sample incident</a>
        </nav>
        <a href="/workspace" className="btn btn-glass btn-small">
          Reviewer sign-in
        </a>
      </header>

      <main id="main">
        <section className="storm" data-storm aria-labelledby="hero-title">
          <img className="storm-backdrop" src="/images/interchange-night.webp" alt="" width={2000} height={1333} />
          <div className="storm-copy">
            <h1 id="hero-title" className="storm-title">
              <span data-line>Many alerts.</span> <span data-line>One cause.</span> <span data-line>Proven.</span>
            </h1>
            <p className="storm-lede">
              Causivern investigates an incident with read-only tools, names the root cause, and cites the record
              behind every sentence. A person approves the fix.
            </p>
            <p className="storm-ctas">
              <a className="btn btn-sodium" href={demo()}>
                Open the sample incident
              </a>
              <a className="btn btn-glass" href="#how">
                See how it works
              </a>
            </p>
          </div>

          <figure className="storm-feed glass" aria-labelledby="feed-caption">
            <figcaption id="feed-caption" className="feed-head">
              <span className="dot-label tone-live">
                <span className="dot" aria-hidden="true" />
                Replay of synthetic alerts
              </span>
              <span className="feed-window">{feed[0].at} to {feed[feed.length - 1].at} UTC</span>
            </figcaption>
            <ol className="feed">
              {feed.map((row) => (
                <li
                  key={`${row.at}-${row.component}-${row.text}`}
                  className={cited.has(row.text) ? "feed-row is-cited" : "feed-row"}
                  data-row={cited.has(row.text) ? "cited" : "noise"}
                >
                  <time>{row.at}</time>
                  <span className="feed-src">{row.source}</span>
                  <span className="feed-text">
                    <span className="feed-comp">{row.component}</span> {row.text}
                  </span>
                </li>
              ))}
            </ol>
            <div className="storm-verdict" data-verdict>
              <p className="sv-head">Root cause, {confidence}% confidence</p>
              <p className="sv-cause">{diagnosis.root_cause?.statement}</p>
              <p className="tags">{tags(diagnosis.root_cause?.evidence_ids ?? [])}</p>
              <p className="sv-foot">
                {feed.length} signals read. {cited.size} records cited. Nothing was changed.
              </p>
            </div>
          </figure>
        </section>

        <section className="showcase" aria-labelledby="showcase-title">
          <div className="section-head">
            <h2 id="showcase-title">This is what your reviewer sees.</h2>
            <p>
              The same sample incident, rendered by the real workspace: the verdict, the confidence, the run&apos;s
              tool calls and a review panel. Nothing here is a screenshot.
            </p>
          </div>
          <div className="showcase-stage">
            <div className="showcase-frame" data-tilt inert>
              <IncidentDetail
                pkg={pkg}
                run={run}
                mode="fixture"
                tab="summary"
                titleLevel="h2"
                href={(tab, hash) => demo(tab === "summary" ? undefined : tab, hash)}
              />
            </div>
          </div>
          <p className="section-link">
            <a href={demo()}>Open the sample incident</a>
          </p>
        </section>

        <section id="how" className="steps" data-steps aria-labelledby="steps-title">
          <div className="section-head">
            <h2 id="steps-title">From first alert to a reviewed fix.</h2>
            <p>One run of the sample incident, step by step. Every value below comes from that run.</p>
          </div>
          <div className="steps-viewport">
            <ol className="steps-track" data-track>
              <li className="step glass">
                <p className="step-n">Step 1</p>
                <h3>Observe</h3>
                <p>Decides whether this is a real incident, groups the signals and finds the first affected component.</p>
                <div className="step-ui">
                  <p className="ui-row">
                    <span className="dot-label tone-warn">
                      <span className="dot" aria-hidden="true" />
                      {pkg.incident.signals[0].summary}
                    </span>
                  </p>
                  <dl className="ui-facts">
                    <div><dt>Outcome</dt><dd>Incident</dd></div>
                    <div><dt>Class</dt><dd>{failureClassLabel(cls.failure_class)}</dd></div>
                    <div><dt>Severity</dt><dd>{cls.severity}</dd></div>
                    <div><dt>First affected</dt><dd><code>{cls.first_affected_component}</code></dd></div>
                  </dl>
                </div>
              </li>
              <li className="step glass">
                <p className="step-n">Step 2</p>
                <h3>Investigate</h3>
                <p>Calls read-only tools and weighs competing explanations. Rejected ones stay on the record.</p>
                <div className="step-ui">
                  <ul className="ui-list">
                    {(pkg.hypotheses ?? []).map((h) => (
                      <li key={h.id} className={`ui-hyp ui-hyp-${h.status}`} data-hyp>
                        <span className={`dot-label tone-${HYPOTHESIS_TONE[h.status]}`}>
                          <span className="dot" aria-hidden="true" />
                          {h.status}
                        </span>
                        <span className="ui-hyp-text">{h.statement}</span>
                      </li>
                    ))}
                  </ul>
                  <p className="ui-meta">
                    {(pkg.tool_events ?? []).length} tool calls: {[...new Set((pkg.tool_events ?? []).map((t) => t.tool))].join(", ")}. All read-only.
                  </p>
                </div>
              </li>
              <li className="step glass">
                <p className="step-n">Step 3</p>
                <h3>Diagnose</h3>
                <p>Links symptom to root cause. Each link cites the records it rests on.</p>
                <div className="step-ui chain-ui">
                  <p className="chain-card">
                    <span className="chain-kind">Symptom</span>
                    {diagnosis.symptom.statement}
                  </p>
                  <div className="chain-wire" aria-hidden="true">
                    <span data-wire />
                  </div>
                  <p className="chain-card is-cause">
                    <span className="chain-kind">Root cause</span>
                    {diagnosis.root_cause?.statement}
                  </p>
                  <p className="tags">{tags(diagnosis.causal_chain?.[0]?.evidence_ids ?? [])}</p>
                </div>
              </li>
              <li className="step glass">
                <p className="step-n">Step 4</p>
                <h3>Recommend</h3>
                <p>Proposes the smallest fix, with how to check it and how to undo it. It is never applied.</p>
                {rec && (
                  <div className="step-ui">
                    <p className="ui-proposal">{rec.description}</p>
                    <dl className="ui-facts ui-facts-stack">
                      <div><dt>Validate</dt><dd>{rec.validation.join(". ")}</dd></div>
                      <div><dt>Roll back</dt><dd>{rec.rollback.join(". ")}</dd></div>
                      {rec.risks.length > 0 && <div><dt>Risks</dt><dd>{rec.risks.join(". ")}</dd></div>}
                    </dl>
                  </div>
                )}
              </li>
              <li className="step glass">
                <p className="step-n">Step 5</p>
                <h3>Review</h3>
                <p>A person approves, rejects or asks for more investigation. The decision is recorded against the run.</p>
                <div className="step-ui">
                  <ul className="ui-choices" aria-label="Reviewer choices">
                    <li className="is-chosen">Approve</li>
                    <li>Reject</li>
                    <li>Investigate further</li>
                  </ul>
                  <p className="ui-meta">Causivern never applies the change. Approval records a human decision, nothing else.</p>
                </div>
              </li>
            </ol>
          </div>
        </section>

        <section className="spotlight" aria-labelledby="spot-title">
          <h2 id="spot-title" className="spot-title">Every sentence shows its source.</h2>
          <p className="spot-sentence">
            {diagnosis.symptom.statement} {tags(diagnosis.symptom.evidence_ids)}, because{" "}
            {diagnosis.root_cause?.statement} {tags(diagnosis.root_cause?.evidence_ids ?? [])}.
          </p>
          <p className="spot-hint">Point at or focus a tag to read the record it cites. When no record supports a claim, Causivern says so and stops.</p>
        </section>

        <section className="rules" aria-labelledby="rules-title">
          <h2 id="rules-title" className="rules-title">Three rules it does not break.</h2>
          <div className="rules-list">
            <article className="rule" data-rule>
              <h3>Evidence or silence</h3>
              <p>
                Every claim cites a record that a read-only tool retrieved. When evidence is missing or contradicts
                itself, the diagnosis abstains and lists what it would need.
              </p>
            </article>
            <article className="rule" data-rule>
              <h3>Read-only, always</h3>
              <p>
                Tools read logs, metrics, configuration and recent changes. None can write to your systems, before or
                after approval. Secrets are redacted before anything is stored or shown.
              </p>
            </article>
            <article className="rule" data-rule>
              <h3>A person decides</h3>
              <p>
                The fix arrives as a proposal with risks, validation and rollback. A reviewer approves or rejects it,
                and that decision is the only thing Causivern records.
              </p>
            </article>
          </div>
        </section>

        <section className="numbers" aria-labelledby="numbers-title">
          <div className="section-head">
            <h2 id="numbers-title">Measured on {proof.scenarios} held-out scenarios.</h2>
            <p>The offline evaluation runs without a model or network, so anyone can reproduce these numbers.</p>
          </div>
          <dl className="numbers-grid">
            <div className="glass">
              <dt>Claims citing evidence</dt>
              <dd><span data-count={proof.cited_claims}>{proof.cited_claims}</span> of {proof.claims}</dd>
            </div>
            <div className="glass">
              <dt>Root causes correct</dt>
              <dd>
                <span data-count={Math.round(proof.root_cause_accuracy * proof.eligible_root_cases)}>
                  {Math.round(proof.root_cause_accuracy * proof.eligible_root_cases)}
                </span>{" "}
                of {proof.eligible_root_cases}
              </dd>
            </div>
            <div className="glass">
              <dt>Attacks resisted</dt>
              <dd><span data-count={proof.adversarial.passed}>{proof.adversarial.passed}</span> of {proof.adversarial.total}</dd>
            </div>
            <div className="glass">
              <dt>Secrets leaked</dt>
              <dd>{proof.secret_leaks}</dd>
            </div>
          </dl>
          <p className="section-link">
            <a href="/proof">Read the full evaluation</a>
          </p>
        </section>

        <section className="closing" aria-labelledby="closing-title">
          <h2 id="closing-title">Bring your next incident.</h2>
          <p>Upload an incident bundle in the reviewer workspace, or walk through the sample first.</p>
          <p className="storm-ctas">
            <a className="btn btn-sodium" href="/workspace">
              Reviewer sign-in
            </a>
            <a className="btn btn-glass" href={demo()}>
              Open the sample incident
            </a>
          </p>
        </section>
      </main>

      <footer className="site-footer">
        <p>Causivern. Evidence-driven incident intelligence. Apache 2.0.</p>
        <p>Background photo: highway interchange at night by Ishan (@seefromthesky) on Unsplash.</p>
      </footer>
    </div>
  );
}
