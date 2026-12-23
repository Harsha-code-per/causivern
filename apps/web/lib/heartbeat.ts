// When the reviewer console asks the API whether it is up. Never on a timer: the free
// host must be able to sleep. One check when the page is first seen, one when the reviewer
// returns after STALE_MS, and one when they ask.
export type Beat = { ok: boolean; latencyMs: number | null };

type Page = Pick<Document, "visibilityState" | "addEventListener" | "removeEventListener">;

const STALE_MS = 60_000;

export function startHeartbeat(
  page: Page,
  request: (signal: AbortSignal) => Promise<Beat>,
  onBeat: (beat: Beat) => void,
  now: () => number = Date.now,
): { check: () => void; stop: () => void } {
  let pending: AbortController | null = null;
  let last = Number.NEGATIVE_INFINITY;

  const check = () => {
    if (pending || page.visibilityState !== "visible") return;
    const current = new AbortController();
    pending = current;
    const finish = (beat: Beat) => {
      if (current.signal.aborted) return;
      pending = null;
      last = now();
      onBeat(beat);
    };
    request(current.signal).then(finish, () => finish({ ok: false, latencyMs: null }));
  };
  const cancel = () => {
    pending?.abort();
    pending = null;
  };
  const onVisibility = () => {
    if (page.visibilityState !== "visible") cancel();
    else if (now() - last >= STALE_MS) check();
  };

  page.addEventListener("visibilitychange", onVisibility);
  check();
  return {
    check,
    stop: () => {
      page.removeEventListener("visibilitychange", onVisibility);
      cancel();
    },
  };
}
