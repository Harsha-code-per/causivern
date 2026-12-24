import { headers } from "next/headers";
import { AppShell } from "../../components/AppShell";
import { IncidentWorkspace } from "../../components/IncidentWorkspace";
import { getApiConfig } from "../../lib/api";
import { readQuery, type SearchParams } from "../../lib/query";
import { webAuthStatus } from "../../lib/web-auth";
import { loadWorkspace } from "../../lib/workspace";

export const dynamic = "force-dynamic";

export default async function WorkspacePage({ searchParams }: { searchParams: SearchParams }) {
  // proxy.ts already guards this route; checking here keeps it closed if the proxy changes.
  if (getApiConfig() && webAuthStatus((await headers()).get("authorization")) !== 200) {
    return (
      <AppShell section="incidents">
        <main id="main" className="page page-narrow">
          <h1 className="page-title">Reviewer sign-in required</h1>
        </main>
      </AppShell>
    );
  }
  const query = await readQuery(searchParams);
  const result = await loadWorkspace(query.view, query.offset);
  return <IncidentWorkspace result={result} query={query} basePath="/workspace" section="incidents" />;
}
