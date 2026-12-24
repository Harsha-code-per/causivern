import type { ApprovalPackage, Run } from "../lib/contracts.generated";
import { buildOverview } from "../lib/overview";
import { failureClassLabel } from "../lib/view";
import { SeverityGlyph } from "./glyphs";

const QUEUE = 4;

/** What needs a person, how sure the diagnoses are, and where causes come from. */
export function Overview({
  packages,
  latestRuns,
  hrefFor,
}: {
  packages: ApprovalPackage[];
  latestRuns: Record<string, Run>;
  hrefFor: (incidentId: string) => string;
}) {
  const view = buildOverview(packages, latestRuns);
  const most = Math.max(1, ...view.classes.map((item) => item.count));
  const rows = Math.max(1, ...view.dots.map((dot) => dot.row + 1));
  return (
    <section className="overview" aria-label="Overview of the incidents on this page">
      <div className="ov-queue">
        <h2>
          {view.waiting.length === 0
            ? "Nothing is waiting for a decision"
            : `${view.waiting.length} waiting for a decision`}
        </h2>
        <p className="ov-sub">
          {view.running > 0 && `${view.running} still being investigated. `}
          {view.decided > 0 && `${view.decided} already decided. `}
          Most severe first.
        </p>
        <ol>
          {view.waiting.slice(0, QUEUE).map((pkg) => (
            <li key={pkg.incident.id}>
              <a href={hrefFor(pkg.incident.id)}>
                <SeverityGlyph severity={pkg.classification?.severity ?? "unknown"} showLabel={false} />
                <span>
                  {pkg.classification?.outcome === "false_alarm"
                    ? "False alarm: "
                    : pkg.diagnosis?.root_cause
                      ? ""
                      : "Cause withheld: "}
                  {pkg.diagnosis?.root_cause?.statement ?? pkg.incident.signals[0]?.summary}
                </span>
              </a>
            </li>
          ))}
        </ol>
      </div>

      <figure className="ov-chart ov-confidence">
        <figcaption>
          <h2>How sure each diagnosis is</h2>
          <p className="ov-sub">
            {view.named} {view.named === 1 ? "cause" : "causes"} named, {view.withheld} withheld, {view.falseAlarms} false {view.falseAlarms === 1 ? "alarm" : "alarms"}. Each dot is a diagnosis.
          </p>
        </figcaption>
        <div className="dots" style={{ height: `${rows * 1.5 + 0.75}rem` }}>
          <span className="dots-line" aria-hidden="true" />
          {view.dots.map((dot) => {
            const label = `${Math.round(dot.confidence * 100)}%, ${dot.named ? "cause named" : "cause withheld"}: ${dot.title}`;
            return (
              <a
                key={dot.id}
                href={hrefFor(dot.id)}
                className={dot.named ? "cdot" : "cdot cdot-open"}
                style={{ left: `${dot.confidence * 100}%`, bottom: `${dot.row * 1.5}rem` }}
                aria-label={label}
              >
                <span className="cdot-tip" aria-hidden="true">{label}</span>
              </a>
            );
          })}
        </div>
        <p className="dots-axis" aria-hidden="true">
          <span>0%</span>
          <span>50%, below this no cause is named</span>
          <span>100%</span>
        </p>
      </figure>

      <figure className="ov-chart">
        <figcaption>
          <h2>Where causes come from</h2>
          <p className="ov-sub">Incidents by failure class</p>
        </figcaption>
        <dl className="bars">
          {view.classes.map((item) => (
            <div key={item.name}>
              <dt>{failureClassLabel(item.name)}</dt>
              <dd>
                <span className="bar" style={{ width: `${(item.count / most) * 100}%` }} aria-hidden="true" />
                {item.count}
              </dd>
            </div>
          ))}
        </dl>
      </figure>
    </section>
  );
}
