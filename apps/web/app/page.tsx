import type { ReactNode } from "react";
import "./landing.css";
import { BrandMark } from "../components/AppShell";
import { IncidentDetail } from "../components/incident";
import { SpotTheCause } from "../components/SpotTheCause";
import { StoryClock, type Stop } from "../components/StoryClock";
import type { Evidence } from "../lib/contracts.generated";
import proof from "../lib/proof.json";
import { clock, minutesBetween, story } from "../lib/story";

// Public landing page. It follows one recorded incident from its alert back to its cause.
// The server sends the complete page; the scripts only add the guess and the running clock.

const { pkg, alert, quiet, refused, cause } = story;
const demo = `/demo?incident=${pkg.incident.id}`;
const fix = pkg.recommendations?.[0];
const hypotheses = pkg.hypotheses ?? [];
const rejected = hypotheses.filter((item) => item.status === "rejected").length;

// One line per record: drop the leading timestamp and diff marks, which the row already shows.
const line = (text: string) =>
  text.replace(/\s+/g, " ").replace(/^(?:[\[\s-]*\d{4}-\d\d-\d\d[T ][\d:.,]+Z?\]?|-+|\s)+/, "").slice(0, 160);
const before = (item: Evidence) => `${minutesBetween(item.observed_at!, alert.observed_at!)} minutes before the alert`;
const STOPS: Stop[] = [
  { time: clock(alert.observed_at!), note: "the alert", label: "Freshness alert" },
  { time: clock(alert.observed_at!), note: "the investigation starts", label: "Explanations tested" },
  { time: clock(quiet.observed_at!), note: before(quiet), label: "Feed goes quiet" },
  { time: clock(refused.observed_at!), note: before(refused), label: "Partner API refuses" },
  { time: clock(cause.observed_at!), note: before(cause), label: "Config change" },
];

function Diff({ text }: { text: string }) {
  return (
    <pre className="record-body">
      {text.split("\n").map((line, i) => (
        <span key={i} className={/^\s*\+(?!\+)/.test(line) ? "diff-add" : /^\s*-(?!-)/.test(line) ? "diff-del" : undefined}>
          {line}
          {"\n"}
        </span>
      ))}
    </pre>
  );
}

function RecordCard({ item, diff = false }: { item: Evidence; diff?: boolean }) {
  return (
    <figure className={diff ? "record record-cause" : "record"}>
      <figcaption>
        <strong>{item.component}</strong>
        <span>
          {item.source} at {clock(item.observed_at!)} UTC
        </span>
      </figcaption>
      {diff ? <Diff text={item.redacted_content} /> : <pre className="record-body">{item.redacted_content}</pre>}
    </figure>
  );
}

function Chapter({ title, text, children }: { title: string; text: ReactNode; children: ReactNode }) {
  return (
    <article className="chapter" data-chapter>
      <h3>{title}</h3>
      <p>{text}</p>
      {children}
    </article>
  );
}

