import type { Metadata } from "next";
import { AppShell } from "../../components/AppShell";
import { failureClassLabel } from "../../lib/view";
import proof from "../../lib/proof.json";

export const metadata: Metadata = { title: "Evaluation | Causivern" };

// Public page. Every number comes from lib/proof.json, written by scripts/generate_proof.py.
const pct = (value: number) => `${Math.round(value * 100)}%`;

export default function ProofPage() {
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
                    <td>{row.failure_class ? failureClassLabel(row.failure_class) : "None"}</td>
                    <td>{row.abstained ? "Yes" : "No"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section aria-labelledby="repro-title" className="panel">
          <h2 id="repro-title" className="panel-title">Run it yourself</h2>
          <pre className="ev-content">{`uv run python evaluations/run_offline.py
uv run python evaluations/adversarial.py`}</pre>
          <p className="note">
            Limits: the scenarios are synthetic and small in number. Live model runs are opt-in and not part of
            these results. See docs/evaluation-report.md in the repository for the full report.
          </p>
        </section>
      </main>
    </AppShell>
  );
}
