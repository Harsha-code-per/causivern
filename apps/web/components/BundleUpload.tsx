"use client";

import { useRouter } from "next/navigation";
import { useId, useRef, useState } from "react";
import { MAX_BUNDLE_BYTES, isZip } from "../lib/incident-upload";

// Written by another model, like the incidents in the evaluation. Not among the demo's recorded runs.
const SAMPLES = [
  { name: "rate-limit", label: "An API refuses our calls" },
  { name: "stale-report", label: "A shipment report is 90 minutes old" },
  { name: "message-backlog", label: "650,000 messages are waiting" },
];

type BundleUploadProps = {
  heading?: string;
  compact?: boolean;
  samples?: boolean;
  offset?: number;
};

export function BundleUpload({
  heading = "Upload incident bundle",
  compact = false,
  samples = false,
  offset = 0,
}: BundleUploadProps) {
  const router = useRouter();
  const inputId = useId();
  const hintId = useId();
  const attemptKeyRef = useRef<string | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [selectedName, setSelectedName] = useState<string | null>(null);
  const [startImmediately, setStartImmediately] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("");

  function fail(message: string) {
    setError(message);
    setStatus("");
  }

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const file = fileRef.current?.files?.[0];
    if (!file) return fail("Choose a file first.");
    if (file.size === 0) return fail("The selected file is empty.");
    if (file.size > MAX_BUNDLE_BYTES) return fail("The file is larger than 4 MiB.");
    const bytes = await file.arrayBuffer();
    if (!isZip(new Uint8Array(bytes))) {
      try {
        const parsed: unknown = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(bytes));
        if (!parsed || typeof parsed !== "object") return fail("The file must hold a JSON object or list.");
      } catch {
        return fail("This file is neither valid JSON nor a zip.");
      }
    }
    await investigate(bytes, startImmediately);
  }

  async function onSample(name: string) {
    if (busy) return;
    attemptKeyRef.current = null;
    const sample = await fetch(`/samples/${name}.json`).catch(() => null);
    if (!sample?.ok) return fail("The sample could not be loaded. Try again.");
    await investigate(await sample.arrayBuffer(), true);
  }

  async function investigate(content: ArrayBuffer, start: boolean) {
    setBusy(true);
    setError(null);
    setStatus("Uploading the incident...");

    let uploaded = false;
    try {
      const ingestRes = await fetch("/api/incidents", {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream" },
        body: content,
      });
      const ingestData = (await ingestRes.json().catch(() => null)) as
        | { id?: string; detail?: string }
        | null;
      if (!ingestRes.ok || typeof ingestData?.id !== "string") {
        setError(
          typeof ingestData?.detail === "string"
            ? ingestData.detail
            : `Bundle upload failed (${ingestRes.status}).`,
        );
        setStatus("");
        return;
      }

      const incidentId = ingestData.id;
      uploaded = true;
      if (start) {
        setStatus("Bundle uploaded. Starting read-only investigation...");
        const key = attemptKeyRef.current ?? crypto.randomUUID();
        attemptKeyRef.current = key;
        const runRes = await fetch(
          `/api/incidents/${encodeURIComponent(incidentId)}/runs`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ idempotency_key: key }),
          },
        );
        const runData = (await runRes.json().catch(() => null)) as
          | { id?: string; detail?: string }
          | null;
        if (!runRes.ok) {
          setError(
            typeof runData?.detail === "string"
              ? `Bundle uploaded, but could not start investigation: ${runData.detail}`
              : `Bundle uploaded, but could not start investigation (${runRes.status}).`,
          );
          setStatus("Incident added. Retry safely to recover the investigation.");
          router.refresh();
          return;
        }
        attemptKeyRef.current = null;
        setStatus("Investigation started. Opening incident...");
        if (fileRef.current) fileRef.current.value = "";
        setSelectedName(null);
        router.push(`/workspace?offset=${ingestRes.status === 201 ? 0 : offset}&incident=${encodeURIComponent(incidentId)}`);
        router.refresh();
      } else {
        attemptKeyRef.current = null;
        setStatus("Incident bundle uploaded. Start an investigation when ready.");
        if (fileRef.current) fileRef.current.value = "";
        setSelectedName(null);
        router.refresh();
      }
    } catch {
      setError(uploaded ? "Bundle uploaded. Investigation response unavailable; retry safely." : "Network error while uploading the incident bundle.");
      setStatus("");
      if (uploaded) router.refresh();
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
    {samples && (
      <section className="samples" aria-labelledby="samples-title">
        <h2 id="samples-title">Start with a sample</h2>
        <p>Synthetic incidents, investigated live in your workspace.</p>
        <ul>
          {SAMPLES.map((sample) => (
            <li key={sample.name}>
              <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => onSample(sample.name)}>
                {sample.label}
              </button>
            </li>
          ))}
        </ul>
      </section>
    )}
    <form
      onSubmit={onSubmit}
      className={compact ? "bundle-upload bundle-upload-compact" : "bundle-upload"}
      aria-busy={busy}
      noValidate
    >
      <p className="bundle-upload-title">{heading}</p>
      <label htmlFor={inputId} className="field-label">
        Incident export (zip or JSON, max 4 MiB)
      </label>
      <input
        id={inputId}
        ref={fileRef}
        type="file"
        accept=".json,.zip,application/json,application/zip"
        aria-describedby={hintId}
        className="bundle-file-input"
        disabled={busy}
        onChange={(event) => {
          attemptKeyRef.current = null;
          setSelectedName(event.target.files?.[0]?.name ?? null);
          setError(null);
        }}
      />
      <p id={hintId} className="bundle-hint">
        {selectedName
          ? `Selected: ${selectedName}. Investigated systems remain read-only.`
          : "Logs, configs, metrics or alerts: a zip of plain files, or one JSON file. Remove credentials first. Investigated systems remain read-only."}
      </p>
      <label className="bundle-checkbox-row">
        <input
          type="checkbox"
          checked={startImmediately}
          disabled={busy}
          onChange={(event) => setStartImmediately(event.target.checked)}
        />
        <span>Start investigation immediately</span>
      </label>
      <button type="submit" className="btn btn-primary" disabled={busy}>
        {busy
          ? "Working..."
          : startImmediately
            ? "Upload & investigate"
            : "Upload bundle"}
      </button>
      <div role="status" aria-live="polite" className="bundle-status">
        {status}
      </div>
      {error && (
        <p role="alert" className="bundle-error">
          {error}
        </p>
      )}
    </form>
    </>
  );
}