export default function Landing() {
  const { offline, live, runs } = proof.unseen;
  return (
    <div className="landing">
      <a href="#main" className="skip-link">
        Skip to content
      </a>
      <header className="site-nav">
        <a href="/" className="brand" aria-label="Causivern home">
          <BrandMark />
          <span>Causivern</span>
        </a>
        <nav aria-label="Site">
          <a href="#story">The story</a>
          <a href="/proof">Results</a>
          <a href="/demo">Demo</a>
          <a href="/workspace" className="btn btn-glass btn-small">
            Reviewer sign-in
          </a>
        </nav>
      </header>

      <main id="main">
        <div className="opening">
          <img className="opening-photo" src="/images/interchange-night.webp" alt="" width={2000} height={1333} />
          <div className="opening-copy">
            <h1>The alert is the last stop.</h1>
            <p>
              Causivern traces an incident back to the change that started it. It shows the record behind every
              step, and a person decides what happens next.
            </p>
            <a className="btn btn-sodium" href={demo}>
              Watch a recorded investigation
            </a>
          </div>
          <SpotTheCause
            rows={story.records.map((item) => ({
              id: item.id,
              time: clock(item.observed_at!),
              source: item.source,
              component: item.component,
              text: line(item.redacted_content),
            }))}
            causeId={cause.id}
            alertId={alert.id}
            seconds={story.seconds}
            minutes={story.minutes}
          />
        </div>

        <section id="story" className="story" aria-labelledby="story-title">
          <h2 id="story-title">Scroll to go back in time.</h2>
          <div className="story-grid">
            <StoryClock stops={STOPS} />
            <div className="chapters">
              <Chapter
                title="The alert goes off."
                text="Shipment quotes are stale, and Airflow is the system that says so. Airflow is working fine."
              >
                <RecordCard item={alert} />
              </Chapter>
              <Chapter
                title="Every explanation gets tested."
                text={`Causivern reads all ${story.records.length} records with read-only tools. A model proposes ${hypotheses.length} explanations, then looks for proof for and against each. ${rejected} do not survive.`}
              >
                <ul className="theories">
                  {hypotheses.map((item) => (
                    <li key={item.id} className={`theory theory-${item.status}`}>
                      <span className="theory-status">{item.status === "supported" ? "Holds up" : item.status === "rejected" ? "Ruled out" : "Open"}</span>
                      {item.statement}
                    </li>
                  ))}
                </ul>
              </Chapter>
              <Chapter title="The feed had gone quiet." text="Half an hour earlier, new carrier rates stopped arriving. That is why the quotes went stale.">
                <RecordCard item={quiet} />
              </Chapter>
              <Chapter title="The partner API was refusing calls." text="Rates stopped because the carrier’s API turned the requests away. Too many, too fast, for this key.">
                <RecordCard item={refused} />
              </Chapter>
              <Chapter
                title="This is where it began."
                text="A config change swapped the enterprise key for the standard one and cut the limit from 5000 requests a minute to 60. No alert fired. It is the root cause."
              >
                <RecordCard item={cause} diff />
              </Chapter>
            </div>
          </div>
        </section>

        {fix && (
          <section className="decide" aria-labelledby="decide-title">
            <div className="decide-copy">
              <h2 id="decide-title">{story.seconds} seconds later, it stops and asks.</h2>
              <p>
                Causivern proposes the smallest fix, says what could go wrong and how to undo it. It has no way to
                apply the change. That is up to you.
              </p>
            </div>
            <div className="slip">
              <p className="slip-title">{fix.description}</p>
              {fix.proposed_patch && <Diff text={fix.proposed_patch} />}
              <dl>
                <div><dt>Risk</dt><dd>{fix.risks.join(" ")}</dd></div>
                <div><dt>Check</dt><dd>{fix.validation.join(" ")}</dd></div>
                <div><dt>Undo</dt><dd>{fix.rollback.join(" ")}</dd></div>
              </dl>
              <p className="slip-foot">Waiting for a person</p>
            </div>
          </section>
        )}

        <section className="showcase" aria-labelledby="showcase-title">
          <h2 id="showcase-title">The same incident, on the reviewer’s desk.</h2>
          <div className="showcase-stage">
            <div className="showcase-frame" data-tilt inert>
              <IncidentDetail pkg={pkg} run={pkg.run} mode="fixture" tab="summary" titleLevel="h2" href={() => demo} />
            </div>
          </div>
          <p className="section-link">
            <a className="btn btn-glass" href={demo}>
              Open it in the demo
            </a>
          </p>
        </section>

        <section className="tested" aria-labelledby="tested-title">
          <div>
            <h2 id="tested-title">Tested on incidents we did not write.</h2>
            <p>
              A different model wrote {live.cases} incidents from the problem statement alone. Causivern had to name
              the component where each one began. It got {runs[0].root_correct} of {runs[0].cases} the first time. That
              run exposed bugs in our code. With those fixed, it got the result shown here.
            </p>
            <p>
              <a href="/proof">Read all the results</a>
            </p>
          </div>
          <dl className="race">
            <div>
              <dt>Causivern with free models</dt>
              <dd>
                <span className="race-bar" style={{ width: `${(live.root_correct / live.cases) * 100}%` }} aria-hidden="true" />
                {live.root_correct} of {live.cases}
              </dd>
            </div>
            <div className="race-base">
              <dt>Its offline playbooks alone</dt>
              <dd>
                <span className="race-bar" style={{ width: `${(offline.root_correct / offline.cases) * 100}%` }} aria-hidden="true" />
                {offline.root_correct} of {offline.cases}
              </dd>
            </div>
          </dl>
        </section>

        <section className="promises" aria-labelledby="promises-title">
          <h2 id="promises-title">Three things it will not do.</h2>
          <ul>
            <li>
              <h3>Guess.</h3>
              <p>Code checks that each quote is really in the record. If the proof is missing, it says what it would need.</p>
            </li>
            <li>
              <h3>Touch your systems.</h3>
              <p>Every tool is read-only, before and after approval. Secrets are masked before a model or a log sees them.</p>
            </li>
            <li>
              <h3>Take orders from a log line.</h3>
              <p>Text in a record that reads like an instruction is set aside and reported, never followed.</p>
            </li>
          </ul>
        </section>

        <section className="closing" aria-labelledby="closing-title">
          <h2 id="closing-title">Find where it began.</h2>
          <p className="closing-actions">
            <a className="btn btn-sodium" href="/demo">
              Try the demo
            </a>
            <a className="btn btn-glass" href="https://github.com/Harsha-code-per/causivern">
              Read the code
            </a>
          </p>
        </section>
      </main>

      <footer className="site-footer">
        <p>Causivern is open source under Apache 2.0. Every incident on this site is synthetic.</p>
        <p>Photo: highway interchange at night by Ishan (@seefromthesky) on Unsplash.</p>
      </footer>
    </div>
  );
}
