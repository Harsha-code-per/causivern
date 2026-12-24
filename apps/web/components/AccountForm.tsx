"use client";

import { useEffect, useState } from "react";
import type { AccountAction } from "../lib/account-forms";

type Props = { action: AccountAction; next: string; error: string | null; button: string; busyLabel: string };

/** A plain form post. JavaScript only adds the waiting state. */
export function AccountForm({ action, next, error, button, busyLabel }: Props) {
  const [busy, setBusy] = useState(false);
  // Coming back with the browser's back button must not leave the form locked.
  useEffect(() => {
    const unlock = () => setBusy(false);
    addEventListener("pageshow", unlock);
    return () => removeEventListener("pageshow", unlock);
  }, []);
  const signup = action === "signup";
  return (
    <form
      method="post"
      action={signup ? "/api/account" : "/api/session"}
      className="account-form"
      onSubmit={(event) => {
        if (busy) event.preventDefault();
        else setBusy(true);
      }}
    >
      {error && <p role="alert" className="bundle-error">{error}</p>}
      <input type="hidden" name="next" value={next} />
      <label htmlFor="email">Email</label>
      <input id="email" name="email" type="email" autoComplete="email" maxLength={254} required className="text-input" />
      <label htmlFor="password">Password</label>
      <input
        id="password"
        name="password"
        type="password"
        autoComplete={signup ? "new-password" : "current-password"}
        minLength={signup ? 10 : undefined}
        maxLength={128}
        required
        aria-describedby={signup ? "account-notes" : undefined}
        className="text-input"
      />
      {signup && (
        <p id="account-notes" className="account-note">
          At least 10 characters. We cannot reset a forgotten password yet. We store a fingerprint of your email, not
          the address. Incidents you upload are stored, and masked records go to free model providers, so do not upload
          confidential data.
        </p>
      )}
      <button type="submit" className="btn btn-sodium" aria-disabled={busy}>
        {busy ? busyLabel : button}
      </button>
      <p role="status" className="account-note">
        {busy && "If the live system was asleep, this can take up to a minute."}
      </p>
    </form>
  );
}
