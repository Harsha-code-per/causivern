import { ProviderSettingsPanel } from "../../components/ProviderSettingsPanel";
import { loadProviderSettings } from "../../lib/byok";

export const dynamic = "force-dynamic";

export default async function SettingsPage() {
  const result = await loadProviderSettings();
  const editable = result.status === "ready";

  return (
    <>
      <a href="#main" className="skip-link">
        Skip to provider settings
      </a>
      <header className="masthead">
        <div className="masthead-brand">
          <p className="product">Causivern</p>
          <nav aria-label="Workspace navigation" className="masthead-nav">
            <a href="/" className="nav-link">
              Reviews
            </a>
            <a href="/settings" className="nav-link" aria-current="page">
              Providers
            </a>
          </nav>
        </div>
        <p className={`mode-pill mode-${result.mode}`}>
          {result.mode === "live" ? "Live API (server-side vault)" : "Offline mode"}
        </p>
      </header>
      <main id="main" className="settings-main" tabIndex={-1}>
        <h1 className="answer-title">Model providers &amp; free quotas</h1>
        <p className="prose">
          Keys are write-only and encrypted on the server with AES-256-GCM bound to your
          workspace and provider. Plaintext credentials are never returned, logged, or
          stored in the browser. Zero paid fallback is enforced across all routes.
        </p>
        {"message" in result && (
          <p role="status" className="review-notice">
            {result.message}
          </p>
        )}
        <ProviderSettingsPanel providers={result.providers} editable={editable} />
      </main>
    </>
  );
}
