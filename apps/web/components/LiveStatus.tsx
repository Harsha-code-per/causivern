"use client";

import { useEffect, useState } from "react";
import { askHost, startWake, type WakeState } from "../lib/wake";

const LABEL = {
  waking: "Starting the live system",
  ready: "Live system ready",
  down: "Live system is not answering",
} as const;

/** Wakes the live API while a public page is open, and shows how far it has come. */
export function LiveStatus() {
  const [state, setState] = useState<WakeState | null>(null);
  useEffect(() => startWake(document, (signal) => askHost(signal), setState), []);

  // Nothing to say before the first answer, or when no live API is connected.
  if (state === null || state === "sample") return <span className="live-status" role="status" />;
  return (
    <span className={`live-status live-${state}`} role="status">
      <span className="live-lamp" aria-hidden="true" />
      <span className="rail-label">{LABEL[state]}</span>
    </span>
  );
}
