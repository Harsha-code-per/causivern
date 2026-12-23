"use client";

import { useEffect, useState } from "react";
import { Icon } from "./glyphs";

// Run telemetry from the recorded tool events. "Replay" steps through what actually ran,
// in order; it never invents progress. Live step streaming arrives with #85.
export type LaneEvent = {
  id: string;
  tool: string;
  status: "success" | "failure" | "denied" | "timeout";
  startedAt: string;
  finishedAt: string;
  evidence: number;
};

const STEP_MS = 520;

function positions(events: LaneEvent[]): number[] {
  const starts = events.map((e) => Date.parse(e.startedAt));
  const min = Math.min(...starts);
  const max = Math.max(...events.map((e) => Date.parse(e.finishedAt)));
  // Offline runs finish within the same millisecond; space them by order instead.
  if (!(max > min)) return events.map((_, i) => (events.length === 1 ? 50 : (i / (events.length - 1)) * 100));
  return starts.map((t) => ((t - min) / (max - min)) * 100);
}

export function TelemetryLane({ events }: { events: LaneEvent[] }) {
  const [shown, setShown] = useState(events.length);
  const playing = shown < events.length;

  useEffect(() => {
    if (!playing) return;
    const timer = setTimeout(() => setShown((n) => n + 1), STEP_MS);
    return () => clearTimeout(timer);
  }, [playing, shown]);

  if (events.length === 0) return <p className="lane-empty">No tool calls were recorded for this run.</p>;
  const x = positions(events);
  const last = events[events.length - 1];
  const step = shown > 0 ? events[shown - 1] : null;
  const totalMs = events.reduce((sum, e) => sum + Math.max(0, Date.parse(e.finishedAt) - Date.parse(e.startedAt)), 0);
  const failures = events.filter((e) => e.status !== "success").length;

  return (
    <div className="lane">
      <div className="lane-head">
        <p className="lane-title">
          Run telemetry
          <span className="lane-sub">
            {events.length} read-only tool calls, {failures} failed, {totalMs} ms of tool time
          </span>
        </p>
        <button
          type="button"
          className="btn btn-glass btn-small"
          onClick={() => setShown(0)}
          disabled={playing}
        >
          <Icon name="replay" />
          {playing ? "Replaying" : "Replay recorded run"}
        </button>
      </div>
      <div className="lane-track" aria-hidden="true">
        {events.map((event, i) => (
          <span
            key={event.id}
            className={`lane-tick lane-${event.status}${i < shown ? " is-on" : ""}${playing && i === shown - 1 ? " is-now" : ""}`}
            style={{ left: `${x[i]}%` }}
          />
        ))}
      </div>
      <p className="lane-now" role="status">
        {!playing
          ? `Last call: ${last.tool}, ${last.status}${last.evidence ? `, ${last.evidence} evidence record${last.evidence === 1 ? "" : "s"}` : ""}`
          : step
            ? `Step ${shown} of ${events.length}: ${step.tool}, ${step.status}`
            : "Replaying the recorded run"}
      </p>
    </div>
  );
}
