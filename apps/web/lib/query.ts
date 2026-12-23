import { firstParam } from "./view";

export type SearchParams = Promise<Record<string, string | string[] | undefined>>;

/** Read the workspace query once, rejecting malformed offsets. */
export async function readQuery(searchParams: SearchParams) {
  const params = await searchParams;
  const offsetText = firstParam(params.offset) ?? "0";
  return {
    view: firstParam(params.view),
    incident: firstParam(params.incident),
    tab: firstParam(params.tab),
    state: firstParam(params.state),
    offset: /^\d{1,8}$/.test(offsetText) ? Number(offsetText) : 0,
  };
}
