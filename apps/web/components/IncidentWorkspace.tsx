// Incident list and detail, shared by the reviewer workspace and the public sample demo.
import { PAGE_SIZE } from "../lib/api";
import type { ApprovalPackage, Run, RunState } from "../lib/contracts.generated";
import { RUN_STATE_LABEL, failureClassLabel } from "../lib/view";
import type { WorkspaceResult } from "../lib/workspace";
import { AppShell, type RecentItem, type ShellSection } from "./AppShell";
import { AutoRetry } from "./AutoRetry";
import { BundleUpload } from "./BundleUpload";
import { Overview } from "./Overview";
import { RunProgress, RunReplay } from "./RunSteps";
import { recordedByRun } from "../lib/recorded";
import { IncidentDetail, parseTab, type TabId } from "./incident";
import { SeverityGlyph, StateDot } from "./glyphs";
import { StartRunButton } from "./StartRunButton";

/** How many incidents the sidebar lists. */
const RECENT = 8;

type Query = { incident?: string; tab?: string; state?: string; offset: number };

function link(basePath: string, params: Record<string, string | number | undefined>, hash?: string): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== "" && !(key === "offset" && value === 0)) query.set(key, String(value));
  }
  const text = query.toString();
  return `${basePath}${text ? `?${text}` : ""}${hash ? `#${hash}` : ""}`;
}

function IncidentList({
  basePath,
  packages,
  latestRuns,
  state,
  offset,
}: {
  basePath: string;
  packages: ApprovalPackage[];
  latestRuns: Record<string, Run>;
  state: string | undefined;
  offset: number;
}) {
  const runOf = (pkg: ApprovalPackage) => latestRuns[pkg.incident.id] ?? pkg.run;
  const counts = new Map<RunState, number>();
  for (const pkg of packages) counts.set(runOf(pkg).state, (counts.get(runOf(pkg).state) ?? 0) + 1);
  const shown = state ? packages.filter((pkg) => runOf(pkg).state === state) : packages;
  return (
    <>
      <nav aria-label="Filter by status" className="filters glass">
        <a href={link(basePath, { offset })} className="filter" aria-current={!state ? "page" : undefined}>
          All <span className="filter-count">{packages.length}</span>
        </a>
        {[...counts].map(([value, count]) => (
          <a
            key={value}
            href={link(basePath, { state: value, offset })}
            className="filter"
            aria-current={state === value ? "page" : undefined}
          >
            {RUN_STATE_LABEL[value]} <span className="filter-count">{count}</span>
          </a>
        ))}
      </nav>
      {shown.length === 0 ? (
        <p className="prose">No incidents have this status on this page.</p>
      ) : (
        <ol className="incident-list glass">
          {shown.map((pkg) => {
            const run = runOf(pkg);
            const cls = pkg.classification;
            return (
              <li key={pkg.incident.id}>
                <a href={link(basePath, { incident: pkg.incident.id, offset })} className="incident-row">
                  <SeverityGlyph severity={cls?.severity ?? "unknown"} showLabel={false} />
                  <span className="incident-main">
                    <span className="incident-title">{pkg.incident.signals[0]?.summary ?? "Untitled incident"}</span>
                    <span className="incident-sub">
                      {pkg.diagnosis?.root_cause?.statement ?? cls?.rationale ?? "No diagnosis yet"}
                    </span>
                  </span>
                  <span className="incident-class">{cls ? failureClassLabel(cls.failure_class) : "Unclassified"}</span>
                  <span className="incident-state">
                    <StateDot state={run.state} />
                  </span>
                </a>
              </li>
            );
          })}
        </ol>
      )}
    </>
  );
}

