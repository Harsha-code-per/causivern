import { AppShell } from "../../components/AppShell";
import { ProviderSettingsPanel } from "../../components/ProviderSettingsPanel";
import { loadProviderSettings } from "../../lib/byok";

export const dynamic = "force-dynamic";

export default async function SettingsPage() {
  const result = await loadProviderSettings();
  const editable = result.status === "ready";

  return (
    <AppShell
      section="providers"
      status={result.status === "ready" ? "live" : result.status === "offline" ? "sample" : "unreachable"}
      skipLabel="Skip to provider settings"
    >
      <main id="main" className="page page-narrow" tabIndex={-1}>
        <h1 className="page-title">Model providers and free quotas</h1>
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
    </AppShell>
  );
}
