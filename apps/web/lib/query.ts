import { RUN_STATE_LABEL, firstParam } from "./view.ts";

export type SearchParams = Promise<Record<string, string | string[] | undefined>>;

/** Read the workspace query once, rejecting malformed offsets and unknown states. */
export async function readQuery(searchParams: SearchParams) {
  const params = await searchParams;
  const state = firstParam(params.state);
  const offsetText = firstParam(params.offset) ?? "0";
  return {
    view: firstParam(params.view),
    incident: firstParam(params.incident),
    tab: firstParam(params.tab),
    state: state && Object.hasOwn(RUN_STATE_LABEL, state) ? state : undefined,
    offset: /^\d{1,8}$/.test(offsetText) ? Number(offsetText) : 0,
  };
}
