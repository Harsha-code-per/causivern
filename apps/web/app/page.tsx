import type { CSSProperties, ReactNode } from "react";
import "./landing.css";
import { IncidentDetail } from "../components/incident";
import { Motion, MOTION_SCRIPT } from "../components/Motion";
import { SiteNav } from "../components/SiteNav";
import { SpotTheCause } from "../components/SpotTheCause";
import { StoryClock, type Stop } from "../components/StoryClock";
import { Trails } from "../components/Trails";
import type { Evidence } from "../lib/contracts.generated";
import proof from "../lib/proof.json";
import { clock, minutesBetween, story } from "../lib/story";
import { GUARD_RESULT, GUARD_VERSION } from "../lib/view";

// Public landing page. It follows one recorded incident from its alert back to its cause.
// The server sends the complete page; the scripts only add the guess and the motion.

const { pkg, alert, quiet, refused, cause } = story;
const demo = `/demo?incident=${pkg.incident.id}`;
const fix = pkg.recommendations?.[0];
const guard = pkg.guard;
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

/** Position in a list, for staggered motion. */
const at = (i: number) => ({ "--i": i }) as CSSProperties;

/** Words that light up one by one as the reader scrolls. */
function Lit({ text }: { text: string }) {
  const words = text.split(" ");
  return (
    <p className="lit">
      {words.map((word, i) => (
        <span key={i} style={at(i)}>{word} </span>
      ))}
    </p>
  );
}

/** One mark for each test case; the ones it got right are filled. */
function Cases({ right, total }: { right: number; total: number }) {
  return (
    <span className="cases-row" aria-hidden="true">
      {Array.from({ length: total }, (_, i) => (
        <span key={i} style={at(i)} className={i < right ? "case is-right" : "case"} />
      ))}
    </span>
  );
}

function Diff({ text }: { text: string }) {
  return (
    <pre className="record-body">
      {text.split("\n").map((line, i) => (
        <span key={i} style={at(i)} className={/^\s*\+(?!\+)/.test(line) ? "diff-add" : /^\s*-(?!-)/.test(line) ? "diff-del" : undefined}>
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
    <article className="chapter" data-chapter data-reveal>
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
      <script dangerouslySetInnerHTML={{ __html: MOTION_SCRIPT }} />
      <Motion />
      <SiteNav />

      <main id="main">
        <section className="opening" data-scrub="pin" aria-labelledby="hero-title">
          <div className="opening-stage">
            <Trails />
            <div className="opening-copy">
              <h1 id="hero-title">
                <span className="rise"><span>Find what</span></span> <span className="rise"><span>broke first.</span></span>
              </h1>
              <p>
                Causivern follows an incident back to the change that started it, and shows you the record behind
                every step. Then it leaves a check that stops the same failure next time.
              </p>
              <div className="opening-actions">
                <a className="btn btn-sodium" href={demo}>
                  Watch an investigation
                </a>
                <a className="btn btn-glass" href="/signup">
                  Try your own incident
                </a>
              </div>
            </div>
            <p className="opening-cue" aria-hidden="true">Scroll to go back in time</p>
          </div>
        </section>

        <section className="statement" data-scrub="pin" aria-label="The problem">
          <Lit
            text={`An alert tells you where the damage showed up. It started somewhere else. This time it was one config change, ${story.minutes} minutes earlier, in a service that never raised an alert.`}
          />
        </section>

        <div className="guess" data-reveal>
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
          <h2 id="story-title" data-reveal className="rise"><span>From {clock(alert.observed_at!)} back to {clock(cause.observed_at!)}.</span></h2>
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
                <ul className="theories" data-reveal>
                  {hypotheses.map((item, i) => (
                    <li key={item.id} style={at(i)} className={`theory theory-${item.status}`}>
                      <span className="theory-status">{item.status === "supported" ? "Holds up" : item.status === "rejected" ? "Ruled out" : "Open"}</span>
                      <p><span className="theory-text">{item.statement}</span></p>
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
              <h2 id="decide-title">{story.seconds} seconds in, it stops and asks you.</h2>
              <p>
                Causivern proposes the smallest fix, says what could go wrong and how to undo it. It has no way to
                apply the change. That is up to you.
              </p>
            </div>
            <div className="slip" data-scrub="enter">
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

        {guard && (
          <section className="again" aria-labelledby="again-title">
            <h2 id="again-title" data-reveal className="rise"><span>Next time, it stops before the damage.</span></h2>
            <p>
              Most tools explain the last incident. Causivern also leaves a guard: a small check that runs before a new
              version goes live. Code tries it on this incident’s own records first. If it lets the failure through, or
              stops a version that works, you never see it.
            </p>
            <ol className="again-checks" data-reveal>
              {guard.checks.map((check, i) => (
                <li key={check.version} style={at(i)} className={`again-${check.result}`}>
                  <span>{GUARD_VERSION[check.version]}</span>
                  <strong>{GUARD_RESULT[check.result].label}</strong>
                </li>
              ))}
            </ol>
            <p className="again-foot">
              {guard.title}.
              {guard.minutes_before_alert
                ? ` In this incident it would have acted ${guard.minutes_before_alert} minutes before the alert.`
                : ""}
            </p>
          </section>
        )}

        <section className="showcase" aria-labelledby="showcase-title">
          <h2 id="showcase-title" data-reveal className="rise"><span>Everything you need to say yes or no.</span></h2>
          <div className="showcase-stage" data-scrub="enter">
            <div className="showcase-frame" inert>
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
          <dl className="race" data-reveal>
            <div>
              <dt>Causivern with free models</dt>
              <dd>
                <Cases right={live.root_correct} total={live.cases} />
                {live.root_correct} of {live.cases}
              </dd>
            </div>
            <div className="race-base">
              <dt>Its offline playbooks alone</dt>
              <dd>
                <Cases right={offline.root_correct} total={offline.cases} />
                {offline.root_correct} of {offline.cases}
              </dd>
            </div>
          </dl>
        </section>

        <section className="promises" aria-labelledby="promises-title">
          <h2 id="promises-title">Three things it will never do.</h2>
          <ul>
            <li data-reveal>
              <h3 className="rise"><span>Guess.</span></h3>
              <p>Code checks that each quote is really in the record. If the proof is missing, it says what it would need.</p>
            </li>
            <li data-reveal>
              <h3 className="rise"><span>Touch your systems.</span></h3>
              <p>Every tool is read-only, before and after approval. Secrets are masked before a model or a log sees them.</p>
            </li>
            <li data-reveal>
              <h3 className="rise"><span>Take orders from a log line.</span></h3>
              <p>Text in a record that reads like an instruction is set aside and reported, never followed.</p>
            </li>
          </ul>
        </section>

        <section className="closing" data-scrub="enter" aria-labelledby="closing-title">
          <img className="closing-photo" src="/images/interchange-night.webp" alt="" width={2000} height={1333} loading="lazy" />
          <h2 id="closing-title" data-reveal className="rise"><span>Now watch it work.</span></h2>
          <p className="closing-actions">
            <a className="btn btn-sodium" href="/demo">
              Open the demo
            </a>
            <a className="btn btn-glass" href="/signup">
              Create a free account
            </a>
          </p>
        </section>
      </main>

      <footer className="site-footer">
        <p>
          <a href="https://github.com/Harsha-code-per/causivern">Causivern is open source</a> under Apache 2.0. Every incident shown here is synthetic.
        </p>
        <p>Photo: highway interchange at night by Ishan (@seefromthesky) on Unsplash.</p>
      </footer>
    </div>
  );
}
