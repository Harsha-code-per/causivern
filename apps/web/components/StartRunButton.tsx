"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

type StartRunButtonProps = {
  incidentId: string;
  label?: string;
  offset?: number;
};

export function StartRunButton({
  incidentId,
  label = "Start investigation",
  offset = 0,
}: StartRunButtonProps) {
  const router = useRouter();
  const attemptKeyRef = useRef<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");

  async function handleClick() {
    if (busy) return;
    const key = attemptKeyRef.current ?? crypto.randomUUID();
    attemptKeyRef.current = key;
    setBusy(true);
    setError(null);
    setStatus("Starting read-only investigation...");
    try {
      const response = await fetch(
        `/api/incidents/${encodeURIComponent(incidentId)}/runs`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ idempotency_key: key }),
        },
      );
      const data = (await response.json().catch(() => null)) as
        | { id?: string; detail?: string }
        | null;
      if (!response.ok) {
        setError(
          typeof data?.detail === "string"
            ? data.detail
            : `Could not start investigation (${response.status}).`,
        );
        setStatus("");
        return;
      }
      attemptKeyRef.current = null;
      setStatus("Investigation started.");
      router.push(`/workspace?offset=${offset}&incident=${encodeURIComponent(incidentId)}`);
      router.refresh();
    } catch {
      setError("Network error while starting investigation. Retry safely; the request is idempotent.");
      setStatus("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="start-run-control">
      <button
        type="button"
        className="btn btn-secondary"
        disabled={busy}
        onClick={handleClick}
      >
        {busy ? "Starting..." : label}
      </button>
      {status && (
        <span role="status" aria-live="polite" className="bundle-status">
          {status}
        </span>
      )}
      {error && (
        <span role="alert" className="bundle-error">
          {error}
        </span>
      )}
    </span>
  );
}
