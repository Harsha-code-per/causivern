// Wakes the free API host while a visitor is still reading a public page, so the live
// workspace answers when they reach it. The host sleeps after 15 idle minutes and needs up to
// a minute to start. This asks until it answers, then goes quiet, so it can sleep again.
export type WakeState = "waking" | "ready" | "sample" | "down";

type Page = Pick<Document, "visibilityState" | "addEventListener" | "removeEventListener">;

const RETRY_MS = 4_000;
const GIVE_UP_MS = 120_000;
/** A visitor who returns after this long may find the host asleep again. */
const STALE_MS = 10 * 60_000;

let knock: Promise<unknown> | null = null;

/** Asks this site whether the API host is up. The host's gateway refuses wake-up calls from
 *  cloud servers such as this site's own, so while it sleeps the visitor's browser knocks too.
 *  The knock carries nothing, and its answer cannot be read. */
export async function askHost(signal: AbortSignal, send: typeof fetch = fetch): Promise<"waking" | "ready" | "sample"> {
  const response = await send("/api/wake", { cache: "no-store", signal });
  const { state, host } = (await response.json()) as { state?: string; host?: string };
  if (state === "ready" || state === "sample") return state;
  if (host) {
    knock ??= send(host, {
      mode: "no-cors",
      credentials: "omit",
      referrerPolicy: "no-referrer",
      cache: "no-store",
      signal: AbortSignal.timeout(60_000),
    })
      .catch(() => null)
      .finally(() => {
        knock = null;
      });
  }
  return "waking";
}

export function startWake(
  page: Page,
  ask: (signal: AbortSignal) => Promise<"waking" | "ready" | "sample">,
  onState: (state: WakeState) => void,
  now: () => number = Date.now,
): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let pending: AbortController | null = null;
  let began = now();
  let settledAt: number | null = null;

  const attempt = async () => {
    const current = new AbortController();
    pending = current;
    const answer = await ask(current.signal).catch(() => "waking" as const);
    if (current.signal.aborted) return;
    pending = null;
    const state = answer === "waking" && now() - began >= GIVE_UP_MS ? "down" : answer;
    onState(state);
    if (state === "waking") timer = setTimeout(attempt, RETRY_MS);
    else settledAt = now();
  };
  const pause = () => {
    clearTimeout(timer);
    pending?.abort();
    pending = null;
  };
  const onVisibility = () => {
    pause();
    if (page.visibilityState !== "visible") return;
    if (settledAt !== null && now() - settledAt < STALE_MS) return;
    settledAt = null;
    began = now();
    void attempt();
  };

  page.addEventListener("visibilitychange", onVisibility);
  if (page.visibilityState === "visible") void attempt();
  return () => {
    page.removeEventListener("visibilitychange", onVisibility);
    pause();
  };
}
