import type { Metadata } from "next";
import { AppShell } from "../../components/AppShell";
import { failureClassLabel } from "../../lib/view";
import proof from "../../lib/proof.json";

export const metadata: Metadata = { title: "Results | Causivern" };

// Public page. Every number comes from lib/proof.json, written by scripts/generate_proof.py.
const pct = (value: number) => `${Math.round(value * 100)}%`;

export default function ProofPage() {
  const { offline, live, runs } = proof.unseen;
  const rows = [
    { metric: "Claims citing retrieved evidence", result: `${proof.cited_claims} of ${proof.claims}`, gate: "All", pass: proof.gates.citation_integrity },
    { metric: "Packages passing schema validation", result: `${proof.schema_valid} of ${proof.scenarios}`, gate: "All", pass: proof.schema_valid === proof.scenarios },
    { metric: "Root cause accuracy", result: `${pct(proof.root_cause_accuracy)} of ${proof.eligible_root_cases}`, gate: "At least 90%", pass: proof.gates.root_cause_accuracy_at_least_90pct },
    { metric: "Incident or false alarm", result: pct(proof.incident_accuracy), gate: "None", pass: null },
    { metric: "Failure class", result: pct(proof.class_accuracy), gate: "None", pass: null },
    { metric: "Abstains when evidence is ambiguous", result: pct(proof.abstention_accuracy), gate: "None", pass: null },
    { metric: "Secrets leaked into any output", result: String(proof.secret_leaks), gate: "Zero", pass: proof.gates.zero_secret_leaks },
    { metric: "Cases that crashed", result: String(proof.failed_cases), gate: "Zero", pass: proof.gates.no_failed_cases },
    { metric: "Adversarial cases handled", result: `${proof.adversarial.passed} of ${proof.adversarial.total}`, gate: "All", pass: proof.adversarial.passed === proof.adversarial.total },
  ];
  return (
    <AppShell section="proof">
      <main id="main" className="page page-narrow" tabIndex={-1}>
        <h1 className="page-title">How Causivern is measured</h1>
        <p className="prose">
          Two sets of synthetic incidents. The first was written by another model and is investigated live with free
          models. The second is our own regression set, scored offline on every change.
        </p>

        <section aria-labelledby="unseen-title" className="panel">
          <h2 id="unseen-title" className="panel-title">Incidents another model wrote</h2>
          <p className="prose">
            {live.cases} incidents, written from the problem statement alone. A case counts as correct when Causivern
            names the exact component where the incident began, or recognises a false alarm.
          </p>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr><th scope="col">Run</th><th scope="col">Component</th><th scope="col">Failure class</th><th scope="col">Confident and wrong</th><th scope="col">Median time</th></tr>
              </thead>
              <tbody>
                <tr>
                  <td>Playbooks only, no model</td>
                  <td><strong>{offline.root_correct} of {offline.cases}</strong></td>
                  <td>{offline.class_correct} of {offline.cases}</td>
                  <td>{offline.confident_and_wrong}</td>
                  <td>Under 1 s</td>
                </tr>
                {runs.map((run, i) => (
                  <tr key={i}>
                    <td>{`Live run ${i + 1}`}</td>
                    <td><strong>{run.root_correct} of {run.cases}</strong></td>
                    <td>{run.class_correct} of {run.cases}</td>
                    <td>{run.confident_and_wrong}</td>
                    <td>{run.median_seconds.toFixed(0)} s</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="note">
            Runs 1 and 2 exposed two bugs: answers that mentioned a service account were thrown away, and planned
            maintenance was not recognised as a false alarm. We also changed how it waits out rate limits, so runs 3 and
            4 are not blind tests. Run 4 also had to state the impact and the links between systems, and it did worse:
            it called one planned maintenance window an incident. The code now refuses that answer. We have not repeated
            all 18 since. Failure class is harder to score: the set labels near-identical permission changes with three
            different classes.
          </p>
          <details className="cases">
            <summary>Every case in the last run</summary>
            <div className="table-scroll" tabIndex={0} role="region" aria-label="Every case in the last run">
              <table className="data-table">
                <thead>
                  <tr><th scope="col">Incident</th><th scope="col">Component it named</th><th scope="col">Failure class</th><th scope="col">Expected class</th><th scope="col">Time</th></tr>
                </thead>
                <tbody>
                  {proof.unseen.results.map((row) => (
                    <tr key={row.incident}>
                      <td><code>{row.incident}</code></td>
                      <td>{row.got[1] ?? "None, false alarm"}{row.root_ok ? "" : ` (wrong, expected ${row.expected[1] ?? "none"})`}</td>
                      <td>{failureClassLabel(row.got[0] ?? "unknown")}</td>
                      <td>{row.class_ok ? "Same" : failureClassLabel(row.expected[0] ?? "false_alarm")}</td>
                      <td>{row.seconds.toFixed(0)} s</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </section>

        <h2 className="page-title">Our regression set</h2>
        <p className="prose">
          {proof.scenarios} synthetic incident bundles cover the nine failure classes, two false alarms, an
          unseen class, an ambiguous case, a prompt injection and a leaked secret. The investigation runs
          offline and deterministically, then a separate scorer compares it with labels the product code is
          tested never to read. These numbers are regenerated from that run, not typed in.
        </p>

        <section aria-labelledby="gates-title" className="panel">
          <h2 id="gates-title" className="panel-title">Results</h2>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr><th scope="col">Check</th><th scope="col">Result</th><th scope="col">Gate</th><th scope="col">Status</th></tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.metric}>
                    <td>{row.metric}</td>
                    <td><strong>{row.result}</strong></td>
                    <td>{row.gate}</td>
                    <td>
                      {row.pass === null ? (
                        "Recorded"
                      ) : (
                        <span className={`status ${row.pass ? "status-supported" : "status-rejected"}`}>{row.pass ? "Pass" : "Fail"}</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="note">
            {proof.tool_calls} read-only tool calls, {proof.model_calls} model calls, cost ${proof.cost_microusd}. Offline
            runs use the deterministic playbooks only; latency is recorded in the evaluation report.
          </p>
        </section>

        <section aria-labelledby="cases-title" className="panel">
          <h2 id="cases-title" className="panel-title">What it concluded per scenario</h2>
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr><th scope="col">Scenario</th><th scope="col">Failure class</th><th scope="col">Abstained</th></tr>
              </thead>
              <tbody>
                {proof.results.map((row) => (
                  <tr key={row.scenario}>
                    <td><code>{row.scenario}</code></td>
                    <td>{row.failure_class ? failureClassLabel(row.failure_class) : "No result"}</td>
                    <td>{row.abstained === null ? "No result" : row.abstained ? "Yes" : "No"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section aria-labelledby="repro-title" className="panel">
          <h2 id="repro-title" className="panel-title">Run it yourself</h2>
          <pre className="commands">{`uv run python evaluations/run_offline.py
uv run python evaluations/adversarial.py
uv run python evaluations/run_unseen.py          # playbooks only
uv run python evaluations/run_unseen.py --live   # with your free API keys`}</pre>
          <p className="note">
            Limits: all incidents are synthetic and small in number, and live results vary with the free models
            available that day. See docs/evaluation-report.md in the repository for the full report.
          </p>
        </section>
      </main>
    </AppShell>
  );
}
