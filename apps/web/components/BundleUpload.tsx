"use client";

import { useRouter } from "next/navigation";
import { useId, useRef, useState } from "react";
import { MAX_BUNDLE_BYTES } from "../lib/incident-upload";

type BundleUploadProps = {
  heading?: string;
  compact?: boolean;
  offset?: number;
};

export function BundleUpload({
  heading = "Upload incident bundle",
  compact = false,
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

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const file = fileRef.current?.files?.[0];
    if (!file) {
      setError("Choose a v1 JSON incident bundle file first.");
      setStatus("");
      return;
    }
    if (file.size === 0) {
      setError("The selected file is empty.");
      setStatus("");
      return;
    }
    if (file.size > MAX_BUNDLE_BYTES) {
      setError("Incident bundle exceeds the 4 MiB size limit.");
      setStatus("");
      return;
    }

    setBusy(true);
    setError(null);
    setStatus("Uploading incident bundle...");

    let uploaded = false;
    try {
      let text: string;
      try {
        text = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
        const parsed: unknown = JSON.parse(text);
        if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
          setError("Incident bundle must be a JSON object.");
          setStatus("");
          return;
        }
      } catch {
        setError("Incident bundle must be valid JSON.");
        setStatus("");
        return;
      }

      const ingestRes = await fetch("/api/incidents", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: text,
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
      if (startImmediately) {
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
    <form
      onSubmit={onSubmit}
      className={compact ? "bundle-upload bundle-upload-compact" : "bundle-upload"}
      aria-busy={busy}
      noValidate
    >
      <p className="bundle-upload-title">{heading}</p>
      <label htmlFor={inputId} className="field-label">
        Incident bundle (JSON, max 4 MiB)
      </label>
      <input
        id={inputId}
        ref={fileRef}
        type="file"
        accept=".json,application/json"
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
          : "Never upload unredacted credentials. Investigated systems remain read-only."}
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
  );
}
