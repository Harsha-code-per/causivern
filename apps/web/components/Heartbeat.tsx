"use client";

import { useEffect, useState } from "react";
import type { ConnectionStatus } from "./AppShell";

// Live API heartbeat: real round trips through the reviewer-only /api/health proxy.
const INTERVAL_MS = 15_000;

type Beat = { ok: boolean; latencyMs: number | null; at: number };

export function Heartbeat({ initial }: { initial: ConnectionStatus }) {
  const [beat, setBeat] = useState<Beat | null>(null);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (initial === "sample") return;
    let cancelled = false;
    const check = async () => {
      try {
        const res = await fetch("/api/health", { cache: "no-store" });
        const body = (await res.json()) as { ok?: boolean; latencyMs?: number | null };
        if (!cancelled) setBeat({ ok: res.ok && body.ok === true, latencyMs: body.latencyMs ?? null, at: Date.now() });
      } catch {
        if (!cancelled) setBeat({ ok: false, latencyMs: null, at: Date.now() });
      }
    };
    void check();
    const poll = setInterval(check, INTERVAL_MS);
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => {
      cancelled = true;
      clearInterval(poll);
      clearInterval(tick);
    };
  }, [initial]);

  if (initial === "sample") {
    return (
      <p className="beat tone-warn">
        <span className="dot" aria-hidden="true" />
        <span>Sample data</span>
      </p>
    );
  }
  const ok = beat ? beat.ok : initial === "live";
  const ago = beat ? Math.max(0, Math.round((now - beat.at) / 1000)) : null;
  return (
    <p className={`beat ${ok ? "tone-live beat-live" : "tone-fault"}`}>
      <span className="dot" aria-hidden="true" />
      <span>
        {ok ? "API live" : "API not answering"}
        {beat?.latencyMs != null && <span className="beat-meta">{beat.latencyMs} ms, {ago} s ago</span>}
      </span>
    </p>
  );
}
