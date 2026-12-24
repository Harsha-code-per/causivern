import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { IncidentWorkspace } from "../../components/IncidentWorkspace";
import { SignedOutError, callerFor } from "../../lib/api";
import { readQuery, type SearchParams } from "../../lib/query";
import { loadWorkspace, type WorkspaceResult } from "../../lib/workspace";

export const dynamic = "force-dynamic";

export default async function WorkspacePage({ searchParams }: { searchParams: SearchParams }) {
  // proxy.ts already guards this route; checking here keeps it closed if the proxy changes.
  const caller = callerFor(await headers());
  if (caller.hasConfig && !caller.config) redirect("/signin");
  const query = await readQuery(searchParams);
  let result: WorkspaceResult | null = null;
  try {
    result = await loadWorkspace(query.view, query.offset, caller.config);
  } catch (error) {
    if (!(error instanceof SignedOutError)) throw error;
  }
  if (!result) redirect("/signin?error=ended");
  return <IncidentWorkspace result={result} query={query} basePath="/workspace" section="incidents" />;
}
