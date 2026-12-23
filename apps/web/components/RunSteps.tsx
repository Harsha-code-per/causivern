"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { followRun, readableSteps, type RunUpdate, type Step } from "../lib/run-progress";

const seconds = (events: readonly Step[], at: Step) =>
  Math.max(0, (Date.parse(at.occurred_at) - Date.parse(events[0].occurred_at)) / 1000);

function Steps({ events, all = events }: { events: readonly Step[]; all?: readonly Step[] }) {
  return (
    <ol className="steps">
      {events.map((event) => (
        <li key={event.sequence} className={`step-${event.kind}`}>
          <time>{seconds(all, event).toFixed(1)} s</time>
          <p>{event.summary}</p>
        </li>
      ))}
    </ol>
  );
}

/** A live investigation: shows each step as the API records it, then opens the result. */
export function RunProgress({ runId }: { runId: string }) {
  const router = useRouter();
  const [update, setUpdate] = useState<RunUpdate>({ events: [], state: "investigating", problem: null });

  useEffect(
    () =>
      followRun(document, runId, (next) => {
        setUpdate(next);
        if (next.state !== "investigating") router.refresh();
      }),
    [runId, router],
  );

  const done = update.state !== "investigating";
  return (
    <section className="panel watch" aria-labelledby="progress-title">
      <div className="watch-head">
        <h2 id="progress-title" className="panel-title" role="status">
          {done ? "Finished. Opening the result." : "Investigating now"}
        </h2>
        <p>Read-only. Usually under a minute.</p>
      </div>
      {update.problem && <p role="alert" className="retry-note">{update.problem}</p>}
      <Steps events={readableSteps(update.events)} all={update.events} />
      {!done && <span className="loading-bar" aria-hidden="true" />}
    </section>
  );
}

const SPEED = 0.35;
const MAX_WAIT_MS = 1_400;
const MIN_WAIT_MS = 180;

/** Replays a recorded run step by step. Long waits for a model are shortened. */
export function RunReplay({ events: recorded }: { events: Step[] }) {
  const events = useMemo(() => readableSteps(recorded), [recorded]);
  const [shown, setShown] = useState<number | null>(null);
  const playing = shown !== null && shown < events.length;

  useEffect(() => {
    if (shown === null || shown >= events.length) return;
    const gap = shown === 0 ? 0 : (seconds(events, events[shown]) - seconds(events, events[shown - 1])) * 1000 * SPEED;
    const timer = setTimeout(() => setShown(shown + 1), Math.min(MAX_WAIT_MS, Math.max(MIN_WAIT_MS, gap)));
    return () => clearTimeout(timer);
  }, [events, shown]);

  if (events.length < 2) return null;
  const total = seconds(events, events[events.length - 1]);
  return (
    <section className="panel watch" aria-labelledby="replay-title">
      <div className="watch-head">
        <div>
          <h2 id="replay-title" className="panel-title">Watch the investigation</h2>
          <p>
            {events.length} recorded steps, {total.toFixed(0)} seconds in real time.
          </p>
        </div>
        <button type="button" className="btn btn-sodium" disabled={playing} onClick={() => setShown(0)}>
          {playing ? "Playing" : shown === null ? "Play" : "Play again"}
        </button>
      </div>
      {shown !== null && (
        <div className="watch-scroll" ref={(node) => node?.scrollTo({ top: node.scrollHeight })} tabIndex={0} role="region" aria-label="Recorded steps">
          <Steps events={events.slice(0, shown)} all={events} />
        </div>
      )}
    </section>
  );
}
