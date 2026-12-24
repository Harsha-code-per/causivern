// Dashboard numbers, computed only from the packages on the page. No React, so it is tested directly.
import type { ApprovalPackage, Run } from "./contracts.generated";

export type Overview = {
  total: number;
  waiting: ApprovalPackage[];
  running: number;
  decided: number;
  named: number;
  withheld: number;
  falseAlarms: number;
  classes: { name: string; count: number }[];
  dots: { id: string; title: string; confidence: number; named: boolean; row: number }[];
};

const SEVERITY_ORDER = ["critical", "high", "medium", "low", "unknown"];
/** Dots closer than this share of the axis are stacked instead of drawn over each other. */
const DOT_WIDTH = 0.035;

export function buildOverview(packages: readonly ApprovalPackage[], latestRuns: Record<string, Run>): Overview {
  const stateOf = (pkg: ApprovalPackage) => (latestRuns[pkg.incident.id] ?? pkg.run).state;
  const settled = packages.filter((pkg) => stateOf(pkg) !== "investigating");
  const rank = (pkg: ApprovalPackage) => SEVERITY_ORDER.indexOf(pkg.classification?.severity ?? "unknown");
  const falseAlarms = settled.filter((pkg) => pkg.classification?.outcome === "false_alarm");
  const incidents = settled.filter((pkg) => pkg.classification?.outcome !== "false_alarm");
  const named = incidents.filter((pkg) => pkg.diagnosis?.root_cause);

  const classes = new Map<string, number>();
  for (const pkg of incidents) {
    const name = pkg.classification?.failure_class ?? "unknown";
    classes.set(name, (classes.get(name) ?? 0) + 1);
  }

  const dots: Overview["dots"] = [];
  const measured = incidents
    .filter((pkg) => pkg.diagnosis)
    .sort((a, b) => a.diagnosis!.confidence - b.diagnosis!.confidence);
  for (const pkg of measured) {
    const confidence = pkg.diagnosis!.confidence;
    const near = new Set(dots.filter((dot) => Math.abs(dot.confidence - confidence) < DOT_WIDTH).map((dot) => dot.row));
    let row = 0;
    while (near.has(row)) row += 1;
    dots.push({
      id: pkg.incident.id,
      title: pkg.incident.signals[0]?.summary ?? "Untitled incident",
      confidence,
      named: Boolean(pkg.diagnosis!.root_cause),
      row,
    });
  }

  return {
    total: packages.length,
    waiting: settled.filter((pkg) => stateOf(pkg) === "awaiting_review").sort((a, b) => rank(a) - rank(b)),
    running: packages.length - settled.length,
    decided: settled.filter((pkg) => ["approved", "rejected"].includes(stateOf(pkg))).length,
    named: named.length,
    withheld: incidents.length - named.length,
    falseAlarms: falseAlarms.length,
    classes: [...classes].map(([name, count]) => ({ name, count })).sort((a, b) => b.count - a.count || a.name.localeCompare(b.name)),
    dots,
  };
}