export function IncidentWorkspace({
  result,
  query,
  basePath,
  section,
}: {
  result: WorkspaceResult;
  query: Query;
  basePath: string;
  section: ShellSection;
}) {
  const { offset } = query;
  const live = result.mode === "live";
  const status = result.status === "error" && live ? "unreachable" : live ? "live" : "sample";
  const paging = result.page && (
    <nav aria-label="Incident pages" className="paging">
      {result.page.offset > 0 && (
        <a className="btn btn-secondary" href={link(basePath, { offset: Math.max(0, result.page.offset - PAGE_SIZE) })}>
          Previous incidents
        </a>
      )}
      {result.page.hasMore && (
        <a className="btn btn-secondary" href={link(basePath, { offset: result.page.offset + PAGE_SIZE })}>
          Next incidents
        </a>
      )}
      {result.page.unavailable.length > 0 && (
        <ul className="unstarted-list">
          {result.page.unavailable.map(({ incident, status: s }) => (
            <li key={incident.id} className="unstarted-item">
              <span>
                {incident.signals[0]?.summary ?? incident.id}: {s === "unstarted" ? "no investigation run yet" : "unavailable"}
              </span>
              {s === "unstarted" && live && <StartRunButton incidentId={incident.id} offset={offset} />}
            </li>
          ))}
        </ul>
      )}
    </nav>
  );

  if (result.status !== "ready") {
    // Incidents that nobody has started are not an outage: retrying would not change them.
    const missing = result.page?.unavailable ?? [];
    const unstarted = missing.length > 0 && missing.every((item) => item.status === "unstarted");
    return (
      <AppShell section={section} status={status}>
        <main id="main" className="page page-narrow" tabIndex={-1}>
          <h1 className="page-title">{unstarted ? "Nothing investigated yet" : result.status === "error" ? "Incidents unavailable" : "No incidents yet"}</h1>
          {result.status === "error" && <p role={unstarted ? "status" : "alert"} className="prose">{result.message}</p>}
          {result.status === "error" && live && !unstarted && <AutoRetry />}
          {paging}
          {live ? (
            <BundleUpload heading="Or use your own incident" samples offset={offset} />
          ) : (
            result.status === "empty" && <p className="prose">Connect the live API to upload incident bundles and start investigations.</p>
          )}
        </main>
      </AppShell>
    );
  }

  const recent: RecentItem[] = result.packages.slice(0, RECENT).map((pkg) => ({
    id: pkg.incident.id,
    href: link(basePath, { incident: pkg.incident.id, offset }),
    title: pkg.incident.signals[0]?.summary ?? "Untitled incident",
    current: pkg.incident.id === query.incident,
  }));
  const selected = query.incident ? result.packages.find((pkg) => pkg.incident.id === query.incident) : undefined;

  if (query.incident && !selected) {
    return (
      <AppShell section={section} status={status} recent={recent}>
        <main id="main" className="page page-narrow" tabIndex={-1}>
          <h1 className="page-title">Incident not found on this page</h1>
          {paging}
          <a className="btn btn-secondary" href={link(basePath, { offset })}>Back to all incidents</a>
        </main>
      </AppShell>
    );
  }

  if (selected) {
    const run = result.latestRuns[selected.incident.id] ?? selected.run;
    if (live && run.state === "investigating") {
      return (
        <AppShell section={section} status={status} recent={recent} skipLabel="Skip to investigation">
          <main id="main" className="page page-narrow" tabIndex={-1}>
            <p className="crumb">
              <a href={link(basePath, { offset })}>All incidents</a>
            </p>
            <h1 className="page-title">{selected.incident.signals[0]?.summary ?? "Investigating"}</h1>
            <RunProgress runId={run.id} />
          </main>
        </AppShell>
      );
    }
    const recording = live ? undefined : recordedByRun(run.id);
    const tab: TabId = parseTab(query.tab);
    const href = (t: TabId, hash?: string) =>
      link(basePath, { incident: selected.incident.id, tab: t === "summary" ? undefined : t, offset }, hash);
    return (
      <AppShell section={section} status={status} recent={recent} skipLabel="Skip to investigation">
        <main id="main" className="page" tabIndex={-1}>
          {result.notice && <p role="status" className="review-notice">{result.notice}</p>}
          <p className="crumb">
            <a href={link(basePath, { offset })}>All incidents</a>
          </p>
          {recording && tab === "summary" && <RunReplay events={recording.events} />}
          <IncidentDetail
            pkg={selected}
            run={run}
            mode={result.mode}
            tab={tab}
            href={href}
          />
        </main>
      </AppShell>
    );
  }

  return (
    <AppShell section={section} status={status} recent={recent}>
      <main id="main" className="page" tabIndex={-1}>
        <div className="page-head">
          <h1 className="page-title">{live ? "Incidents" : "Demo incidents"}</h1>
          <p className="prose">
            {live
              ? "Each incident shows its latest investigation. Open one to review the evidence and record your decision."
              : "Synthetic incidents that Causivern investigated with free models. Open one to watch the run and check its evidence."}
            {!live && <> To investigate your own, <a href="/signup">create a free account</a>.</>}
          </p>
        </div>
        {result.notice && <p role="status" className="review-notice">{result.notice}</p>}
        <Overview
          packages={result.packages}
          latestRuns={result.latestRuns}
          hrefFor={(incident) => link(basePath, { incident, offset })}
        />
        <div className={live ? "list-layout list-layout-side" : "list-layout"}>
          <div>
            <IncidentList
              basePath={basePath}
              packages={result.packages}
              latestRuns={result.latestRuns}
              state={query.state}
              offset={offset}
            />
            {paging}
          </div>
          {live && <BundleUpload heading="Add an incident bundle" compact offset={offset} />}
        </div>
      </main>
    </AppShell>
  );
}
