"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  PROVIDER_LABEL,
  type CatalogModel,
  type ProviderStatus,
  formatErrorDetail,
  quotaPercent,
} from "../lib/byok-shared";

type Props = {
  providers: ProviderStatus[];
  editable: boolean;
};

function ProviderCard({
  item,
  editable,
}: {
  item: ProviderStatus;
  editable: boolean;
}) {
  const router = useRouter();
  const [apiKey, setApiKey] = useState("");
  const [envVar, setEnvVar] = useState("");
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [discovered, setDiscovered] = useState<CatalogModel[] | null>(null);
  const deleteTriggerRef = useRef<HTMLButtonElement | null>(null);
  const confirmDeleteRef = useRef<HTMLButtonElement | null>(null);
  const headingRef = useRef<HTMLHeadingElement | null>(null);
  const shouldRestoreDeleteFocus = useRef(false);
  const restoreConfirmFocus = useRef(false);

  useEffect(() => {
    if (confirmDelete) {
      confirmDeleteRef.current?.focus();
      return;
    }
    if (!busy && shouldRestoreDeleteFocus.current) {
      shouldRestoreDeleteFocus.current = false;
      deleteTriggerRef.current?.focus();
    }
    // Restore only when the confirmation opens or closes; unrelated busy changes
    // must not pull focus back to the destructive button.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [confirmDelete]);

  useEffect(() => {
    if (busy) return;
    if (confirmDelete && restoreConfirmFocus.current) {
      restoreConfirmFocus.current = false;
      confirmDeleteRef.current?.focus();
    } else if (!confirmDelete && shouldRestoreDeleteFocus.current) {
      shouldRestoreDeleteFocus.current = false;
      deleteTriggerRef.current?.focus();
    }
  }, [confirmDelete, busy]);

  useEffect(() => {
    if (!confirmDelete) return;
    function handleEscape(event: KeyboardEvent) {
      if (event.key === "Escape" && !deleting) {
        event.preventDefault();
        setConfirmDelete(false);
      }
    }
    window.addEventListener("keydown", handleEscape);
    return () => window.removeEventListener("keydown", handleEscape);
  }, [confirmDelete, deleting]);

  const callPct = quotaPercent(item.daily_calls, item.daily_calls_limit);
  const tokenPct = quotaPercent(item.daily_tokens_reserved, item.daily_tokens_limit);
  const sourceLabel = item.credential.configured
    ? item.credential.source === "env"
      ? `Env ref (${item.credential.env_var ?? "configured"})`
      : `Encrypted vault (rev ${item.credential.revision})`
    : "Not configured";

  async function handleSaveKey(event: React.FormEvent) {
    event.preventDefault();
    if (!editable) return;
    const submitted = apiKey;
    if (submitted.trim().length === 0) {
      setError("Enter a provider API key before saving.");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(
        `/api/settings/providers/${encodeURIComponent(item.provider)}/credential`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ api_key: submitted }),
        },
      );
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        setError(formatErrorDetail(data, `Key update failed (${res.status}).`));
        return;
      }
      setDiscovered(null);
      setNotice("Key encrypted and saved server-side. Plaintext is never returned.");
      router.refresh();
    } catch {
      setError("Network error while saving credential.");
    } finally {
      // Always clear plaintext key input even if the request fails.
      setApiKey("");
      setBusy(false);
    }
  }

  async function handleBindEnv(event: React.FormEvent) {
    event.preventDefault();
    if (!editable) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(
        `/api/settings/providers/${encodeURIComponent(item.provider)}/env-reference`,
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ env_var: envVar.trim() }),
        },
      );
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        setError(formatErrorDetail(data, `Environment binding failed (${res.status}).`));
        return;
      }
      setEnvVar("");
      setDiscovered(null);
      setNotice("Allowlisted environment reference bound server-side.");
      router.refresh();
    } catch {
      setError("Network error while binding environment reference.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete() {
    if (!editable) return;
    setBusy(true);
    setDeleting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(
        `/api/settings/providers/${encodeURIComponent(item.provider)}/credential`,
        { method: "DELETE" },
      );
      const data = await res.json().catch(() => null);
      if (!res.ok) {
        restoreConfirmFocus.current = true;
        setError(formatErrorDetail(data, `Delete failed (${res.status}).`));
        return;
      }
      shouldRestoreDeleteFocus.current = false;
      setConfirmDelete(false);
      setDiscovered(null);
      setNotice("Credential removed from server vault.");
      headingRef.current?.focus();
      router.refresh();
    } catch {
      restoreConfirmFocus.current = true;
      setError("Network error while deleting credential.");
    } finally {
      setDeleting(false);
      setBusy(false);
    }
  }

  async function handleDiscover() {
    if (!editable) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(
        `/api/settings/providers/${encodeURIComponent(item.provider)}/discover?free_access_confirmed=${item.free_access_confirmed ? "true" : "false"}`,
        { method: "POST" },
      );
      const data = (await res.json().catch(() => null)) as
        | { models?: CatalogModel[] }
        | null;
      if (!res.ok) {
        setError(formatErrorDetail(data, `Model discovery failed (${res.status}).`));
        return;
      }
      const list = Array.isArray(data?.models) ? data.models : [];
      setDiscovered(list);
      setNotice(`Discovered ${list.length} model(s) from built-in provider endpoint.`);
    } catch {
      setError("Network error during model discovery.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article
      className="provider-card"
      aria-labelledby={`prov-${item.provider}`}
      aria-busy={busy}
    >
      <header className="provider-head">
        <div>
          <h2 id={`prov-${item.provider}`} ref={headingRef} tabIndex={-1} className="provider-title">
            {PROVIDER_LABEL[item.provider]}
          </h2>
          <p className="provider-sub">
            <code>{item.provider}</code> · {sourceLabel}
          </p>
        </div>
        <div className="provider-badges">
          <span
            className={`badge ${item.credential.configured ? "badge-state-approved" : "badge-state-queued"}`}
          >
            {item.credential.configured ? "Key configured" : "No key"}
          </span>
          {item.disabled && <span className="badge badge-state-failed">Disabled</span>}
          {item.cooldown_seconds > 0 && (
            <span className="badge badge-state-awaiting_review">
              Cooldown {item.cooldown_seconds}s
            </span>
          )}
        </div>
      </header>

      <dl className="provider-facts">
        <div>
          <dt>Free access confirmed</dt>
          <dd>{item.free_access_confirmed ? "Yes" : "No (blocked)"}</dd>
        </div>
        <div>
          <dt>Redacted incident data approved</dt>
          <dd>{item.external_redacted_data_approved ? "Yes" : "No (synthetic only)"}</dd>
        </div>
        <div>
          <dt>Daily calls</dt>
          <dd>
            {item.daily_calls} / {item.daily_calls_limit ?? "—"}
            {item.daily_calls_limit && (
              <div
                role="meter"
                aria-label={`${PROVIDER_LABEL[item.provider]} daily calls`}
                aria-valuemin={0}
                aria-valuemax={item.daily_calls_limit}
                aria-valuenow={item.daily_calls}
                className="meter-track"
              >
                <div
                  className={`meter-fill ${callPct >= 90 ? "meter-low" : callPct >= 60 ? "meter-moderate" : "meter-high"}`}
                  style={{ width: `${callPct}%` }}
                />
              </div>
            )}
          </dd>
        </div>
        <div>
          <dt>Daily tokens reserved</dt>
          <dd>
            {item.daily_tokens_reserved} / {item.daily_tokens_limit ?? "—"}
            {item.daily_tokens_limit && (
              <div
                role="meter"
                aria-label={`${PROVIDER_LABEL[item.provider]} daily tokens`}
                aria-valuemin={0}
                aria-valuemax={item.daily_tokens_limit}
                aria-valuenow={item.daily_tokens_reserved}
                className="meter-track"
              >
                <div
                  className={`meter-fill ${tokenPct >= 90 ? "meter-low" : tokenPct >= 60 ? "meter-moderate" : "meter-high"}`}
                  style={{ width: `${tokenPct}%` }}
                />
              </div>
            )}
          </dd>
        </div>
      </dl>

      {item.models.length > 0 && (
        <details className="disclosure" open>
          <summary>Pool models ({item.models.length})</summary>
          <ul className="model-list">
            {item.models.map((m) => (
              <li key={m.model}>
                <code>{m.model}</code> · tier {m.tier} ·{" "}
                {m.eligible ? "eligible" : "ineligible"}
                {m.latency_ms !== null ? ` · ${m.latency_ms}ms` : ""}
                {m.cooldown_seconds > 0 ? ` · cooldown ${m.cooldown_seconds}s` : ""}
                {m.last_error ? ` · last error: ${m.last_error}` : ""}
              </li>
            ))}
          </ul>
        </details>
      )}

      {editable && (
        <div className="provider-controls">
          <form onSubmit={handleSaveKey} className="inline-form">
            <label htmlFor={`key-${item.provider}`} className="field-label">
              Write-only API key (encrypted server-side; never stored in browser)
            </label>
            <div className="inline-row">
              <input
                id={`key-${item.provider}`}
                type="password"
                autoComplete="off"
                spellCheck={false}
                className="text-input"
                value={apiKey}
                disabled={busy}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder="Paste provider key to store or rotate"
              />
              <button type="submit" className="btn btn-primary" disabled={busy}>
                Save key
              </button>
            </div>
          </form>

          {item.provider !== "compatible" && (
            <form onSubmit={handleBindEnv} className="inline-form">
              <label htmlFor={`env-${item.provider}`} className="field-label">
                Or bind an operator-allowlisted env variable name
              </label>
              <div className="inline-row">
                <input
                  id={`env-${item.provider}`}
                  type="text"
                  autoComplete="off"
                  spellCheck={false}
                  className="text-input"
                  value={envVar}
                  disabled={busy}
                  onChange={(e) => setEnvVar(e.target.value)}
                  placeholder="e.g. GROQ_API_KEY"
                />
                <button type="submit" className="btn btn-secondary" disabled={busy}>
                  Bind env
                </button>
              </div>
            </form>
          )}

          <div className="review-actions">
            {item.provider !== "compatible" && (
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || !item.credential.configured || !item.free_access_confirmed}
                onClick={handleDiscover}
              >
                Discover models
              </button>
            )}
            {item.credential.configured && !confirmDelete && (
              <button
                ref={(node) => {
                  if (node) deleteTriggerRef.current = node;
                }}
                type="button"
                className="btn btn-danger"
                disabled={busy}
                onClick={() => {
                  shouldRestoreDeleteFocus.current = true;
                  setConfirmDelete(true);
                }}
              >
                Delete credential
              </button>
            )}
            {confirmDelete && (
              <div
                className="confirm-inline"
                role="group"
                aria-label={`Confirm deletion of ${PROVIDER_LABEL[item.provider]} credential`}
                aria-describedby={`delete-desc-${item.provider}`}
              >
                <button
                  ref={confirmDeleteRef}
                  type="button"
                  className="btn btn-danger"
                  disabled={busy}
                  onClick={handleDelete}
                >
                  Confirm delete
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={deleting}
                  onClick={() => setConfirmDelete(false)}
                >
                  Cancel
                </button>
                <span id={`delete-desc-${item.provider}`} className="visually-hidden">
                  Removes the stored credential for {PROVIDER_LABEL[item.provider]} from
                  the server vault. Investigated systems are never modified.
                </span>
              </div>
            )}
          </div>
        </div>
      )}

      {discovered && (
        <details className="disclosure" open>
          <summary>Discovered catalog ({discovered.length} models)</summary>
          <ul className="model-list">
            {discovered.slice(0, 25).map((m) => (
              <li key={m.id}>
                <code>{m.id}</code>
                {m.context_tokens ? ` · ctx ${m.context_tokens}` : ""}
                {m.zero_list_price === true ? " · zero list price" : ""}
              </li>
            ))}
          </ul>
        </details>
      )}

      {error && (
        <p role="alert" className="review-error">
          {error}
        </p>
      )}
      {notice && (
        <p aria-live="polite" className="review-status">
          {notice}
        </p>
      )}
    </article>
  );
}

export function ProviderSettingsPanel({ providers, editable }: Props) {
  return (
    <div className="provider-grid">
      {providers.map((item) => (
        <ProviderCard key={item.provider} item={item} editable={editable} />
      ))}
    </div>
  );
}
