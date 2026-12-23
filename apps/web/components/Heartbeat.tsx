"use client";

import { useEffect, useRef, useState } from "react";
import { startHeartbeat, type Beat } from "../lib/heartbeat";
import type { ConnectionStatus } from "./AppShell";

async function request(signal: AbortSignal): Promise<Beat> {
  const res = await fetch("/api/health", { cache: "no-store", signal });
  const body = (await res.json()) as { ok?: boolean; latencyMs?: number | null };
  return { ok: res.ok && body.ok === true, latencyMs: body.latencyMs ?? null };
}

export function Heartbeat({ initial }: { initial: ConnectionStatus }) {
  const [beat, setBeat] = useState<Beat | null>(null);
  const check = useRef<() => void>(() => {});

  useEffect(() => {
    if (initial === "sample") return;
    const running = startHeartbeat(document, request, setBeat);
    check.current = running.check;
    return running.stop;
  }, [initial]);

  if (initial === "sample") {
    return (
      <p className="beat tone-warn" title="Sample data">
        <span className="dot" aria-hidden="true" />
        <span className="rail-label">Sample data</span>
      </p>
    );
  }
  const ok = beat ? beat.ok : initial === "live";
  return (
    <button
      type="button"
      className={`beat ${ok ? "tone-live" : "tone-fault"}`}
      title="Check the API again"
      onClick={() => check.current()}
    >
      <span className="dot" aria-hidden="true" />
      <span className="rail-label">
        {ok ? "API live" : "API not answering"}
        {beat?.latencyMs != null && <span className="beat-meta">{beat.latencyMs} ms</span>}
      </span>
    </button>
  );
}
