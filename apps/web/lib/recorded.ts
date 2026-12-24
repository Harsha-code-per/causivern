// Recorded agent runs (scripts/generate_recorded_runs.py). Server-only: the JSON is large.
import type { ApprovalPackage, RunEvent } from "./contracts.generated";
import data from "./recorded-runs.json";

export type RunStep = Pick<RunEvent, "sequence" | "occurred_at" | "kind" | "summary">;
export type RecordedRun = { name: string; package: ApprovalPackage; events: RunStep[] };

export const RECORDED = data as unknown as RecordedRun[];

export function recordedByRun(runId: string): RecordedRun | undefined {
  return RECORDED.find((run) => run.package.run.id === runId);
}

/** Wall-clock seconds from the first to the last recorded step. */
export function secondsTaken(events: readonly RunStep[]): number {
  if (events.length < 2) return 0;
  return (Date.parse(events[events.length - 1].occurred_at) - Date.parse(events[0].occurred_at)) / 1000;
}
