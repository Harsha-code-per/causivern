"use client";

import { useState } from "react";

/** Puts the patch text on the clipboard. It changes nothing else. */
export function CopyPatch({ patch }: { patch: string }) {
  const [status, setStatus] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(patch);
      setStatus("Copied");
    } catch {
      setStatus("Copy failed. Select the text instead.");
    }
  }
  return (
    <p className="copy-row">
      <button type="button" className="btn btn-secondary" onClick={copy}>
        Copy patch
      </button>
      <span role="status">{status}</span>
    </p>
  );
}
