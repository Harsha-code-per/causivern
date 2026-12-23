// Read-only tool calls of one run, placed by when each started.
export type LaneEvent = {
  id: string;
  tool: string;
  status: "success" | "failure" | "denied" | "timeout";
  startedAt: string;
  finishedAt: string;
  evidence: number;
};

function positions(events: LaneEvent[]): number[] {
  const starts = events.map((e) => Date.parse(e.startedAt));
  const min = Math.min(...starts);
  const max = Math.max(...events.map((e) => Date.parse(e.finishedAt)));
  // Offline runs finish within the same millisecond; space them by order instead.
  if (!(max > min)) return events.map((_, i) => (events.length === 1 ? 50 : (i / (events.length - 1)) * 100));
  return starts.map((t) => ((t - min) / (max - min)) * 100);
}

export function TelemetryLane({ events }: { events: LaneEvent[] }) {
  if (events.length === 0) return <p className="lane-empty">No tool calls were recorded for this run.</p>;
  const x = positions(events);
  const last = events[events.length - 1];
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
      </div>
      <div className="lane-track" aria-hidden="true">
        {events.map((event, i) => (
          <span
            key={event.id}
            className={`lane-tick lane-${event.status} is-on`}
            style={{ left: `${x[i]}%` }}
          />
        ))}
      </div>
      <p className="lane-now">
        Last call: {last.tool}, {last.status}
        {last.evidence > 0 && `, ${last.evidence} evidence record${last.evidence === 1 ? "" : "s"}`}
      </p>
    </div>
  );
}
