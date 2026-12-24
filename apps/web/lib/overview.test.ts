import test from "node:test";
import assert from "node:assert/strict";
import type { ApprovalPackage, Run } from "./contracts.generated.ts";
import { buildOverview } from "./overview.ts";

type Shape = { id: string; state?: string; severity?: string; outcome?: string; cls?: string; confidence?: number; proven?: boolean };

const pkg = ({ id, state = "awaiting_review", severity = "low", outcome = "incident", cls = "pipeline", confidence, proven = true }: Shape) =>
  ({
    incident: { id, signals: [{ summary: `alert ${id}` }] },
    run: { state },
    classification: { severity, outcome, failure_class: cls },
    diagnosis: confidence === undefined ? null : { confidence, root_cause: proven ? { statement: "x" } : null },
  }) as unknown as ApprovalPackage;

test("the queue is most severe first and follows the latest run state", () => {
  const packages = [pkg({ id: "a" }), pkg({ id: "b", severity: "critical" }), pkg({ id: "c", severity: "high" })];
  const latest = { c: { state: "approved" } } as unknown as Record<string, Run>;
  const view = buildOverview(packages, latest);
  assert.deepEqual(view.waiting.map((p) => p.incident.id), ["b", "a"]);
  assert.equal(view.decided, 1);
});

test("a running investigation has no result yet, so it is counted only as running", () => {
  const view = buildOverview([pkg({ id: "a", state: "investigating", confidence: 0 })], {});
  assert.equal(view.running, 1);
  assert.deepEqual([view.named, view.withheld, view.dots.length, view.classes.length], [0, 0, 0, 0]);
});

test("withheld causes and false alarms are never counted as named causes", () => {
  const view = buildOverview(
    [pkg({ id: "a", confidence: 0.9 }), pkg({ id: "b", confidence: 0.3, proven: false }), pkg({ id: "c", outcome: "false_alarm" })],
    {},
  );
  assert.deepEqual([view.named, view.withheld, view.falseAlarms], [1, 1, 1]);
});

test("dots with nearly equal confidence are stacked, not hidden behind each other", () => {
  const view = buildOverview([0.9, 0.9, 0.91, 0.5].map((confidence, i) => pkg({ id: String(i), confidence })), {});
  assert.deepEqual(view.dots.map((dot) => dot.row), [0, 0, 1, 2]);
});
