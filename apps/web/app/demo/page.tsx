import type { Metadata } from "next";
import { IncidentWorkspace } from "../../components/IncidentWorkspace";
import { readQuery, type SearchParams } from "../../lib/query";
import { loadWorkspace } from "../../lib/workspace";

export const metadata: Metadata = { title: "Sample incidents | Causivern" };

// Public page: always synthetic fixtures, never the live API, never a write.
export default async function DemoPage({ searchParams }: { searchParams: SearchParams }) {
  const query = await readQuery(searchParams);
  const result = await loadWorkspace(query.view, 0, "fixture");
  return <IncidentWorkspace result={result} query={{ ...query, offset: 0 }} basePath="/demo" section="demo" />;
}
