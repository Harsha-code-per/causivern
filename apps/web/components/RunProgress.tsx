"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  POLL_INTERVAL_MS,
  STEP_LABEL,
  STEP_ORDER,
  buildAnnouncement,
  deriveStepStatuses,
  isBudgetOrPartialEvent,
  isFinalRunState,
  mergeEvents,
  shouldContinuePolling,
  type ProgressEvent,
} from "../lib/run-progress";

type RunProgressProps = {
  mode: "live" | "fixture";
  runId: string;
  initialState: string;
  revision: number;
};

const STATUS_WORD: Record<string, string> = {
  pending: "Pending",
  active: "In progress",
  done: "Done",
  partial: "Partial",
};

export function RunProgress({
  mode,
  runId,
  initialState,
  revision,
}: RunProgressProps) {
  const router = useRouter();
  const [runState, setRunState] = useState(initialState);
  const [events, setEvents] = useState<ProgressEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [announcement, setAnnouncement] = useState("");
  const activeRunRef = useRef(runId);
  const cursorRef = useRef(0);
  const eventsRef = useRef<ProgressEvent[]>([]);
  const stateRef = useRef(initialState);
  const failedRef = useRef(false);
  const sigRef = useRef("");
  const attemptsRef = useRef(0);
  const refreshedFinalRef = useRef(false);

  useEffect(() => {
    activeRunRef.current = runId;
    cursorRef.current = 0;
    eventsRef.current = [];
    stateRef.current = initialState;
    failedRef.current = false;
    sigRef.current = "";
    attemptsRef.current = 0;
    refreshedFinalRef.current = isFinalRunState(initialState);
    setRunState(initialState);
    setEvents([]);
    setError(null);
    setAnnouncement("");

    if (mode !== "live") return;

    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let inFlight: AbortController | null = null;

    async function pollOnce() {
      if (cancelled || activeRunRef.current !== runId) return;
      inFlight?.abort();
      const controller = new AbortController();
      inFlight = controller;
      const currentState = stateRef.current;
      let nextState = currentState;
      let failed = false;

      try {
        const afterQuery = cursorRef.current > 0 ? `?after=${cursorRef.current}` : "";
        const [evRes, runRes] = await Promise.all([
          fetch(`/api/runs/${encodeURIComponent(runId)}/events${afterQuery}`, {
            cache: "no-store",
            signal: controller.signal,
          }),
          isFinalRunState(currentState)
            ? Promise.resolve(null)
            : fetch(`/api/runs/${encodeURIComponent(runId)}`, {
                cache: "no-store",
                signal: controller.signal,
              }),
        ]);
        if (cancelled || activeRunRef.current !== runId) return;
        if (!evRes.ok) {
          failed = true;
          setError("Could not load run progress events.");
        } else {
          const incoming = (await evRes.json()) as ProgressEvent[];
          if (Array.isArray(incoming) && incoming.length > 0) {
            const merged = mergeEvents(eventsRef.current, incoming);
            eventsRef.current = merged.events;
            cursorRef.current = merged.cursor;
            setEvents(merged.events);
          }
        }
        if (runRes !== null) {
          if (!runRes.ok) {
            failed = true;
            setError("Could not refresh run status.");
          } else {
            const updated = (await runRes.json()) as { state?: string };
            if (typeof updated.state === "string") {
              nextState = updated.state;
              stateRef.current = updated.state;
              setRunState(updated.state);
            }
          }
        }
      } catch (err) {
        if ((err as { name?: string })?.name === "AbortError") return;
        failed = true;
        if (!cancelled && activeRunRef.current === runId) {
          setError("Network error while checking investigation progress.");
        }
      }

      if (cancelled || activeRunRef.current !== runId) return;
      failedRef.current = failed;

      const notice = buildAnnouncement(sigRef.current, nextState, eventsRef.current);
      sigRef.current = notice.signature;
      if (notice.message) setAnnouncement(notice.message);

      if (isFinalRunState(nextState) && !refreshedFinalRef.current) {
        refreshedFinalRef.current = true;
        router.refresh();
      }

      attemptsRef.current += 1;
      const hidden = typeof document !== "undefined" && document.hidden;
      if (
        shouldContinuePolling({
          runState: nextState,
          hidden,
          failed,
          attempts: attemptsRef.current,
        })
      ) {
        timer = setTimeout(() => {
          timer = null;
          void pollOnce();
        }, POLL_INTERVAL_MS);
      }
    }

    function onVisibilityChange() {
      if (document.hidden && timer !== null) {
        clearTimeout(timer);
        timer = null;
      } else if (
        !document.hidden &&
        !cancelled &&
        timer === null &&
        shouldContinuePolling({
          runState: stateRef.current,
          hidden: false,
          failed: failedRef.current,
          attempts: attemptsRef.current,
        })
      ) {
        void pollOnce();
      }
    }

    void pollOnce();
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      cancelled = true;
      inFlight?.abort();
      if (timer !== null) clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [mode, runId, revision, initialState, router]);

  if (mode !== "live") return null;

  const steps = deriveStepStatuses(events, runState);
  const warnings = events.filter(isBudgetOrPartialEvent);

  return (
    <section aria-labelledby="progress-title" className="run-progress">
      <div className="progress-head">
        <h2 id="progress-title" className="section-title">
          Investigation progress
        </h2>
        <span className="progress-meta">
          {isFinalRunState(runState) ? "Run finished" : "Updating live"}
        </span>
      </div>
      <ol className="progress-steps">
        {STEP_ORDER.map((step) => {
          const st = steps[step];
          return (
            <li key={step} className={`progress-step progress-${st}`}>
              <span className="progress-step-name">{STEP_LABEL[step]}</span>
              <span className="progress-step-status">{STATUS_WORD[st]}</span>
            </li>
          );
        })}
      </ol>
      {warnings.length > 0 && (
        <ul className="progress-warnings" aria-label="Budget and partial-result notices">
          {warnings.map((w) => (
            <li key={w.sequence}>{w.summary}</li>
          ))}
        </ul>
      )}
      {error && <p role="alert" className="review-notice">{error}</p>}
      <p role="status" aria-live="polite" aria-atomic="true" className="visually-hidden">
        {announcement}
      </p>
    </section>
  );
}
