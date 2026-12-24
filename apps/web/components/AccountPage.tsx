import { FORM_ERRORS, safeNext, type AccountAction, type FormError } from "../lib/account-forms";
import { AccountForm } from "./AccountForm";
import { BrandMark } from "./AppShell";
import { LiveStatus } from "./LiveStatus";
import { Trails } from "./Trails";

export type AccountSearch = Promise<Record<string, string | string[] | undefined>>;

const COPY = {
  signup: {
    title: "Investigate your own incident",
    intro: "Create a free account. You get a private workspace, and three sample incidents to try first.",
    button: "Create account",
    busy: "Creating your account",
    other: { text: "Already have an account?", label: "Sign in", path: "/signin" },
  },
  signin: {
    title: "Welcome back",
    intro: "Sign in to your workspace.",
    button: "Sign in",
    busy: "Signing in",
    other: { text: "New here?", label: "Create an account", path: "/signup" },
  },
} as const;

export async function AccountPage({ action, search }: { action: AccountAction; search: AccountSearch }) {
  const query = await search;
  const error = typeof query.error === "string" && Object.hasOwn(FORM_ERRORS, query.error) ? FORM_ERRORS[query.error as FormError] : null;
  const next = safeNext(typeof query.next === "string" ? query.next : null);
  const copy = COPY[action];
  return (
    <div className="account">
      <Trails />
      <header className="account-head">
        <a href="/" className="brand" aria-label="Causivern home">
          <BrandMark />
          <span>Causivern</span>
        </a>
        <LiveStatus />
      </header>
      <main id="main" className="account-card">
        <h1>{copy.title}</h1>
        <p>{copy.intro}</p>
        <AccountForm action={action} next={next} error={error} button={copy.button} busyLabel={copy.busy} />
        <p className="account-other">
          {copy.other.text}{" "}
          <a href={`${copy.other.path}?next=${encodeURIComponent(next)}`}>{copy.other.label}</a>
        </p>
        <p className="account-other">
          Just looking? <a href="/demo">Open the demo</a>, no account needed.
        </p>
      </main>
    </div>
  );
}
