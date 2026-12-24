"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition } from "react";
import { askHost } from "../lib/wake";

// The hosted API sleeps when idle and answers 502 for about 25 seconds while it wakes.
// Reload the server data a few times before asking the reviewer to act.
const DELAY_MS = 6000;
const MAX_ATTEMPTS = 8;

export function AutoRetry() {
  const router = useRouter();
  const [attempt, setAttempt] = useState(1);
  // Pending until the refreshed page has arrived, so slow loads never overlap.
  const [loading, startTransition] = useTransition();
  const exhausted = attempt > MAX_ATTEMPTS && !loading;

  // Reloading alone never wakes a host that refuses calls from this site's server.
  useEffect(() => {
    if (attempt <= MAX_ATTEMPTS) void askHost(AbortSignal.timeout(20_000)).catch(() => null);
  }, [attempt]);

  useEffect(() => {
    if (loading || attempt > MAX_ATTEMPTS) return;
    const timer = setTimeout(() => {
      startTransition(() => router.refresh());
      setAttempt((value) => value + 1);
    }, DELAY_MS);
    return () => clearTimeout(timer);
  }, [attempt, loading, router]);

  return (
    <p role="status" className="retry-note">
      {exhausted
        ? "The API is still not answering. Check that it is running, then reload this page."
        : `The API may be waking up. Retrying automatically (attempt ${Math.min(attempt, MAX_ATTEMPTS)} of ${MAX_ATTEMPTS}).`}
    </p>
  );
}
